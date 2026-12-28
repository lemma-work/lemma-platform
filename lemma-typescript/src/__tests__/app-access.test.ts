// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import TabsLock from "browser-tabs-lock";
import { startAppAccess } from "../app-access.js";

const options = { apiUrl: "https://api.example.test", authUrl: "https://workspace.example.test/auth" };
const REFRESH_URL = "https://api.example.test/st/auth/session/refresh";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const issued = () => json({ ticket: "signed-ticket", expires_in_seconds: 60 });
const refused = (status: number) => json({ message: "No" }, status);
const reload = vi.fn();

const statusText = () => document.getElementById("app-access-status")?.textContent;
const titleText = () => document.getElementById("app-access-title")?.textContent;
const home = () => document.getElementById("app-access-home") as HTMLAnchorElement;
const signIn = () => document.getElementById("app-access-sign-in") as HTMLAnchorElement;
const retry = () => document.getElementById("app-access-retry") as HTMLButtonElement;
const calledUrls = () => vi.mocked(fetch).mock.calls.map(([url]) => String(url));
const refreshes = () => calledUrls().filter((url) => url === REFRESH_URL).length;

/** Answer the session service's refresh with `refresh`, everything else in order from `rest`. */
function serve(refresh: () => Response | Promise<Response>, ...rest: Response[]) {
  vi.mocked(fetch).mockImplementation(async (input) => {
    if (String(input) === REFRESH_URL) return refresh();
    const next = rest.shift();
    if (!next) throw new Error(`unexpected request to ${String(input)}`);
    return next;
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  document.body.innerHTML = '<h1 id="app-access-title"></h1><p id="app-access-status"></p><p id="app-access-host"></p><a id="app-access-sign-in"></a><button id="app-access-retry"></button><a id="app-access-home"></a>';
  vi.stubGlobal("fetch", vi.fn());
  vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, href: window.location.href, reload } as Location);
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });

