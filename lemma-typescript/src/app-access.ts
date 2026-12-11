/**
 * The app host's sign-in page: trade the API session for this host's app cookie.
 *
 * The server inlines this file's own bundle (`public/lemma-app-access.js`) into
 * that page, so it imports nothing that brings the SDK with it: no SuperTokens,
 * no `HttpClient`, no `AuthManager`. Loading the whole client for three
 * requests cost a ~1 MB download on every first visit to an app. The calls are
 * written out with `fetch` instead, and say what each header is for.
 */
import tabsLockModule from "browser-tabs-lock";
import { HostRefusedError, askHostForAppAccess, isEmbeddedInHost } from "./embedded.js";

export interface AppAccessOptions {
  apiUrl: string;
  authUrl: string;
  /** Where "Go to Lemma" leads when this account may not open the app. */
  homeUrl?: string;
}

interface AppAccessTicket {
  ticket: string;
  expires_in_seconds: number;
}

type AccessFailure = "signed-out" | "denied" | "agent-denied" | "unavailable";
type PageState = "checking" | AccessFailure | "blocked";

/** One heading and one sentence per state, and the action that state offers. */
const COPY: Record<PageState, { title: string; message: string }> = {
  checking: { title: "Opening this app", message: "Checking that it’s shared with you." },
  "signed-out": { title: "Sign in to open this app", message: "This app is private. Sign in with the Lemma account it’s shared with, and you’ll come straight back here." },
  denied: { title: "This app isn’t shared with you", message: "You’re signed in, but this account can’t open it. Ask the person who shared the link to give you access." },
  // An agent's browser. Its person can usually open the app, so "not shared
  // with you" sent people hunting for a sharing problem that wasn't there.
  "agent-denied": { title: "This agent can’t open this app", message: "An agent opens only apps in the pod it’s working in, and only ones it’s been given access to. Your own access is unchanged." },
  unavailable: { title: "We couldn’t check your access", message: "Something went wrong on our side. Try again in a moment." },
  blocked: { title: "Your browser blocked app access", message: "Allow cookies for this site, then try again." },
};

/** The API's refusal of an agent's login (``AppAgentAccessDeniedError``). */
const AGENT_REFUSED = "APP_ACCESS_AGENT_REFUSED";
const TIMEOUT_MS = 10_000;
/**
 * Set just before the reload that should open the app. Finding it again, a
 * moment later, on this page means the server did not see the cookie it set:
 * the browser refused it. Read instead of asking the server first, which cost
 * a round trip -- and a fetch of the app's page -- on every successful visit.
 */
/** Refreshes one visit may spend. Two, because a browser still holding a
 *  cookie from an older cookie domain spends the first one clearing it. */
const MAX_REFRESHES = 2;

/** Abort after `TIMEOUT_MS`. Not `AbortSignal.timeout`, which Safari 15 lacks. */
function deadline(): AbortSignal {
  const controller = new AbortController();
  setTimeout(() => controller.abort(new Error("No answer in time")), TIMEOUT_MS);
  return controller.signal;
}

/** The session service answered a refresh with neither tokens nor "signed out". */
class RefreshFailed extends Error {
  constructor(readonly status: number) {
    super(`Session refresh failed (${status})`);
  }
}

function hasCookie(name: string): boolean {
  return document.cookie.split(";").some((part) => part.trim().startsWith(`${name}=`));
}

/** An answer from the API that is not a ticket. */
class Refusal extends Error {
  constructor(readonly status: number, readonly code?: string) {
    super(`The API answered ${status}`);
  }
}

function failureKind(error: unknown): AccessFailure {
  if (error instanceof HostRefusedError) return "denied";
  if (error instanceof Refusal && error.status === 401) return "signed-out";
  if (error instanceof Refusal && error.code === AGENT_REFUSED) return "agent-denied";
  if (error instanceof Refusal && (error.status === 403 || error.status === 404)) return "denied";
  return "unavailable";
}

function signInUrlForApp(authUrl: string, redirectUri: string): string {
  const url = new URL(authUrl);
  // Hosted settings may name the portal's origin. Its sign-in screen lives
  // under /auth; an explicit configured portal path is already complete.
  if (url.pathname === "/") url.pathname = "/auth";
  url.searchParams.set("redirect_uri", redirectUri);
  return url.toString();
}

function apiPath(options: AppAccessOptions, path: string): string {
  return `${options.apiUrl.replace(/\/+$/, "")}${path}`;
}

/**
 * Ask the session service for a new access token, as SuperTokens' own refresh
 * does: the same endpoint, the same headers, the API's cookies. True when it
 * issued one; false when it said the session is over.
 */
