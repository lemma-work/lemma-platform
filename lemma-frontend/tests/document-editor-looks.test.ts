import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import ts from "typescript";
import { JSDOM } from "jsdom";
import { act, createElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

/** A page open on screen checks its file for somebody else's writing: not
 *  while signed out, and hardly at all once the server refuses it. */

const asked = { looks: 0, status: "authenticated", refuse: false };

registerHooks({
    load(url, context, nextLoad) {
        let source: string | undefined;
        if (url.endsWith("/src/data/index.ts")) {
            source = `export const source = { label: "live", async writeFile() {}, async readFile() { throw new Error("not in this test"); } };`;
        }
        if (url.endsWith("/src/session/client.ts")) source = `export const lemma = () => ({
            auth: { getState: () => ({ status: globalThis.__asked.status }) },
            files: { get: async () => {
                globalThis.__asked.looks += 1;
                if (globalThis.__asked.refuse) throw Object.assign(new Error("Not found"), { statusCode: 404 });
                return { content_sha256: "same" };
            } },
        });`;
        /* The HTML block's sandboxed frame: what it draws is not what this checks. */
        if (url.endsWith("/src/thread/embed-preview.tsx")) source = "export function EmbedPreview() { return null; }";
        if (source !== undefined) return { format: "module", shortCircuit: true, source };
        if (!url.endsWith(".tsx")) return nextLoad(url, context);
        return { format: "module", shortCircuit: true, source: ts.transpileModule(readFileSync(new URL(url), "utf8"), {
            compilerOptions: { module: ts.ModuleKind.ESNext, jsx: ts.JsxEmit.ReactJSX },
        }).outputText };
    },
});

const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', { pretendToBeVisual: true });
const { window } = dom;
/* What ProseMirror measures and jsdom does not lay out. */
const noRects = () => Object.assign([], { item: () => null });
const zeroRect = () => ({ x: 0, y: 0, top: 0, left: 0, bottom: 0, right: 0, width: 0, height: 0, toJSON() {} });
window.Range.prototype.getClientRects = noRects as never;
window.Range.prototype.getBoundingClientRect = zeroRect as never;
window.Element.prototype.getClientRects = noRects as never;
window.document.elementFromPoint = () => null;
for (const [key, value] of Object.entries({
    window, document: window.document, navigator: window.navigator,
    HTMLElement: window.HTMLElement, Element: window.Element, Node: window.Node, Text: window.Text,
    MutationObserver: window.MutationObserver, DOMParser: window.DOMParser, getSelection: window.getSelection.bind(window),
    getComputedStyle: window.getComputedStyle.bind(window),
    requestAnimationFrame: window.requestAnimationFrame.bind(window), cancelAnimationFrame: window.cancelAnimationFrame.bind(window),
    IS_REACT_ACT_ENVIRONMENT: true,
    __asked: asked,
})) {
    Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
}

const { createRoot } = await import("react-dom/client");
const { DocumentEditor } = await import("../src/thread/document-editor.tsx");
const { PageToolsContext } = await import("../src/docpages/page-context.tsx");

const MINUTE = 60_000;

async function open(t: test.TestContext) {
    t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
    Object.assign(asked, { looks: 0, status: "authenticated", refuse: false });
    const root = createRoot(window.document.getElementById("root")!);
    const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const tools = { podId: "pod", path: "/pages/notes.md", botName: "the bot", openFile: () => {}, sendToBot: null, comments: null };
    await act(async () => {
        root.render(createElement(QueryClientProvider, { client: cache },
            createElement(PageToolsContext.Provider, { value: tools }, createElement(DocumentEditor, { podId: "pod", path: "/pages/notes.md", text: "Words" }))));
    });
    t.after(async () => { await act(async () => { root.unmount(); }); });
    return async (ms: number) => {
        for (let at = 0; at < ms; at += 1_000) {
            await act(async () => { t.mock.timers.tick(1_000); for (let turn = 0; turn < 5; turn += 1) await Promise.resolve(); });
        }
    };
}

test("an open page looks at its file, and stops while the session is over", async (t) => {
    const pass = await open(t);
    await pass(MINUTE);
    assert.ok(asked.looks >= 14 && asked.looks <= 16, `${asked.looks} looks in the first minute`);
    asked.status = "unauthenticated";
    asked.looks = 0;
    await pass(5 * MINUTE);
    assert.equal(asked.looks, 0);
    asked.status = "authenticated";
    await pass(MINUTE);
    assert.ok(asked.looks > 0, "and goes on once signed in again");
});

test("a page whose file is gone, or no longer this person's, asks about once a minute", async (t) => {
    const pass = await open(t);
    asked.refuse = true;
    await pass(3 * MINUTE);
    asked.looks = 0;
    await pass(3 * MINUTE);
    assert.ok(asked.looks <= 3, `${asked.looks} looks in three minutes`);
});