describe("app access sign-in page", () => {
  it("trades a ticket for this host's cookie, then reloads", async () => {
    serve(() => refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
    await startAppAccess(options);

    const [ticketUrl, ticketInit] = vi.mocked(fetch).mock.calls[0];
    expect(String(ticketUrl)).toBe("https://api.example.test/apps/access/tickets");
    expect(ticketInit).toMatchObject({ method: "POST", credentials: "include" });
    expect((ticketInit as RequestInit).headers).toMatchObject({ rid: "session" });
    const [redeemUrl, redeemInit] = vi.mocked(fetch).mock.calls[1];
    expect(redeemUrl).toBe("/_lemma/app-access/redeem");
    expect(redeemInit).toMatchObject({ method: "POST", credentials: "same-origin", body: JSON.stringify({ ticket: "signed-ticket" }) });
    // The server, not a guess, says the cookie arrived before the reload.
    const [verifyUrl, verifyInit] = vi.mocked(fetch).mock.calls[2];
    expect(verifyUrl).toBe("/");
    expect(verifyInit).toMatchObject({ credentials: "same-origin", cache: "no-store" });
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("offers sign-in, returning here, once a session refresh is refused", async () => {
    serve(() => refused(401), refused(401));
    await startAppAccess({ ...options, authUrl: "https://workspace.example.test" });

    const destination = new URL(signIn().href);
    expect(destination.origin).toBe("https://workspace.example.test");
    expect(destination.pathname).toBe("/auth");
    expect(destination.searchParams.get("redirect_uri")).toBe(window.location.href);
    expect(signIn().hidden).toBe(false);
    expect(signIn().target).toBe("_self");
    expect(retry().hidden).toBe(true);
    expect(titleText()).toBe("Sign in to open this app");
    expect(document.body.dataset.state).toBe("signed-out");
    expect(document.getElementById("app-access-host")?.textContent).toBe(window.location.host);
    expect(refreshes()).toBe(1);
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("refreshes the way SuperTokens does: the API's cookies, its custom header, cookie mode", async () => {
    serve(() => refused(401), refused(401));
    await startAppAccess(options);
    const [, init] = vi.mocked(fetch).mock.calls.find(([url]) => String(url) === REFRESH_URL)!;
    expect(init).toMatchObject({ method: "POST", credentials: "include", headers: { rid: "session", "st-auth-mode": "cookie" } });
  });

  it("asks again after a successful refresh", async () => {
    serve(() => new Response("{}"), refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
    await startAppAccess(options);
    expect(refreshes()).toBe(1);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  describe("with the cross-tab refresh lock", () => {
    const LOCK_KEY = "browser-tabs-lock-key-REFRESH_TOKEN_USE";
    const GENERATION = "lemma:app-access:session-refresh-generation";
    afterEach(() => window.localStorage.clear());

    it("refreshes only while holding SuperTokens' own lock, so no tab sends one refresh token alongside another", async () => {
      let heldDuringRefresh = false;
      serve(() => { heldDuringRefresh = window.localStorage.getItem(LOCK_KEY) !== null; return new Response("{}"); }, refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
      await startAppAccess(options);
      expect(heldDuringRefresh).toBe(true);
      expect(window.localStorage.getItem(LOCK_KEY)).toBeNull();
      expect(refreshes()).toBe(1);
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it("asks again without refreshing when another tab refreshed while it waited", async () => {
      const acquire = TabsLock.prototype.acquireLock;
      vi.spyOn(TabsLock.prototype, "acquireLock").mockImplementation(function (this: TabsLock, ...args) {
        window.localStorage.setItem(GENERATION, "1");
        return acquire.apply(this, args);
      });
      serve(() => new Response("{}"), refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
      await startAppAccess(options);
      expect(refreshes()).toBe(0);
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it("still refreshes after an older refresh, whatever the clock says", async () => {
      window.localStorage.setItem(GENERATION, "7");
      serve(() => new Response("{}"), refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
      await startAppAccess(options);
      expect(refreshes()).toBe(1);
      expect(window.localStorage.getItem(GENERATION)).toBe("8");
    });

    it("counts time queued for the lock against the refresh's deadline", async () => {
      vi.useFakeTimers();
      vi.spyOn(TabsLock.prototype, "acquireLock").mockImplementation(() => new Promise((resolve) => setTimeout(() => resolve(false), 1000)));
      serve(() => new Response("{}"), refused(401));
      const started = startAppAccess(options);
      await vi.advanceTimersByTimeAsync(11_001);
      await started;
      expect(titleText()).toBe("We couldn’t check your access");
      expect(refreshes()).toBe(0);
    });

    it("gives up at the deadline on a lock that never answers, and lets go of one that arrives late", async () => {
      vi.useFakeTimers();
      let arrive!: (acquired: boolean) => void;
      vi.spyOn(TabsLock.prototype, "acquireLock").mockImplementation(() => new Promise((resolve) => { arrive = resolve; }));
      const release = vi.spyOn(TabsLock.prototype, "releaseLock").mockResolvedValue();
      serve(() => new Response("{}"), refused(401));
      const started = startAppAccess(options);
      await vi.advanceTimersByTimeAsync(10_001);
      await started;
      expect(titleText()).toBe("We couldn’t check your access");
      expect(refreshes()).toBe(0);
      arrive(true);
      await vi.advanceTimersByTimeAsync(0);
      expect(release).toHaveBeenCalledWith("REFRESH_TOKEN_USE");
    });

    it("does not wait past the deadline for the lock to be let go", async () => {
      vi.useFakeTimers();
      vi.spyOn(TabsLock.prototype, "acquireLock").mockResolvedValue(true);
      vi.spyOn(TabsLock.prototype, "releaseLock").mockImplementation(() => new Promise(() => undefined));
      serve(() => new Response("{}"), refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
      const started = startAppAccess(options);
      await vi.advanceTimersByTimeAsync(10_001);
      await started;
      expect(refreshes()).toBe(1);
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it("refreshes under the browser's Web Lock where storage is refused", async () => {
      vi.spyOn(TabsLock.prototype, "acquireLock").mockRejectedValue(new DOMException("denied", "SecurityError"));
      let held = false;
      let heldDuringRefresh = false;
      Object.defineProperty(navigator, "locks", {
        configurable: true,
        value: {
          request: async (_name: string, _options: unknown, callback: () => Promise<unknown>) => {
            held = true;
            try { return await callback(); } finally { held = false; }
          },
        },
      });
      try {
        serve(() => { heldDuringRefresh = held; return new Response("{}"); }, refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
        await startAppAccess(options);
        expect(heldDuringRefresh).toBe(true);
        expect(held).toBe(false);
        expect(reload).toHaveBeenCalledTimes(1);
      } finally {
        Reflect.deleteProperty(navigator, "locks");
      }
    });

    it("offers sign-in rather than refresh with no lock any tab could share", async () => {
      vi.spyOn(TabsLock.prototype, "acquireLock").mockRejectedValue(new DOMException("denied", "SecurityError"));
      serve(() => new Response("{}"), refused(401));
      await startAppAccess(options);
      expect(refreshes()).toBe(0);
      expect(titleText()).toBe("Sign in to open this app");
      expect(reload).not.toHaveBeenCalled();
    });
  });

  it("does not call a refused refresh a refusal to share the app", async () => {
    serve(() => refused(403), refused(401));
    await startAppAccess(options);
    expect(titleText()).toBe("We couldn’t check your access");
    expect(retry().hidden).toBe(false);
    expect(home().hidden).toBe(true);
  });

  it("clears an update marker a refresh left without a front token, so the app's SDK asks the server", async () => {
    document.cookie = "st-last-access-token-update=1700000000000; path=/";
    serve(() => new Response("{}"), refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
    await startAppAccess(options);
    expect(document.cookie).not.toContain("st-last-access-token-update");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("leaves a front token and its marker alone after a refresh", async () => {
    document.cookie = "st-last-access-token-update=1700000000000; path=/";
    document.cookie = "sFrontToken=e30=; path=/";
    serve(() => new Response("{}"), refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
    await startAppAccess(options);
    expect(document.cookie).toContain("st-last-access-token-update=1700000000000");
    document.cookie = "sFrontToken=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
    document.cookie = "st-last-access-token-update=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  });

  it("spends a second refresh on a browser clearing an older cookie domain, and no more", async () => {
    serve(() => new Response("{}"), refused(401), refused(401), refused(401));
    await startAppAccess(options);
    expect(refreshes()).toBe(2);
    expect(titleText()).toBe("Sign in to open this app");
    expect(reload).not.toHaveBeenCalled();
  });

  it("asks the server, not a stale marker, whether a lapsed session can be renewed", async () => {
    // A failed refresh left the update marker on this host and took the front
    // token; SuperTokens would answer "no session" from that without a request.
    document.cookie = "st-last-access-token-update=1700000000000; path=/";
    serve(() => new Response("{}"), refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
    await startAppAccess(options);
    expect(refreshes()).toBe(1);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("signs in at the top when shown in a workspace tab", async () => {
    vi.spyOn(window, "parent", "get").mockReturnValue({} as Window);
    serve(() => refused(401), refused(401));
    await startAppAccess(options);
    expect(signIn().target).toBe("_top");
  });

  it("says the app is not shared with this account, and offers the way home", async () => {
    serve(() => refused(401), refused(404));
    await startAppAccess({ ...options, homeUrl: "https://workspace.example.test/" });
    expect(titleText()).toBe("This app isn’t shared with you");
    expect(signIn().hidden).toBe(true);
    expect(home().hidden).toBe(false);
    expect(home().href).toBe("https://workspace.example.test/");
    expect(refreshes()).toBe(0);
    expect(reload).not.toHaveBeenCalled();
  });

  it("tells an agent the rule it hit, not that the app isn't shared", async () => {
    serve(() => refused(401), json({ message: "No", code: "APP_ACCESS_AGENT_REFUSED" }, 403));
    await startAppAccess({ ...options, homeUrl: "https://workspace.example.test/" });
    expect(titleText()).toBe("This agent can’t open this app");
    expect(statusText()).toContain("only apps in the pod it’s working in");
    expect(signIn().hidden).toBe(true);
    expect(retry().hidden).toBe(true);
    expect(reload).not.toHaveBeenCalled();
  });

  it("treats a refused redemption as something to retry, not a sign-out", async () => {
    serve(() => refused(401), issued(), refused(401));
    await startAppAccess(options);
    expect(titleText()).toBe("We couldn’t check your access");
    expect(retry().hidden).toBe(false);
    expect(signIn().hidden).toBe(true);
  });

  it("shows an actionable error when session refresh stops answering", async () => {
    vi.useFakeTimers();
    vi.mocked(fetch).mockImplementation((input, init) => {
      if (String(input) !== REFRESH_URL) return Promise.resolve(refused(401));
      return new Promise((_, reject) => init?.signal?.addEventListener("abort", () => reject(init.signal!.reason)));
    });
    const started = startAppAccess(options);
    await vi.advanceTimersByTimeAsync(10_001);
    await started;
    expect(titleText()).toBe("We couldn’t check your access");
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("says the browser blocked access, without reloading, when the cookie never arrives", async () => {
    serve(() => refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("", { status: 401 }));
    await startAppAccess(options);
    expect(titleText()).toBe("Your browser blocked app access");
    expect(statusText()).toBe("Allow cookies for this site, then try again.");
    expect(retry().hidden).toBe(false);
    expect(reload).not.toHaveBeenCalled();

    // Try again does the whole exchange once more.
    serve(() => refused(401), issued(), json({ expires_in_seconds: 43200 }), new Response("ok"));
    retry().click();
    await vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
  });

  it("forgets this host's session markers when the session service refuses the session", async () => {
    // A front token set for a parent domain, from an older login, survives a
    // host-only delete: an app's SDK would keep offering the dead session.
    serve(() => refused(401), refused(401));
    const written: string[] = [];
    const cookie = vi.spyOn(document, "cookie", "set").mockImplementation((value: string) => { written.push(value); });
    vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, hostname: "bite-club.apps.lemma.work", protocol: "https:", href: window.location.href, hash: "", reload } as Location);

    await startAppAccess(options);

    expect(titleText()).toBe("Sign in to open this app");
    expect(signIn().hidden).toBe(false);
    for (const domain of ["apps.lemma.work", "lemma.work"]) {
      expect(written.some((value) => value.startsWith("sFrontToken=; expires=") && value.endsWith(`; domain=${domain}`))).toBe(true);
    }
    expect(written).toContainEqual(expect.stringMatching(/^st-last-access-token-update=; expires=[^;]*; path=\/; secure$/));
    expect(written.some((value) => value.endsWith("domain=work"))).toBe(false);
    cookie.mockRestore();
  });

  it("still shows a refresh that failed for any other reason as something to retry", async () => {
    serve(() => refused(500), refused(401));
    await startAppAccess(options);
    expect(titleText()).toBe("We couldn’t check your access");
  });
});

describe("the sign-in page's own bundle", () => {
  it("carries the gate alone, not the SDK", () => {
    const bundle = readFileSync(path.join(process.cwd(), "public", "lemma-app-access.js"), "utf8");
    expect(bundle).toContain("startAppAccess");
    expect(bundle).not.toMatch(/supertokens/i);
    // The server inlines it into every sign-in page.
    expect(bundle.length).toBeLessThan(16 * 1024);
    expect(bundle).not.toMatch(/<\/script/i);
  });
});