async function refreshMainSession(options: AppAccessOptions, seen: number): Promise<boolean> {
  // One deadline for the whole refresh, time queued behind another tab included.
  const signal = deadline();
  const release = await takeRefreshLock(signal);
  // No lock any tab could share: refreshing could race another tab's
  // refresh and end the session. Signing in again spends no refresh token.
  if (!release) return false;
  try {
    // A tab that waited on a refresh that succeeded since its ticket was
    // refused already has its cookies: it asks again without spending another.
    if (refreshGeneration() !== seen) return true;
    const refreshed = await postRefresh(options, signal);
    if (refreshed) markRefreshed();
    return refreshed;
  } finally {
    await untilAborted(release(), signal).catch(() => undefined);
  }
}

/** `work`, or the deadline's reason once it passes, whichever comes first. */
function untilAborted<T>(work: Promise<T>, signal: AbortSignal): Promise<T> {
  if (signal.aborted) return Promise.reject(signal.reason);
  return new Promise<T>((resolve, reject) => {
    const abort = () => reject(signal.reason);
    signal.addEventListener("abort", abort, { once: true });
    work.then(
      (value) => { signal.removeEventListener("abort", abort); resolve(value); },
      (error: unknown) => { signal.removeEventListener("abort", abort); reject(error); },
    );
  });
}

/**
 * Two tabs refreshing at once would both send the same refresh token; the
 * second reads as token theft and ends the session for both. This is the
 * lock SuperTokens' own client takes, by its name, so the app's SDK in
 * another tab of this origin waits on the gate too. It lives in
 * `localStorage`; where that is refused, the browser's own Web Locks keep
 * this origin's tabs apart instead. Null where neither exists.
 */
async function takeRefreshLock(signal: AbortSignal): Promise<(() => Promise<void>) | null> {
  const lock = new TabsLock();
  try {
    for (;;) {
      // The library times its wait by the wall clock, which can stall it:
      // the deadline decides, and a lock that arrives after it is let go.
      const attempt = lock.acquireLock(REFRESH_LOCK, 1000);
      const acquired = await untilAborted(attempt, signal).catch((error: unknown) => {
        if (signal.aborted) void attempt.then((late) => (late ? lock.releaseLock(REFRESH_LOCK) : undefined), () => undefined);
        throw error;
      });
      if (acquired) return () => lock.releaseLock(REFRESH_LOCK);
      if (signal.aborted) throw signal.reason;
    }
  } catch (error) {
    if (signal.aborted) throw error;
  }
  return takeWebLock(signal);
}

function takeWebLock(signal: AbortSignal): Promise<(() => Promise<void>) | null> {
  const locks = typeof navigator === "undefined" ? undefined : navigator.locks;
  if (!locks) return Promise.resolve(null);
  return new Promise((resolve, reject) => {
    locks
      .request(REFRESH_LOCK, { signal }, () => new Promise<void>((done) => {
        resolve(async () => done());
      }))
      .catch(reject);
  });
}

const REFRESH_LOCK = "REFRESH_TOKEN_USE";

type TabsLock = InstanceType<typeof tabsLockModule>;
// A CommonJS module: under Node's rules (this package is "type": "module",
// which the bundler follows) the default import is its whole `exports`, and
// the class is that object's `default`. Test runners hand over the class.
const TabsLock: typeof tabsLockModule =
  (tabsLockModule as unknown as { default?: typeof tabsLockModule }).default ?? tabsLockModule;
const REFRESH_GENERATION = "lemma:app-access:session-refresh-generation";

/** How many refreshes this app's tabs have made: an order, where a clock is not. */
function refreshGeneration(): number {
  try {
    return Number(window.localStorage.getItem(REFRESH_GENERATION)) || 0;
  } catch {
    return 0;
  }
}

function markRefreshed(): void {
  try {
    window.localStorage.setItem(REFRESH_GENERATION, String(refreshGeneration() + 1));
  } catch {
    // Without storage the lock still keeps refreshes apart; each just spends its own.
  }
}

async function postRefresh(options: AppAccessOptions, signal: AbortSignal): Promise<boolean> {
  const response = await fetch(apiPath(options, "/st/auth/session/refresh"), {
    method: "POST",
    credentials: "include",
    // `rid` is the custom header SuperTokens' anti-CSRF check looks for, and
    // `st-auth-mode` keeps the new tokens in cookies rather than headers.
    headers: { rid: "session", "st-auth-mode": "cookie" },
    signal,
  });
  if (response.ok) {
    // The new front token came back in a header this page does not keep. An
    // update marker left with no front token beside it tells the app's SDK
    // there is no session, without asking; with neither, it asks the server.
    if (!hasCookie("sFrontToken")) forgetSessionMarkers();
    return true;
  }
  if (response.status !== 401) throw new RefreshFailed(response.status);
  // The server answered: this session is over. Forget what this host still
  // remembers of it, so the app's own SDK does not offer it again.
  forgetSessionMarkers();
  return false;
}

