import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";
import { act, createElement } from "react";

/** The overview is tried again every minute while it is down. Each Lemma must
 *  not be put away and read afresh every time it is. */

const dom = new JSDOM("<!doctype html><html><body></body></html>", { pretendToBeVisual: true });
for (const [key, value] of Object.entries({
    window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
    HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, Event: dom.window.Event, IS_REACT_ACT_ENVIRONMENT: true,
})) Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });

const settle = () => new Promise<void>((resolve) => { setImmediate(resolve); });

test("each Lemma is read on its own slowly while the overview keeps failing", async () => {
    const { createRoot } = await import("react-dom/client");
    /* Not at the top: without a window it takes itself to be on a server, and
       asks for nothing on an interval. */
    const { QueryClient, QueryClientProvider, useQueries, useQuery } = await import("@tanstack/react-query");
    const { standInEvery, useOverviewFailure } = await import("../src/outcomes/stand-in.ts");
    mock.timers.enable({ apis: ["setTimeout", "setInterval", "Date"], now: 1_000_000 });
    const asked = { overview: 0, lemmas: 0 };
    const lemmas = Array.from({ length: 10 }, (_, index) => "lemma-" + index);
    const Sidebar = () => {
        const overview = useQuery({ queryKey: ["overview"], refetchInterval: 60_000, queryFn: async () => {
            asked.overview += 1;
            await new Promise((resolve) => { setTimeout(resolve, 500); });
            throw Object.assign(new Error("Failed"), { statusCode: 500 });
        } });
        const { down, problem } = useOverviewFailure(overview, false);
        useQueries({ queries: lemmas.filter((id) => down || id === "lemma-0").map((id) => ({
            queryKey: ["lemma", id], staleTime: 30_000, refetchInterval: standInEvery(problem, id === "lemma-0"),
            queryFn: async () => { asked.lemmas += 1; return id; },
        })) });
        return null;
    };
    const root = createRoot(dom.window.document.body);
    const advance = async (ms: number) => {
        for (let gone = 0; gone < ms; gone += 250) await act(async () => { mock.timers.tick(250); await settle(); });
    };
    try {
        await act(async () => {
            root.render(createElement(QueryClientProvider, { client: new QueryClient({ defaultOptions: { queries: { retry: false } } }) }, createElement(Sidebar)));
            await settle();
        });
        await advance(60_000);
        assert.ok(asked.lemmas >= 10, "every Lemma is read once it is down");
        Object.assign(asked, { overview: 0, lemmas: 0 });
        await advance(5 * 60_000);
        assert.ok(asked.overview >= 4, `the overview is still tried: ${asked.overview}`);
        assert.ok(asked.lemmas <= 15, `${asked.lemmas} reads of Lemmas in five minutes`);
    } finally {
        await act(async () => { root.unmount(); });
        mock.timers.reset();
    }
});
