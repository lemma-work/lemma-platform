import { onApi } from "@/auth/config";
import { awaitSession, challengeFor, createVerifier } from "./auth-handoff";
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

function local(): Storage | null {
    try {
        return typeof window === "undefined" ? null : window.localStorage;
    } catch {
        return null;
    }
}

/** Whoever was signed in here signed out themselves, and should not be signed
 *  straight back in. */
export function ownerSignedOutOnPurpose(): boolean {
    return local()?.getItem(SIGNED_OUT_KEY) === "1";
}

export function rememberOwnerSignedOut(): void {
    if (ownerSignInAvailable()) local()?.setItem(SIGNED_OUT_KEY, "1");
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
        throw new Error(typeof error === "string" ? error : error instanceof Error ? error.message : "Lemma on this Mac couldn’t sign you in.");
    }
    await awaitSession(
        { requestId, verifier, browserUrl: "", expiresAt: Date.now() + REQUEST_LIFETIME_MS },
        () => false,
        fetcher,
    );
    local()?.removeItem(SIGNED_OUT_KEY);
}
