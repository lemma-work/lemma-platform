import Session from "supertokens-web-js/recipe/session/index.js";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ensureCookieSessionSupport } from "../supertokens.js";
import {
  AuthManager,
  clearTestingToken,
  resetMarkerRecoveryForTests,
  resolveSafeRedirectUri,
  setTestingToken,
} from "../auth.js";

const siteOrigin = "https://app.lemma.work";

// Keep SuperTokens init a no-op; we only care about the session gate.
vi.mock("../supertokens.js", () => ({
  ensureCookieSessionSupport: vi.fn(),
}));

const doesSessionExist = vi.fn<() => Promise<boolean>>();
vi.mock("supertokens-web-js/recipe/session/index.js", () => ({
  default: {
    doesSessionExist: () => doesSessionExist(),
    getAccessToken: vi.fn(),
    attemptRefreshingSession: vi.fn(),
    signOut: vi.fn(),
  },
}));

describe("AuthManager.checkAuth cookie-mode session gate", () => {
  afterEach(() => {
    clearTestingToken();
    vi.restoreAllMocks();
    doesSessionExist.mockReset();
    vi.mocked(Session.attemptRefreshingSession).mockReset();
    resetMarkerRecoveryForTests();
    document.cookie = "st-last-access-token-update=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  });

  // Back from the sign-in portal: where a half-cleared host is asked about.
  const fromPortal = () => vi.spyOn(document, "referrer", "get").mockReturnValue("https://auth.x.test/");

  it("short-circuits to unauthenticated without hitting the network when no local session exists", async () => {
    doesSessionExist.mockResolvedValue(false);
    const fetchSpy = vi.spyOn(globalThis, "fetch");

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const state = await auth.checkAuth();

    expect(state.status).toBe("unauthenticated");
    expect(doesSessionExist).toHaveBeenCalledTimes(1);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it.each([
    ["through its own origin", "/_lemma"],
    ["on a separate API host", "https://api.x.test"],
  ])("an app calling the API %s drops a stale update marker and asks once before giving up", async (_label, apiUrl) => {
    // A failed refresh leaves `st-last-access-token-update` behind with no
    // front token, and the SDK then answers "no session" without asking --
    // even after the person signs in again, because that renews the shared
    // cookies and never reaches this host's marker.
    document.cookie = "st-last-access-token-update=1700000000000; path=/";
    const seen: string[] = [];
    fromPortal();
    doesSessionExist.mockResolvedValueOnce(false);
    vi.mocked(Session.attemptRefreshingSession).mockImplementationOnce(async () => {
      seen.push(document.cookie);
      return true;
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ id: "u1", email: "a@x.test" }), { status: 200 }),
    );

    const auth = new AuthManager(apiUrl, "https://auth.x.test");
    const state = await auth.checkAuth();

    expect(state.status).toBe("authenticated");
    expect(doesSessionExist).toHaveBeenCalledTimes(1);
    expect(Session.attemptRefreshingSession).toHaveBeenCalledTimes(1);
    expect(seen[0]).not.toContain("st-last-access-token-update");
  });

  it.each([
    ["a gateway error", new Response(null, { status: 502 })],
    ["a transport failure", new TypeError("Failed to fetch")],
  ])("a recovery that meets %s is unreachable, not signed out", async (_label, failure) => {
    document.cookie = "st-last-access-token-update=1700000000000; path=/";
    fromPortal();
    doesSessionExist.mockResolvedValueOnce(false);
    vi.mocked(Session.attemptRefreshingSession).mockRejectedValueOnce(failure);

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    expect((await auth.checkAuth()).status).toBe("unreachable");
  });

  it("settles signed out in a frame that may not read cookies at all", async () => {
    // A sandbox without allow-same-origin throws SecurityError on any cookie
    // read; the check has to end, not reject and leave the frame loading.
    vi.spyOn(document, "cookie", "get").mockImplementation(() => {
      throw new DOMException("The document is sandboxed", "SecurityError");
    });
    doesSessionExist.mockResolvedValue(false);
    vi.mocked(Session.attemptRefreshingSession).mockResolvedValue(false);

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    expect((await auth.checkAuth()).status).toBe("unauthenticated");
  });

  it("the recovery is tried once per page, so a signed-out app cannot storm refresh", async () => {
    doesSessionExist.mockResolvedValue(false);
    vi.mocked(Session.attemptRefreshingSession).mockResolvedValue(false);
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");

    fromPortal();
    document.cookie = "st-last-access-token-update=1700000000000; path=/";
    expect((await auth.checkAuth()).status).toBe("unauthenticated");
    // The refused refresh writes the marker back, as SuperTokens does.
    document.cookie = "st-last-access-token-update=1700000000001; path=/";
    auth.markUnauthenticated();
    expect((await auth.checkAuth()).status).toBe("unauthenticated");
    expect(doesSessionExist).toHaveBeenCalledTimes(2);
    expect(Session.attemptRefreshingSession).toHaveBeenCalledTimes(1);
  });

  it("retries the refresh once after the duplicate-cookie answer, and is signed in", async () => {
    // SuperTokens answers a request carrying two copies of a session cookie
    // with a 200 and no front-token; the SDK throws on that and
    // `doesSessionExist()` says "no". The server cleared the stray on that
    // response, so the one direct refresh that follows succeeds.
    doesSessionExist.mockResolvedValue(false);
    vi.mocked(Session.attemptRefreshingSession).mockResolvedValueOnce(true);
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ id: "u1", email: "a@b.c" }), { status: 200 }),
    );

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const state = await auth.checkAuth();

    expect(state.status).toBe("authenticated");
    expect(Session.attemptRefreshingSession).toHaveBeenCalledTimes(1);
    expect(fetchSpy.mock.calls[0][0]).toBe("https://api.x.test/users/me");
  });

  it("a refresh the server could not answer is unreachable, not signed out", async () => {
    doesSessionExist.mockResolvedValue(false);
    vi.mocked(Session.attemptRefreshingSession).mockRejectedValueOnce(new Response(null, { status: 502 }));
    const fetchSpy = vi.spyOn(globalThis, "fetch");

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    expect((await auth.checkAuth()).status).toBe("unreachable");
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("a refresh that failed in transport is unreachable", async () => {
    doesSessionExist.mockResolvedValue(false);
    vi.mocked(Session.attemptRefreshingSession).mockRejectedValueOnce(new TypeError("Failed to fetch"));

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    expect((await auth.checkAuth()).status).toBe("unreachable");
  });

  it("a refresh the server refused is still signed out", async () => {
    doesSessionExist.mockResolvedValue(false);
    vi.mocked(Session.attemptRefreshingSession).mockRejectedValueOnce(new Response(null, { status: 401 }));

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    expect((await auth.checkAuth()).status).toBe("unauthenticated");
  });

  it.each([
    ["a 503 from /users/me", () => Promise.resolve(new Response(null, { status: 503 })), "unreachable"],
    ["/users/me failing in transport", () => Promise.reject(new TypeError("Failed to fetch")), "unreachable"],
    ["a 401 from /users/me", () => Promise.resolve(new Response(null, { status: 401 })), "unauthenticated"],
  ] as const)("%s is %s", async (_label, answer, expected) => {
    doesSessionExist.mockResolvedValue(true);
    vi.spyOn(globalThis, "fetch").mockImplementation(answer);

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    expect((await auth.checkAuth()).status).toBe(expected);
  });

  it("calls /users/me when a local session exists", async () => {
    doesSessionExist.mockResolvedValue(true);
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ id: "u1", email: "a@b.c" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const state = await auth.checkAuth();

    expect(state.status).toBe("authenticated");
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(fetchSpy.mock.calls[0][0]).toBe("https://api.x.test/users/me");
    const headers = new Headers(fetchSpy.mock.calls[0][1]?.headers);
    expect(headers.get("accept")).toBe("application/json");
    expect(headers.has("content-type")).toBe(false);
  });

  it("coalesces concurrent auth checks into one session check and one request", async () => {
    let resolveSessionCheck: ((exists: boolean) => void) | undefined;
    doesSessionExist.mockReturnValue(
      new Promise<boolean>((resolve) => {
        resolveSessionCheck = resolve;
      }),
    );
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ id: "u1", email: "a@b.c" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const first = auth.checkAuth();
    const second = auth.checkAuth();

    expect(first).toBe(second);
    expect(doesSessionExist).toHaveBeenCalledTimes(1);
    resolveSessionCheck?.(true);
    await expect(Promise.all([first, second])).resolves.toHaveLength(2);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });

  it("does not restore a session when an older check finishes after invalidation", async () => {
    setTestingToken("TESTTOKEN");
    let resolveResponse!: (response: Response) => void;
    vi.spyOn(globalThis, "fetch").mockReturnValue(new Promise<Response>(resolve => { resolveResponse = resolve; }));
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const checking = auth.checkAuth();
    auth.markUnauthenticated();
    resolveResponse(new Response(JSON.stringify({ id: "old-user", email: "old@example.test" })));
    await checking;
    expect(auth.getState()).toEqual({ status: "unauthenticated", user: null });
  });

  it("does not restore a token session when a pending check finishes after sign-out", async () => {
    setTestingToken("TESTTOKEN");
    let resolveResponse!: (response: Response) => void;
    vi.spyOn(globalThis, "fetch").mockReturnValue(new Promise<Response>(resolve => { resolveResponse = resolve; }));
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const checking = auth.checkAuth();
    await auth.signOut();
    resolveResponse(new Response(JSON.stringify({ id: "old-user", email: "old@example.test" })));
    await checking;
    expect(auth.getState()).toEqual({ status: "unauthenticated", user: null });
  });

  it("reuses one invalidation listener across repeated session checks", async () => {
    vi.mocked(ensureCookieSessionSupport).mockClear();
    doesSessionExist.mockResolvedValue(false);
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    await auth.checkAuth();
    await auth.checkAuth();
    const listeners = vi.mocked(ensureCookieSessionSupport).mock.calls.map(call => call[1]);
    expect(new Set(listeners).size).toBe(1);
  });

  it("does not report a successful sign-out when session verification is offline", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Offline"));
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    expect(await auth.signOut()).toBe(false);
  });

  it("a new check can succeed without an older rejection erasing its identity", async () => {
    setTestingToken("TESTTOKEN");
    let resolveOld!: (response: Response) => void;
    vi.spyOn(globalThis, "fetch")
      .mockReturnValueOnce(new Promise<Response>(resolve => { resolveOld = resolve; }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: "new-user", email: "new@example.test" })));
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const old = auth.checkAuth();
    auth.markUnauthenticated();
    await auth.checkAuth();
    resolveOld(new Response(null, { status: 401 }));
    await old;
    expect(auth.getState().user?.id).toBe("new-user");
  });

  it("successful access-token refresh preserves the current user", async () => {
    doesSessionExist.mockResolvedValue(true);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "person", email: "person@example.test" })));
    vi.mocked(Session.attemptRefreshingSession).mockResolvedValueOnce(true);
    vi.mocked(Session.getAccessToken).mockResolvedValueOnce("refreshed-test-token");
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    await auth.checkAuth();
    const before = auth.getState();
    expect(await auth.refreshAccessToken()).toBe("refreshed-test-token");
    expect(auth.getState()).toEqual(before);
  });

  it("an unsuccessful refresh does not return an old access token", async () => {
    vi.mocked(Session.attemptRefreshingSession).mockResolvedValueOnce(false);
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    await expect(auth.refreshAccessToken()).rejects.toThrow("Session refresh failed");
  });

  it("bypasses the session gate in injected-token mode", async () => {
    setTestingToken("TESTTOKEN");
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ id: "u1", email: "a@b.c" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const state = await auth.checkAuth();

    expect(state.status).toBe("authenticated");
    expect(doesSessionExist).not.toHaveBeenCalled();
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });
});

