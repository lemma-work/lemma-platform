import test from "node:test";
import assert from "node:assert/strict";
import { challengeFor } from "../src/desktop/auth-handoff.ts";
import { asksBeforeOwnerSignIn, markSignedOutIn, signInAsOwner, signedOutIn } from "../src/desktop/owner-sign-in.ts";
import { isStandInEmail, shownEmail } from "../src/auth/stand-in.ts";

/** The app opens as this Mac's owner over the desktop hand-off: the page
 *  opens a request, the shell vouches for the owner, and the page redeems the
 *  request with the verifier it never sent anywhere else. */

type Call = { body: Record<string, string>; headers: Record<string, string> };

function recordingFetch(answers: number[]) {
    const calls: Call[] = [];
    const fetcher = (async (_url: string, init: RequestInit) => {
        calls.push({ body: JSON.parse(String(init.body)), headers: init.headers as Record<string, string> });
        const status = answers.shift() ?? 500;
        return new Response(status === 200 && calls.length === 1 ? JSON.stringify({ request_id: "desktop-request-123456789", expires_in_seconds: 300 }) : "{}", { status });
    }) as unknown as typeof fetch;
    return { calls, fetcher };
}

test("the shell is asked about the request the page opened, and the page redeems it", async () => {
    const { calls, fetcher } = recordingFetch([200, 200]);
    const asked: unknown[] = [];
    await signInAsOwner(fetcher, async (command, args) => { asked.push([command, args]); });

    assert.deepEqual(asked, [["owner_sign_in", { requestId: "desktop-request-123456789" }]]);
    const [opened, redeemed] = calls;
    assert.equal(redeemed.body.request_id, "desktop-request-123456789");
    // The challenge sent first is the verifier redeemed last; the shell saw
    // neither.
    assert.equal(opened.body.code_challenge, await challengeFor(redeemed.body.code_verifier));
    assert.equal(redeemed.headers["st-auth-mode"], "cookie");
    assert.ok(!JSON.stringify(asked).includes(redeemed.body.code_verifier));
});

test("what the shell refused with is what the person reads", async () => {
    const { calls, fetcher } = recordingFetch([200]);
    await assert.rejects(
        signInAsOwner(fetcher, async () => { throw "only the Lemma workspace on this Mac can change this Mac's settings"; }),
        /only the Lemma workspace on this Mac/,
    );
    assert.equal(calls.length, 1, "nothing was redeemed after a refusal");
});

test("a server that is not up yet is said plainly", async () => {
    const { fetcher } = recordingFetch([502]);
    await assert.rejects(signInAsOwner(fetcher, async () => undefined), /isn’t ready yet \(502\)/);
});

test("the owner's stand-in address is never shown as an address", () => {
    assert.ok(isStandInEmail("owner@this-mac.example.com"));
    assert.ok(isStandInEmail(" Owner@This-Mac.Example.com "));
    assert.ok(!isStandInEmail("owner@example.com"));
    assert.ok(!isStandInEmail(null));
    assert.equal(shownEmail("owner@this-mac.example.com"), "this Mac’s owner");
    assert.equal(shownEmail("sam@acme.com"), "sam@acme.com");
});

/* ── leaving on purpose ─────────────────────────────────────────────── */

function memoryStore(refuse = false): Storage {
    const items = new Map<string, string>();
    return {
        get length() { return items.size; },
        clear: () => items.clear(),
        getItem: (key: string) => items.get(key) ?? null,
        key: (index: number) => [...items.keys()][index] ?? null,
        removeItem: (key: string) => { items.delete(key); },
        setItem: (key: string, value: string) => {
            if (refuse) throw new DOMException("The quota has been exceeded.", "QuotaExceededError");
            items.set(key, value);
        },
    };
}

test("leaving on purpose is kept where it can be, and a full store does not throw", () => {
    const full = memoryStore(true);
    const session = memoryStore();
    // A local storage that refuses the write must not stop the sign-out after
    // it, and the reload that follows must still not sign the owner back in.
    assert.equal(markSignedOutIn([full, session]), true);
    assert.equal(signedOutIn([full, session]), true);
    assert.equal(signedOutIn([memoryStore(), memoryStore()]), false);
    assert.equal(markSignedOutIn([memoryStore(true)]), false);
});

test("a sign-out no store would keep still is not undone by the reload after it", () => {
    // Signing out writes the note, then the page reloads into the same stores.
    const refusing = [memoryStore(true), memoryStore(true)];
    assert.equal(markSignedOutIn(refusing), false);
    // Nothing remembered it, so the owner is asked rather than signed in again.
    assert.equal(asksBeforeOwnerSignIn(refusing), true);

    const kept = [memoryStore()];
    assert.equal(asksBeforeOwnerSignIn(kept), false, "no sign-out yet: in at once");
    markSignedOutIn(kept);
    assert.equal(asksBeforeOwnerSignIn(kept), true, "after one: asked");
});

test("a sign-out refused by full stores is noted once the clean-up frees them", async () => {
    // Both stores full at sign-out: the first note is refused.
    let full = true;
    const store = (): Storage => {
        const items = new Map<string, string>();
        return {
            get length() { return items.size; },
            clear: () => items.clear(),
            getItem: (key: string) => items.get(key) ?? null,
            key: (index: number) => [...items.keys()][index] ?? null,
            removeItem: (key: string) => { items.delete(key); },
            setItem: (key: string, value: string) => {
                if (full) throw new DOMException("The quota has been exceeded.", "QuotaExceededError");
                items.set(key, value);
            },
        };
    };
    const stores = [store(), store()];
    assert.equal(markSignedOutIn(stores), false);
    // The clean-up frees space; the second note, made just before the page
    // goes, lands -- so the reload asks instead of signing the owner in.
    full = false;
    assert.equal(markSignedOutIn(stores), true);
    assert.equal(asksBeforeOwnerSignIn(stores), true);

    // And sign-out and leave do make that second note, after the clean-up.
    const { readFile } = await import("node:fs/promises");
    const session = await readFile(new URL("../src/session/session.tsx", import.meta.url), "utf8");
    assert.match(session, /forgetHere\("\/", rememberOwnerSignedOut\)/);
    assert.match(session, /forgetHere\(destination, rememberOwnerSignedOut\)/);
    assert.ok(
        session.indexOf("beforeLeaving?.();") < session.indexOf("window.location.assign(destination);")
            && session.indexOf("await forgetOnDevice();") < session.indexOf("beforeLeaving?.();"),
        "after the clean-up, before the page goes",
    );
});
