import test, { after, afterEach, before } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import ts from "typescript";
import { JSDOM } from "jsdom";
import { act, createElement } from "react";
import type { Root } from "react-dom/client";

/** The sign-in screen inside the app on this Mac's own install: it opens as
 *  the owner by itself, waits to be asked after a sign-out, says what went
 *  wrong with a way to try again, and falls back to the email sign-in where
 *  the shell has no owner sign-in at all. */

/* The sign-in frame's typeface comes from `next/font`, which only Next's
   compiler can load; a face with no font is all a test needs. */
const NO_FONT = "lemma-test:next-font";

registerHooks({
    resolve(specifier, context, nextResolve) {
        if (specifier === "next/font/google") return { url: NO_FONT, shortCircuit: true };
        return nextResolve(specifier, context);
    },
    load(url, context, nextLoad) {
        if (url === NO_FONT) {
            return { format: "module", shortCircuit: true, source: "export const Albert_Sans = () => ({ className: \"\", style: { fontFamily: \"sans-serif\" }, variable: \"\" });" };
        }
        /* A CSS module's class names, as names: nothing here is styled. */
        if (url.endsWith(".module.css")) return { format: "module", shortCircuit: true, source: "export default new Proxy({}, { get: (_, name) => String(name) });" };
        if (url.endsWith(".css")) return { format: "module", shortCircuit: true, source: "" };
        if (!url.endsWith(".tsx")) return nextLoad(url, context);
        return { format: "module", shortCircuit: true, source: ts.transpileModule(readFileSync(new URL(url), "utf8"), {
            compilerOptions: { module: ts.ModuleKind.ESNext, jsx: ts.JsxEmit.ReactJSX },
        }).outputText };
    },
});

const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', { pretendToBeVisual: true, url: "http://app.lemma.localhost/auth" });
const saved = new Map<string, PropertyDescriptor | undefined>();

before(() => {
    for (const [key, value] of Object.entries({
        window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
        HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, IS_REACT_ACT_ENVIRONMENT: true,
    })) {
        saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
        Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
    }
});

after(() => {
    for (const [key, descriptor] of saved) {
        if (descriptor) Object.defineProperty(globalThis, key, descriptor);
        else delete (globalThis as Record<string, unknown>)[key];
    }
});

let root: Root | null = null;

afterEach(async () => {
    const mounted = root;
    root = null;
    if (mounted) await act(async () => mounted.unmount());
});

/** A promise and the hands that settle it, so a test decides when the
 *  owner's sign-in answers. */
function pending() {
    let resolve!: () => void;
    let reject!: (problem: unknown) => void;
    const promise = new Promise<void>((yes, no) => { resolve = yes; reject = no; });
    return { promise, resolve, reject };
}

async function show(props: { signIn: () => Promise<void>; asksFirst: () => boolean; land: () => void }) {
    const { createRoot } = await import("react-dom/client");
    const { OwnerSignIn } = await import("../src/desktop/owner-sign-in-screen.tsx");
    const container = dom.window.document.getElementById("root")!;
    root = createRoot(container);
    const mounted = root;
    const emailSignIn = createElement("form", { "aria-label": "Sign in with an email" });
    await act(async () => mounted.render(createElement(OwnerSignIn, { emailSignIn, ...props })));
    return container;
}

const heading = (container: Element) => container.querySelector("h1")?.textContent ?? "";
const button = (container: Element, words: string) =>
    [...container.querySelectorAll("button")].find((one) => one.textContent?.includes(words)) ?? null;

test("it opens as the owner by itself, and lands once that is done", async () => {
    const answer = pending();
    let asked = 0;
    let landed = 0;
    const container = await show({ signIn: () => { asked += 1; return answer.promise; }, asksFirst: () => false, land: () => { landed += 1; } });
    assert.equal(asked, 1);
    assert.match(heading(container), /Opening Lemma/);
    // Opening can take a while: the other way in is offered meanwhile.
    assert.ok(button(container, "Sign in with an email instead"));
    await act(async () => answer.resolve());
    assert.equal(landed, 1);
});

test("after a sign-out it waits to be asked", async () => {
    let asked = 0;
    let landed = 0;
    const container = await show({ signIn: async () => { asked += 1; }, asksFirst: () => true, land: () => { landed += 1; } });
    assert.match(heading(container), /Welcome back/);
    assert.equal(asked, 0, "nothing until they press");
    await act(async () => button(container, "Open Lemma")!.click());
    assert.equal(asked, 1);
    assert.equal(landed, 1);
});

test("a failure is said, with a way to try again", async () => {
    let tries = 0;
    let landed = 0;
    const container = await show({
        signIn: async () => {
            tries += 1;
            if (tries === 1) throw new Error("Lemma on this Mac isn’t ready yet (502). Try again in a moment.");
        },
        asksFirst: () => false,
        land: () => { landed += 1; },
    });
    assert.match(heading(container), /Lemma didn’t open/);
    assert.match(container.textContent ?? "", /isn’t ready yet \(502\)/);
    assert.equal(landed, 0);
    await act(async () => button(container, "Try again")!.click());
    assert.equal(tries, 2);
    assert.equal(landed, 1);
});

test("a shell with no owner sign-in goes straight to the email sign-in", async () => {
    const { ShellLacksOwnerSignIn } = await import("../src/desktop/owner-sign-in.ts");
    const container = await show({
        signIn: async () => { throw new ShellLacksOwnerSignIn("Command owner_sign_in not allowed by ACL"); },
        asksFirst: () => false,
        land: () => assert.fail("nothing to land on"),
    });
    assert.doesNotMatch(heading(container), /didn’t open|Opening Lemma|Welcome back/);
    assert.ok(container.querySelector('form[aria-label="Sign in with an email"]'), "the email form");
});

test("choosing the email sign-in while it opens is not undone by the answer", async () => {
    const answer = pending();
    const container = await show({ signIn: () => answer.promise, asksFirst: () => false, land: () => assert.fail("left the email form") });
    await act(async () => button(container, "Sign in with an email instead")!.click());
    await act(async () => answer.resolve());
    assert.ok(container.querySelector('form[aria-label="Sign in with an email"]'), "the email form");
});
