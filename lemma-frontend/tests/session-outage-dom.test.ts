import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import ts from "typescript";
import { JSDOM } from "jsdom";
import { act, createElement, useEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

/** The gate while the server is up but cannot say who is signed in: its probe
 *  answers and every session check fails, as when it has lost its database. */

type State = { status: string; user: { id: string } | null };
const server = { up: true, probes: 0, checks: 0 };
const auth = {
    isTokenMode: false,
    state: { status: "loading", user: null } as State,
    listeners: new Set<(state: State) => void>(),
    getState() { return this.state; },
    subscribe(listener: (state: State) => void) { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; },
    set(state: State) { this.state = state; for (const listener of [...this.listeners]) listener(state); },
    async isReachable() { server.probes += 1; return true; },
    async checkAuth() {
        server.checks += 1;
        this.set({ status: "loading", user: null });
        await new Promise((resolve) => { setTimeout(resolve, 200); });
        this.set(server.up ? { status: "authenticated", user: { id: "u1" } } : { status: "unreachable", user: null });
        return this.state;
    },
};
(globalThis as { __client?: unknown }).__client = { auth };

const STUBS: Record<string, string> = {
    "/src/session/client.ts": "export const lemma = () => globalThis.__client; export const apiUrl = () => ''; export const hasApiUrl = () => true; export const hasToken = () => false;",
    "/src/data/index.ts": "export const source = { label: 'live' };",
    "/src/session/who.ts": "export const askTheApi = async () => null;",
    "/src/session/device-cache.ts": "export const forgetOnDevice = async () => undefined;",
    "/src/thread/opened-transcripts.ts": "export const openedTranscripts = new Map();",
    "/src/desktop/auto-connect.ts": "export const signedOutOfThisComputer = async () => undefined;",
    "/src/site/analytics/client.ts": "export const resetAnalyticsIdentity = () => undefined;",
    "/src/shell/modal.tsx": "export const Modal = () => null;",
    "/src/ui/loading.tsx": "export const PageLoading = () => null;",
    "/src/ui/icons.tsx": "export const LemmaLogo = () => null;",
};
registerHooks({ load(url, context, nextLoad) {
    const stub = Object.keys(STUBS).find((path) => url.endsWith(path));
    if (stub) return { format: "module", shortCircuit: true, source: STUBS[stub] };
    if (!url.endsWith(".tsx")) return nextLoad(url, context);
    return { format: "module", shortCircuit: true, source: ts.transpileModule(readFileSync(new URL(url), "utf8"), {
        compilerOptions: { module: ts.ModuleKind.ESNext, jsx: ts.JsxEmit.ReactJSX },
    }).outputText };
} });

const dom = new JSDOM("<!doctype html><html><body></body></html>", { pretendToBeVisual: true });
const storage = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };
Object.defineProperty(dom.window, "localStorage", { value: storage, configurable: true });
for (const [key, value] of Object.entries({
    window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
    HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, Event: dom.window.Event,
    localStorage: storage, sessionStorage: storage, IS_REACT_ACT_ENVIRONMENT: true,
})) Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });

const settle = () => new Promise<void>((resolve) => { setImmediate(resolve); });

test("a page somebody was using waits out an outage without being drawn for each look", async () => {
    const { createRoot } = await import("react-dom/client");
    const { SessionGate } = await import("../src/session/session.tsx");
    mock.timers.enable({ apis: ["setTimeout", "setInterval", "Date"], now: 1_000_000 });
    const drawn = { page: 0 };
    let retrying: { seconds: number | null; tryNow: () => void } | null = null;
    /* Stands for the workspace: mounting it is every query it makes. */
    const Page = () => { useEffect(() => { drawn.page += 1; }, []); return "the page"; };
    const host = dom.window.document.body.appendChild(dom.window.document.createElement("div"));
    const root = createRoot(host);
    const advance = async (ms: number) => {
        for (let gone = 0; gone < ms; gone += 100) {
            await act(async () => { mock.timers.tick(100); await settle(); });
        }
    };
    try {
        await act(async () => {
            root.render(createElement(QueryClientProvider, { client: new QueryClient() },
                createElement(SessionGate, {
                    unreachable: (now) => { retrying = now; return "waiting"; },
                    children: createElement(Page),
                })));
            await settle();
        });
        await advance(500);
        assert.equal(host.textContent, "the page");

        server.up = false;
        await act(async () => { auth.set({ status: "unreachable", user: null }); });
        await advance(300_000);
        assert.equal(host.textContent, "waiting");
        assert.equal(drawn.page, 1, "the page was drawn again while the server was still failing");

        Object.assign(server, { probes: 0, checks: 0 });
        await advance(60_000);
        assert.ok(server.probes + server.checks <= 8, `${server.probes + server.checks} requests in a minute`);
        assert.ok(server.checks >= 1, "it stopped looking");

        /* The wait it says is the wait it makes. */
        await advance(1_000);
        while (retrying!.seconds === null) await advance(100);
        const said = retrying!.seconds;
        Object.assign(server, { probes: 0 });
        await advance((said - 2) * 1_000);
        assert.equal(server.probes, 0);
        await advance(2_500);
        assert.equal(server.probes, 1);

        /* Try now does not wait for it. */
        await advance(1_000);
        server.up = true;
        await act(async () => { retrying!.tryNow(); await settle(); });
        await advance(300);
        assert.equal(host.textContent, "the page");
        assert.equal(drawn.page, 2);
    } finally {
        await act(async () => { root.unmount(); });
        mock.timers.reset();
    }
});