/** SuperTokens' markers of a session on this page. */
const SESSION_MARKERS = ["sFrontToken", "st-last-access-token-update", "sAntiCsrf"];

/**
 * Expire the session markers wherever this page can see them: on this host,
 * and on each parent domain, where a page cannot tell one is set until it is
 * gone. Run only once the server has refused the session, so nothing still
 * good goes with them.
 */
function forgetSessionMarkers(): void {
  const labels = window.location.hostname.split(".");
  // Never the bare suffix (`work`): no browser keeps a cookie there.
  const domains = labels.slice(1, -1).map((_, index) => labels.slice(index + 1).join("."));
  const secure = window.location.protocol === "https:" ? "; secure" : "";
  for (const name of SESSION_MARKERS) {
    const expired = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/${secure}`;
    document.cookie = expired;
    for (const domain of domains) document.cookie = `${expired}; domain=${domain}`;
  }
}

/** A ticket for this page's own origin, read with the API's session cookie. */
async function requestTicket(options: AppAccessOptions): Promise<AppAccessTicket> {
  for (let refreshes = 0; ; refreshes += 1) {
    const seen = refreshGeneration();
    // The API names the app from this request's Origin, so there is no body.
    const response = await fetch(apiPath(options, "/apps/access/tickets"), {
      method: "POST",
      credentials: "include",
      headers: { Accept: "application/json", rid: "session" },
      cache: "no-store",
      signal: deadline(),
    });
    if (response.ok) return (await response.json()) as AppAccessTicket;
    const code = await response.json().then(
      (body: unknown) => (body && typeof body === "object" && typeof (body as { code?: unknown }).code === "string" ? (body as { code: string }).code : undefined),
      () => undefined,
    );
    const refusal = new Refusal(response.status, code);
    // An expired access token, with a refresh token still good, is a 401 too.
    if (response.status !== 401 || refreshes >= MAX_REFRESHES || !(await refreshMainSession(options, seen))) throw refusal;
  }
}

async function redeem(ticket: string, embedded: boolean): Promise<void> {
  // Framed in an AI tool, the server sets a cookie made for that frame: one a
  // browser sends from inside another site's page, kept to that page.
  const body = embedded ? { ticket, embedded: true } : { ticket };
  const response = await fetch("/_lemma/app-access/redeem", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    credentials: "same-origin", cache: "no-store", signal: deadline(),
  });
  // A refused ticket was issued seconds ago for this origin, so it is never
  // "signed out" -- only something to try again.
  if (!response.ok) throw new Error("App access could not be established");
}

/** Runs only in the server-owned sign-in page, before any private app code loads. */
export async function startAppAccess(options: AppAccessOptions): Promise<void> {
  const title = document.getElementById("app-access-title");
  const status = document.getElementById("app-access-status");
  const signIn = document.getElementById("app-access-sign-in") as HTMLAnchorElement | null;
  const retry = document.getElementById("app-access-retry") as HTMLButtonElement | null;
  const home = document.getElementById("app-access-home") as HTMLAnchorElement | null;
  const host = document.getElementById("app-access-host");
  if (!status || !signIn || !retry) return;
  // The browser knows the address it asked for; the server's page names none.
  if (host) host.textContent = window.location.host;
  const show = (state: PageState) => {
    document.body.dataset.state = state;
    if (title) title.textContent = COPY[state].title;
    status.textContent = COPY[state].message;
    retry.hidden = state !== "unavailable" && state !== "blocked";
    signIn.hidden = state !== "signed-out";
    if (home) {
      home.hidden = state !== "denied";
      if (options.homeUrl) home.href = options.homeUrl;
    }
    if (state === "signed-out") {
      signIn.href = signInUrlForApp(options.authUrl, window.location.href);
      // In a workspace tab, sign in at the top: the portal is not framed.
      signIn.target = window.parent === window ? "_self" : "_top";
      signIn.focus();
    }
  };
  retry.onclick = () => { void startAppAccess(options); };
  show("checking");
  try {
    // Framed in an AI tool there is no Lemma session to read a ticket with;
    // the Lemma view around the frame mints one from the tool's connection.
    const embedded = isEmbeddedInHost();
    const ticket = embedded ? await askHostForAppAccess() : (await requestTicket(options)).ticket;
    await redeem(ticket, embedded);
    // HttpOnly cookies cannot be read by JavaScript. Ask the server before
    // reloading, so a browser that refuses the cookie cannot enter a loop.
    const verified = await fetch("/", { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/octet-stream" }, signal: deadline() });
    if (verified.status === 401) { show("blocked"); return; }
    if (!verified.ok) { show("unavailable"); return; }
    // Replacing the same URL with a fragment can be a same-document navigation.
    window.location.reload();
  } catch (error) {
    show(failureKind(error));
  }
}