describe("AuthManager request headers", () => {
  afterEach(() => {
    clearTestingToken();
  });

  it("keeps the public headers value plain while normalizing supported HeadersInit inputs", () => {
    setTestingToken("TESTTOKEN");
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const init = auth.getRequestInit({
      method: "POST",
      body: JSON.stringify({ ok: true }),
      headers: new Headers({ "X-Custom": "present" }),
    });

    expect(init.headers).not.toBeInstanceOf(Headers);
    expect(Object.getPrototypeOf(init.headers as object)).toBe(Object.prototype);
    expect(init.headers).toMatchObject({
      Accept: "application/json",
      Authorization: "Bearer TESTTOKEN",
      "Content-Type": "application/json",
    });
    const headers = new Headers(init.headers);
    expect(headers.get("accept")).toBe("application/json");
    expect(headers.get("authorization")).toBe("Bearer TESTTOKEN");
    expect(headers.get("content-type")).toBe("application/json");
    expect(headers.get("x-custom")).toBe("present");
    expect(init.credentials).toBe("omit");
  });
});

describe("AuthManager.redirectToAuth", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function locations() {
    const own = { href: "https://crm.apps.x.test/inbox" } as Location;
    const top = { location: { href: "https://x.test/pod/p1" } } as Window;
    vi.spyOn(window, "location", "get").mockReturnValue(own);
    return { own, top };
  }

  it("signs in at the top from a workspace pane, which the sign-in page refuses to be framed in", () => {
    const { own, top } = locations();
    vi.spyOn(window, "top", "get").mockReturnValue(top);

    new AuthManager("https://api.x.test", "https://x.test/auth").redirectToAuth();

    const destination = new URL(top.location.href);
    expect(destination.origin + destination.pathname).toBe("https://x.test/auth");
    expect(destination.searchParams.get("redirect_uri")).toBe("https://crm.apps.x.test/inbox");
    expect(own.href).toBe("https://crm.apps.x.test/inbox");
  });

  it("signs in in place when it is the top window", () => {
    const { own } = locations();

    new AuthManager("https://api.x.test", "https://x.test/auth").redirectToAuth();

    expect(new URL(own.href).pathname).toBe("/auth");
  });
});

