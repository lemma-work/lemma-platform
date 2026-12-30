import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import ts from "typescript";
import { JSDOM } from "jsdom";
import { act, createElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { NetworkError } from "lemma-sdk";

/** An open conversation whose requests fail in transport -- the network gone,
 *  a server restarting, a link too slow to answer in time -- reads itself
 *  again until it gets through, and no faster for having failed longer. */

const server = {
    /** Every read made of the conversation, by when. */
    reads: [] as number[],
    down: false,
    status: "WAITING",
    waitingOnWork: false,
};
const answer = async (body: () => unknown) => {
    server.reads.push(Date.now());
    if (server.down) throw new NetworkError("Network request failed: Failed to fetch");
    return body();
};
(globalThis as { __client?: unknown }).__client = {
    podId: "p1",
    withPod() { return this; },
    conversations: {
        get: () => answer(() => ({ id: "c1", pod_id: "p1", status: server.status, waiting_on_work: server.waitingOnWork, last_run_finished_at: "2026-01-01T00:00:00.000Z" })),
        messages: { list: () => answer(() => ({ items: [], limit: 100, next_page_token: null })) },
        resumeStream: async () => { throw new NetworkError("Network request failed: Failed to fetch"); },
    },
};

/* The parts of the pane that are not the reading: drawn as nothing. */
const STUBS: Record<string, string> = {
    "/src/session/client.ts": "export const lemma = () => globalThis.__client; export const apiUrl = () => ''; export const hasApiUrl = () => true;",
    "/src/live/socket-conversations.ts": "export const withSocketConversations = (client) => client;",
    "/src/thread/transcript.tsx": "export const Transcript = () => null;",
    "/src/thread/composer.tsx": "export const Composer = () => null;",
    "/src/thread/interaction-dock.tsx": "export const InteractionDock = () => null;",
    "/src/thread/model-picker.tsx": "export const ModelPicker = () => null; export const useSavingModel = () => false;",
    "/src/thread/repository-chip.tsx": "export const RepositoryChip = () => null;",
    "/src/desktop/folder-chip.tsx": "export const FolderChip = () => null;",
    "/src/desktop/folders.ts": "export const adoptConversationFolder = () => undefined; export const useConversationFolder = () => ({ pendingId: null });",
    "/src/thread/use-conversation-asks.ts": "export const useAsksFollowWaiting = () => undefined;",
    "/src/data/index.ts": "export const NEW_CONVERSATION = 'new'; export const saidAboutSending = (_, words) => words; export const source = { label: 'live', listAgents: async () => [] };",
    "/src/data/live.ts": "export const conversationRefOf = (row) => row;",
};
/* The SDK is linked in from beside the app with a React of its own; the pane
   and the session it holds have to share one. */
registerHooks({ resolve(specifier, context, nextResolve) {
    const shared = specifier === "react" || specifier.startsWith("react/");
    return nextResolve(specifier, shared ? { ...context, parentURL: import.meta.url } : context);
}, load(url, context, nextLoad) {
    const stub = Object.keys(STUBS).find((path) => url.endsWith(path));
    if (stub) return { format: "module", shortCircuit: true, source: STUBS[stub] };
    if (!url.endsWith(".tsx")) return nextLoad(url, context);
    return { format: "module", shortCircuit: true, source: ts.transpileModule(readFileSync(new URL(url), "utf8"), {
        compilerOptions: { module: ts.ModuleKind.ESNext, jsx: ts.JsxEmit.ReactJSX },
    }).outputText };
} });

const dom = new JSDOM('<!doctype html><html><body></body></html>', { pretendToBeVisual: true });
for (const [key, value] of Object.entries({
    window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
    HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, Event: dom.window.Event,
    localStorage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
    IS_REACT_ACT_ENVIRONMENT: true,
})) Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });

const settle = () => new Promise<void>((resolve) => { setImmediate(resolve); });

async function open(run: (view: { advance: (ms: number) => Promise<void>; since: (from: number) => number }) => Promise<void>) {
    const { createRoot } = await import("react-dom/client");
    const { LiveConversation } = await import("../src/thread/live-conversation.tsx");
    mock.timers.enable({ apis: ["setTimeout", "setInterval", "Date"], now: 1_000_000 });
    Object.assign(server, { reads: [], down: false, status: "WAITING", waitingOnWork: false });
    const root = createRoot(dom.window.document.body.appendChild(dom.window.document.createElement("div")));
    const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const pod = { id: "p1", name: "Pod", teammate: { name: "Lemma" } };
    try {
        await act(async () => {
            root.render(createElement(QueryClientProvider, { client: cache },
                createElement(LiveConversation as never, { pod, conversationId: "c1" })));
            await settle();
        });
        await run({
            advance: async (ms) => {
                for (let gone = 0; gone < ms; gone += 500) {
                    await act(async () => { mock.timers.tick(500); await settle(); await settle(); });
                    if (server.reads.length > 5_000) throw new Error("the conversation is being read in a storm");
                }
            },
            since: (from) => server.reads.filter((at) => at >= from).length,
        });
    } finally {
        await act(async () => { root.unmount(); });
        cache.clear();
        mock.timers.reset();
    }
}

test("a conversation the network left is not read faster the longer it is gone", async () => {
    await open(async (view) => {
        server.down = true;
        dom.window.dispatchEvent(new dom.window.Event("lemma:reconnected"));
        await view.advance(30_000);
        const early = server.reads.length;
        const later = Date.now();
        await view.advance(120_000);

        assert.ok(early <= 14, `${early} reads in the first 30 s`);
        assert.ok(view.since(later) <= 12, `${view.since(later)} reads in the two minutes after`);
    });
});

test("it is read again once the network is back, and then left alone", async () => {
    await open(async (view) => {
        server.down = true;
        dom.window.dispatchEvent(new dom.window.Event("lemma:reconnected"));
        await view.advance(30_000);
        server.down = false;
        const back = Date.now();
        await view.advance(60_000);
        assert.ok(view.since(back) >= 2, "the conversation was not read again");
        const settled = Date.now();
        await view.advance(120_000);
        assert.equal(view.since(settled), 0);
    });
});

test("an outage while the agent waits on its own work leaves one follower behind it", async () => {
    await open(async (view) => {
        server.waitingOnWork = true;
        server.down = true;
        dom.window.dispatchEvent(new dom.window.Event("lemma:reconnected"));
        await view.advance(20_000);
        server.down = false;
        await view.advance(60_000);
        const settled = Date.now();
        await view.advance(60_000);

        /* One read every 15 s. */
        assert.ok(view.since(settled) <= 5, `${view.since(settled)} reads in a minute`);
    });
});
