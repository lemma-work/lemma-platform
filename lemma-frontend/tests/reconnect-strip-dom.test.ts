import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import ts from "typescript";
import { JSDOM } from "jsdom";
import { act, createElement } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";

/** The strip from an outage to its end: what failed is read again when the
 *  server is back, once, and not over and over while it comes and goes. */

const STUBS: Record<string, string> = {
    "/src/session/client.ts": "export const apiUrl = () => 'http://api.test'; export const hasApiUrl = () => true;",
    "/src/data/index.ts": "export const source = { label: 'live' };",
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
for (const [key, value] of Object.entries({
    window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
    HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, Event: dom.window.Event, IS_REACT_ACT_ENVIRONMENT: true,
})) Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });

const settle = () => new Promise<void>((resolve) => { setImmediate(resolve); });

async function page(run: (at: {
    server: { up: boolean; silent: boolean; reads: number; reconnected: number };
    text: () => string;
    advance: (ms: number) => Promise<void>;
    ask: () => Promise<void>;
    network: (online: boolean) => Promise<void>;
    tryNow: () => Promise<void>;
    answer: () => Promise<void>;
}) => Promise<void>) {
    const { createRoot } = await import("react-dom/client");
    const { ReconnectStrip } = await import("../src/shell/reconnect-strip.tsx");
    const { RECONNECTED_EVENT } = await import("../src/shell/connection.ts");
    const server = { up: true, silent: false, reads: 0, reconnected: 0 };
    const unanswered: Array<(response: Response) => void> = [];
    const fetchWas = globalThis.fetch;
    globalThis.fetch = (async (_url: string, init?: RequestInit) => {
        /* Taken and not answered: over when the caller gives it up, or `answer`. */
        if (server.silent) return new Promise((resolve, reject) => {
            unanswered.push(resolve);
            init?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
        });
        if (!server.up) throw new TypeError("Failed to fetch");
        return new Response("{}", { status: 200 });
    }) as typeof fetch;
    const counted = () => { server.reconnected += 1; };
    dom.window.addEventListener(RECONNECTED_EVENT, counted);
    mock.timers.enable({ apis: ["setTimeout", "setInterval", "Date"], now: 1_000_000 });
    const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const Panel = () => useQuery({ queryKey: ["panel"], queryFn: async () => {
        server.reads += 1;
        if (!server.up) throw new TypeError("Failed to fetch");
        return "read";
    } }).status;
    const host = dom.window.document.body.appendChild(dom.window.document.createElement("div"));
    const root = createRoot(host);
    const advance = async (ms: number) => {
        for (let gone = 0; gone < ms; gone += 100) await act(async () => { mock.timers.tick(100); await settle(); });
    };
    try {
        await act(async () => {
            root.render(createElement(QueryClientProvider, { client: cache }, createElement(ReconnectStrip), createElement(Panel)));
            await settle();
        });
        await advance(500);
        await run({
            server, advance,
            text: () => host.textContent ?? "",
            ask: () => act(async () => { void cache.invalidateQueries(); await settle(); }),
            answer: () => act(async () => {
                server.silent = false;
                server.up = true;
                for (const resolve of unanswered.splice(0)) resolve(new Response("{}", { status: 200 }));
                await settle();
            }),
            tryNow: () => act(async () => { host.querySelector("button")!.click(); await settle(); }),
            network: (online) => act(async () => { dom.window.dispatchEvent(new dom.window.Event(online ? "online" : "offline")); await settle(); }),
        });
    } finally {
        await act(async () => { root.unmount(); });
        host.remove();
        dom.window.removeEventListener(RECONNECTED_EVENT, counted);
        globalThis.fetch = fetchWas;
        mock.timers.reset();
    }
}

test("when the server is back, the page is read again and says so", () => page(async ({ server, text, advance, ask }) => {
    server.up = false;
    await ask();
    await advance(1_000);
    assert.match(text(), /Can’t reach Lemma.*error$/);
    server.up = true;
    server.reads = 0;
    await advance(6_000);
    assert.equal(server.reads, 1);
    assert.equal(server.reconnected, 1);
    assert.match(text(), /success$/);
    assert.doesNotMatch(text(), /Can’t reach/);
}));