describe("resolveSafeRedirectUri", () => {
  it("resolves relative redirects against the site origin", () => {
    expect(resolveSafeRedirectUri("/pod/p1", { siteOrigin })).toBe("https://app.lemma.work/pod/p1");
  });

  it("allows same-origin absolute redirects", () => {
    expect(resolveSafeRedirectUri("https://app.lemma.work/pods", { siteOrigin })).toBe(
      "https://app.lemma.work/pods",
    );
  });

  it("blocks cross-origin redirects by default", () => {
    expect(resolveSafeRedirectUri("https://evil.example/steal", { siteOrigin })).toBe(
      "https://app.lemma.work/",
    );
  });

  it("blocks local auth paths to avoid redirect loops", () => {
    expect(resolveSafeRedirectUri("/auth/callback", { siteOrigin, fallback: "/home" })).toBe(
      "https://app.lemma.work/home",
    );
  });

  it("allows configured exact origins and hostname suffixes", () => {
    expect(
      resolveSafeRedirectUri("https://trusted.example/continue", {
        siteOrigin,
        allowedOrigins: ["https://trusted.example"],
      }),
    ).toBe("https://trusted.example/continue");

    expect(
      resolveSafeRedirectUri("https://sales.apps.lemma.work/app", {
        siteOrigin,
        allowedOriginSuffixes: ["apps.lemma.work"],
      }),
    ).toBe("https://sales.apps.lemma.work/app");
  });

  it("does not confuse hostname suffixes with lookalike hosts", () => {
    expect(
      resolveSafeRedirectUri("https://evilapps.lemma.work/app", {
        siteOrigin,
        allowedOriginSuffixes: ["apps.lemma.work"],
      }),
    ).toBe("https://app.lemma.work/");
  });

  it("requires https for allowed suffix redirects when the site is https", () => {
    expect(
      resolveSafeRedirectUri("http://sales.apps.lemma.work/app", {
        siteOrigin,
        allowedOriginSuffixes: ["apps.lemma.work"],
      }),
    ).toBe("https://app.lemma.work/");
  });

  it("allows loopback only when explicitly requested", () => {
    expect(resolveSafeRedirectUri("http://127.0.0.1:49152/callback", { siteOrigin })).toBe(
      "https://app.lemma.work/",
    );
    expect(
      resolveSafeRedirectUri("http://127.0.0.1:49152/callback", {
        siteOrigin,
        allowLoopback: true,
      }),
    ).toBe("http://127.0.0.1:49152/callback");
  });
});

