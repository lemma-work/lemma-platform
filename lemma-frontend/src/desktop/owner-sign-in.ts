import { onApi } from "@/auth/config";
import { awaitSession, challengeFor, createVerifier, shouldUseBrowserHandoff } from "./auth-handoff";
import { desktopBridgeAvailable, desktopInfo, invoke } from "./bridge";

/** This Mac's owner, signed in by the app: no email, no password.
 *
 *  A local install is one person's computer, and the sign-up form it used to
 *  open with asked for an address and a password for an account that exists
 *  only here, behind a server that cannot send the mail to reset it. Now the
 *  app vouches for its owner instead, over the desktop hand-off the hosted
 *  sign-in already uses:
 *
 *   1. `POST /auth/desktop/requests` with a PKCE challenge; the verifier stays
 *      in this page.
 *   2. `owner_sign_in` asks the shell to have locald complete that request for
 *      the owner, with a key only locald and the backend hold. The shell
 *      answers only this installation's own workspace on its loopback origin.
 *   3. `POST /auth/desktop/session` with the verifier, which sets this page's
 *      session cookies.
 *
 *  Who the owner is, and why a request id alone is still worth nothing, is in
 *  `lemma-backend/app/modules/identity/services/mac_owner.py`.
 *
 *  Signing out on purpose is remembered, so the app does not sign straight
 *  back in: the next sign-in screen offers the owner as a button instead,
 *  beside signing in with an email (somebody the owner invited, on this Mac).
 */

const SIGNED_OUT_KEY = "lemma.owner.signed-out";

/** Only inside the app's own window, on a local install. A browser, the
 *  hosted site in the app, and a shared link all sign in the usual way. */
export function ownerSignInAvailable(): boolean {
    return desktopBridgeAvailable() && desktopInfo()?.mode !== "hosted";
}

/** Which sign-in the portal opens with: the system browser for the app on a
 *  hosted workspace, the owner's for the app on its own install, the email
 *  form everywhere else. */
export function signInDoor(): "browser" | "owner" | "email" {
    if (shouldUseBrowserHandoff()) return "browser";
    return ownerSignInAvailable() ? "owner" : "email";
}

/** The shell cannot sign the owner in at all: it predates `owner_sign_in`.
 *  locald updates the frontend pack apart from the app, so a pack newer than
 *  its shell is ordinary, and that shell refuses the command as not granted
 *  (or, built without the grant check, as not found). Nothing the person
 *  presses changes that, so the email sign-in is the way in, not an error. */
export class ShellLacksOwnerSignIn extends Error {}

/** Whether `said` is a shell's refusal of a command it does not have. */
export function refusesUnknownCommand(said: string): boolean {
    return /owner_sign_in not allowed by ACL|Command owner_sign_in not found|owner_sign_in not allowed\. Command not found/i.test(said);
}

/* The marker is all that stands between leaving and being signed straight
   back in, so it has two places: this app's local storage, which outlasts a
   restart, and its session storage, which outlasts the reload that follows
   when local storage refuses the write. Every read and write is guarded: a
   write that threw out of sign-out used to skip the clean-up after it. */
function stores(): Storage[] {
    if (typeof window === "undefined") return [];
    const found: Storage[] = [];
    for (const open of [() => window.localStorage, () => window.sessionStorage]) {
        try {
            found.push(open());
        } catch {
            /* Blocked: the other one, then. */
        }
    }
    return found;
}

/** Whether any of `stores` says the person here left on purpose. */
export function signedOutIn(stores: readonly Storage[]): boolean {
    return stores.some((store) => {
        try {
            return store.getItem(SIGNED_OUT_KEY) === "1";
        } catch {
            return false;
        }
    });
}

/** Note in the first of `stores` that takes it that the person left on
 *  purpose. Never throws; false only when none of them would keep it. */
export function markSignedOutIn(stores: readonly Storage[]): boolean {
    for (const store of stores) {
        try {
            store.setItem(SIGNED_OUT_KEY, "1");
            return true;
        } catch {
            /* Full or refused: the next one. */
        }
    }
    return false;
}

/** Whether any of `stores` would keep a note at all. */
function remembersIn(stores: readonly Storage[]): boolean {
    const probe = SIGNED_OUT_KEY + ".probe";
    return stores.some((store) => {
        try {
            store.setItem(probe, "1");
            store.removeItem(probe);
            return true;
        } catch {
            return false;
        }
    });
}

/** Whether the owner is offered a button rather than signed in at once: they
 *  left on purpose, or this app has nowhere it could have noted that they
 *  did. With every store refusing, a sign-out could not be remembered across
 *  the reload that follows it, so the app never signs in by itself there --
 *  one press, rather than an owner who cannot stay signed out. */
export function asksBeforeOwnerSignIn(stores: readonly Storage[]): boolean {
    return signedOutIn(stores) || !remembersIn(stores);
}

/** Whoever was signed in here signed out themselves, and should not be signed
 *  straight back in -- or this app could not have remembered if they had. */
export function ownerSignedOutOnPurpose(): boolean {
    return asksBeforeOwnerSignIn(stores());
}

/** Called on every way of leaving on purpose -- signing out, using another
 *  account, deleting the account. Never throws, so what leaving does next
 *  always runs. */
export function rememberOwnerSignedOut(): void {
    if (ownerSignInAvailable()) markSignedOutIn(stores());
}

function forgetOwnerSignedOut(): void {
    for (const store of stores()) {
        try {
            store.removeItem(SIGNED_OUT_KEY);
        } catch {
            /* Nothing to undo there. */
        }
    }
}

/** How long a request waits for the app; the backend gives it longer. */
const REQUEST_LIFETIME_MS = 60_000;

type Shell = (command: "owner_sign_in", args: { requestId: string }) => Promise<unknown>;

/** Sign the owner in, in this page. Rejects with words a person can read. */
export async function signInAsOwner(
    fetcher: typeof fetch = fetch,
    shell: Shell = (command, args) => invoke(command, args),
): Promise<void> {
    const verifier = createVerifier();
    const response = await fetcher(onApi("/auth/desktop/requests"), {
        method: "POST",
        credentials: "include",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ code_challenge: await challengeFor(verifier) }),
    });
    if (!response.ok) throw new Error(`Lemma on this Mac isn’t ready yet (${response.status}). Try again in a moment.`);
    const { request_id: requestId } = (await response.json()) as { request_id: string };
    try {
        await shell("owner_sign_in", { requestId });
    } catch (error) {
        const said = typeof error === "string" ? error : error instanceof Error ? error.message : "";
        if (refusesUnknownCommand(said)) throw new ShellLacksOwnerSignIn(said);
        throw new Error(said || "Lemma on this Mac couldn’t sign you in.");
    }
    await awaitSession(
        { requestId, verifier, browserUrl: "", expiresAt: Date.now() + REQUEST_LIFETIME_MS },
        () => false,
        fetcher,
    );
    forgetOwnerSignedOut();
}