test("a server that keeps going and coming back is not read whole each time, and is at the end", () => page(async ({ server, text, advance, ask }) => {
    for (let turn = 0; turn < 6; turn += 1) {
        server.up = false;
        await ask();
        await advance(2_000);
        server.up = true;
        await advance(6_000);
    }
    assert.ok(server.reconnected <= 3, `${server.reconnected} readings of the page in under a minute`);
    await advance(31_000);
    assert.match(text(), /success$/);
    const reads = server.reads;
    await advance(120_000);
    assert.equal(server.reads, reads, "and then nothing");
}));

test("going offline before the page was read again leaves it to be read once online", () => page(async ({ server, advance, ask, network }) => {
    server.up = false;
    await ask();
    await advance(1_000);
    server.up = true;
    await advance(6_000);
    server.up = false;
    await ask();
    await advance(1_000);
    server.up = true;
    await advance(6_000);
    assert.equal(server.reconnected, 1);
    await network(false);
    await advance(60_000);
    assert.equal(server.reconnected, 1);
    await network(true);
    await advance(1_000);
    assert.equal(server.reconnected, 2);
}));

test("asked to try now, a page read again a moment ago is read again at once", () => page(async ({ server, text, advance, ask, tryNow }) => {
    const outage = async () => {
        server.up = false;
        await ask();
        await advance(1_000);
        server.up = true;
    };
    await outage();
    await advance(6_000);
    assert.equal(server.reconnected, 1);
    await outage();
    await tryNow();
    await advance(500);
    assert.equal(server.reconnected, 2);
    assert.match(text(), /success$/);
}));

test("a try that finds nobody there leaves the wait to the recovery after it", () => page(async ({ server, advance, ask, tryNow }) => {
    server.up = false;
    await ask();
    await advance(1_000);
    server.up = true;
    await advance(6_000);
    server.up = false;
    await ask();
    await advance(1_000);
    await tryNow();
    await advance(200);
    server.up = true;
    await advance(6_000);
    assert.equal(server.reconnected, 1);
    await advance(30_000);
    assert.equal(server.reconnected, 2);
}));

test("a page is not said to be up to date from the recovery before", () => page(async ({ server, text, advance, ask }) => {
    server.up = false;
    await ask();
    await advance(200);
    server.up = true;
    for (let gone = 0; gone < 3_000 && !/Back/.test(text()); gone += 100) await advance(100);
    await advance(100);
    assert.match(text(), /Back.*success$/);
    server.up = false;
    await ask();
    await advance(100);
    server.up = true;
    /* The server is there again before the message would have gone by itself,
       and the page is still to be read again. */
    for (let gone = 0; gone < 5_000; gone += 100) {
        assert.doesNotMatch(text(), /Back.*error$/);
        await advance(100);
    }
    assert.match(text(), /^error$/);
    for (let gone = 0; gone < 31_000 && !/Back/.test(text()); gone += 100) await advance(100);
    await advance(100);
    assert.match(text(), /Back.*success$/);
}));

test("a try that is never answered does not hold up the recovery", () => page(async ({ server, text, advance, ask }) => {
    server.up = false;
    await ask();
    await advance(200);
    server.silent = true;
    await advance(2_000);
    assert.match(text(), /Can’t reach Lemma.*Trying again….*error$/);
    /* The connection that hung is left behind, and the server is well again. */
    server.silent = false;
    server.up = true;
    await advance(15_000);
    assert.equal(server.reconnected, 1);
    assert.match(text(), /success$/);
    assert.doesNotMatch(text(), /Can’t reach/);
}));

test("a server slow to say it is alive is given the time to, and believed", () => page(async ({ server, text, advance, ask, answer }) => {
    server.up = false;
    await ask();
    await advance(200);
    server.silent = true;
    for (let gone = 0; gone < 2_000 && !/Trying again…/.test(text()); gone += 100) await advance(100);
    for (let gone = 0; gone < 9_000; gone += 100) {
        assert.match(text(), /Trying again…/, `given up after ${gone} ms`);
        await advance(100);
    }
    await answer();
    await advance(500);
    assert.equal(server.reconnected, 1);
    assert.match(text(), /success$/);
    assert.doesNotMatch(text(), /Can’t reach/);
}));
