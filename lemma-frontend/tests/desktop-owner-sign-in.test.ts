import test, { afterEach } from "node:test";
import assert from "node:assert/strict";
import { challengeFor } from "../src/desktop/auth-handoff.ts";
import {
    ShellLacksOwnerSignIn, asksBeforeOwnerSignIn, markSignedOutIn, ownerSignInAvailable, ownerSignedOutOnPurpose, signInAsOwner, signInDoor, signedOutIn,
} from "../src/desktop/owner-sign-in.ts";
import { leaveOnPurpose } from "../src/session/leaving.ts";
import { isStandInEmail, nameFromEmail, realEmail, shownEmail } from "../src/auth/stand-in.ts";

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
    // Where an address is a detail beside a name, the stand-in is none.
    assert.equal(realEmail("owner@this-mac.example.com"), "");
    assert.equal(realEmail("sam@acme.com"), "sam@acme.com");
    assert.equal(realEmail(undefined), "");
    // Nor is its local part a name.
    assert.equal(nameFromEmail("owner@this-mac.example.com"), "This Mac’s owner");
    assert.equal(nameFromEmail("sam@acme.com"), "sam");
    assert.equal(nameFromEmail(""), "");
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
    // The app on this Mac's own install: the owner signs in by themselves.
    page({ shell: () => null, info: { version: "0.11.0", mode: "local" } });
    // Both of the page's stores full at sign-out: the first note is refused.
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
    const win = (globalThis as unknown as { window: Record<string, unknown> }).window;
    win.localStorage = stores[0];
    win.sessionStorage = stores[1];

    const steps: string[] = [];
    let askedAtLoad: boolean | null = null;
    await leaveOnPurpose("/", {
        forget: async () => {
            steps.push("forget");
            // The clean-up frees space.
            full = false;
        },
        go: (destination) => {
            steps.push("go " + destination);
            askedAtLoad = ownerSignedOutOnPurpose();
        },
    });
    // The note made after the clean-up landed before the page went, so the
    // load that follows asks instead of signing the owner straight back in.
    assert.deepEqual(steps, ["forget", "go /"]);
    assert.equal(signedOutIn(stores), true);
    assert.equal(askedAtLoad, true);
});

test("leaving notes it before the clean-up and again after, then goes", async () => {
    const steps: string[] = [];
    await leaveOnPurpose("/delete-account?deleted=1", {
        forget: async () => { steps.push("forget"); },
        go: (destination) => steps.push("go " + destination),
        note: () => steps.push("note"),
    });
    assert.deepEqual(steps, ["note", "forget", "note", "go /delete-account?deleted=1"]);
});

/* ── where it is offered ───────────────────────────────────────────── */

/** Install a `window` shaped like the one this runs in: a browser when
 *  `shell` is omitted, the desktop app when it is given. */
function page({ shell, info, deployment = "local", hostname = "app.lemma.localhost" }: {
    shell?: (command: string, args?: Record<string, unknown>) => unknown;
    info?: Record<string, unknown>;
    deployment?: string;
    hostname?: string;
} = {}) {
    const win: Record<string, unknown> = {
        __LEMMA_SITE__: { analyticsKey: "", analyticsHost: "", deployment },
        location: { hostname },
    };
    if (shell) win.__TAURI__ = { core: { invoke: async (command: string, args?: Record<string, unknown>) => shell(command, args) } };
    if (info) win.__LEMMA_DESKTOP__ = info;
    (globalThis as { window?: unknown }).window = win;
}

afterEach(() => {
    delete (globalThis as { window?: unknown }).window;
});

test("a browser signs in with an email", () => {
    page({ deployment: "local" });
    assert.equal(ownerSignInAvailable(), false);
    assert.equal(signInDoor(), "email");
    page({ deployment: "hosted", hostname: "lemma.work" });
    assert.equal(ownerSignInAvailable(), false);
    assert.equal(signInDoor(), "email");
});

test("the app on a hosted workspace signs in through the system browser", () => {
    page({ shell: () => null, deployment: "hosted", hostname: "lemma.work", info: { version: "0.11.0", mode: "hosted" } });
    assert.equal(ownerSignInAvailable(), false);
    assert.equal(signInDoor(), "browser");
});

test("the app on its own install opens as this Mac's owner", () => {
    page({ shell: () => null, info: { version: "0.11.0", mode: "local" } });
    assert.equal(ownerSignInAvailable(), true);
    assert.equal(signInDoor(), "owner");
    // Its window moved to a shared address has no shell to vouch for anyone.
    page({ shell: () => null, hostname: "192.168.1.20", info: { version: "0.11.0", mode: "local" } });
    assert.equal(ownerSignInAvailable(), false);
    assert.equal(signInDoor(), "email");
});

test("a shell older than the page has no owner sign-in, and says so as that", async () => {
    // What Tauri answers for a command the shell never granted, or never had.
    for (const refusal of [
        "Command owner_sign_in not allowed by ACL",
        "Command owner_sign_in not found",
        "owner_sign_in not allowed. Command not found",
    ]) {
        const { fetcher } = recordingFetch([200]);
        await assert.rejects(
            signInAsOwner(fetcher, async () => { throw refusal; }),
            (error: unknown) => error instanceof ShellLacksOwnerSignIn,
            refusal,
        );
    }
    // A refusal the shell does have words for is still an error to show.
    const { fetcher } = recordingFetch([200]);
    await assert.rejects(
        signInAsOwner(fetcher, async () => { throw "Lemma on this Mac isn’t running"; }),
        (error: unknown) => error instanceof Error && !(error instanceof ShellLacksOwnerSignIn),
    );
});