describe("AuthManager token source", () => {
  it("asks the token source for the current and a renewed token in token mode", async () => {
    const source = { current: vi.fn(async () => "now"), renew: vi.fn(async () => "renewed") };
    const auth = new AuthManager("https://api.lemma.work", "https://lemma.work/auth", "built-with", source);
    expect(await auth.getAccessToken()).toBe("now");
    expect(auth.getBearerToken()).toBe("built-with");
    expect(await auth.refreshAccessToken()).toBe("renewed");
    // Requests carry the renewed token too, not the one it was built with.
    expect(auth.getBearerToken()).toBe("renewed");
  });

  it("renews through the token source after a request's 401", async () => {
    const source = { current: vi.fn(async () => "now"), renew: vi.fn(async () => "renewed") };
    const auth = new AuthManager("https://api.lemma.work", "https://lemma.work/auth", "built-with", source);
    expect(await auth.renewEmbeddedToken()).toBe(true);
    expect(source.renew).toHaveBeenCalledTimes(1);
    expect(auth.getBearerToken()).toBe("renewed");
  });

  it("reports a token source that cannot renew as no renewal", async () => {
    const source = {
      current: vi.fn(async () => "now"),
      renew: vi.fn(async () => {
        throw new Error("dev server said 503");
      }),
    };
    const auth = new AuthManager("https://api.lemma.work", "https://lemma.work/auth", "built-with", source);
    expect(await auth.renewEmbeddedToken()).toBe(false);
    expect(auth.getBearerToken()).toBe("built-with");
  });

  it("ignores a token source without a token, where the cookie session decides", async () => {
    const source = { current: vi.fn(async () => "now"), renew: vi.fn(async () => "renewed") };
    const auth = new AuthManager("https://api.lemma.work", "https://lemma.work/auth", null, source);
    expect(auth.isTokenMode).toBe(false);
    expect(source.current).not.toHaveBeenCalled();
  });
});
