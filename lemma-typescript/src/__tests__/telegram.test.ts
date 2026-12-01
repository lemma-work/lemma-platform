// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Session from "supertokens-web-js/recipe/session/index.js";
import { AuthManager } from "../auth.js";
import {
  TelegramAccountNotLinkedError,
  TelegramCredentials,
  TelegramLaunchRefusedError,
  exchangeTelegramLaunch,
  rememberTelegramLaunch,
  telegramLaunch,
} from "../telegram.js";

vi.mock("../supertokens.js", () => ({ ensureCookieSessionSupport: vi.fn() }));
vi.mock("supertokens-web-js/recipe/session/index.js", () => ({
  default: {
    doesSessionExist: vi.fn().mockResolvedValue(false),
    attemptRefreshingSession: vi.fn().mockResolvedValue(false),
    getAccessToken: vi.fn().mockResolvedValue(undefined),
  },
}));

const API = "https://api.example.test";
const LAUNCH = "auth_date=1800000000&user=%7B%22id%22%3A424242%7D&signature=abc";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const granted = (token: string, inMs = 3_600_000) => json({ access_token: token, expires_at: new Date(Date.now() + inMs).toISOString() });

beforeEach(() => {
  window.sessionStorage.clear();
  vi.stubGlobal("fetch", vi.fn());
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  delete (window as unknown as { Telegram?: unknown }).Telegram;
});

describe("Telegram launch", () => {
  it("is read from Telegram's script when the page loaded it", () => {
    (window as unknown as { Telegram: unknown }).Telegram = { WebApp: { initData: LAUNCH } };
    expect(telegramLaunch()).toBe(LAUNCH);
  });

  it("is read from the address Telegram opened the page at", () => {
    vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, hash: `#tgWebAppData=${encodeURIComponent(LAUNCH)}&tgWebAppVersion=8.0` } as Location);
    expect(telegramLaunch()).toBe(LAUNCH);
  });

  it("is nothing on a page Telegram did not open", () => {
    vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, hash: "#/orders" } as Location);
    expect(telegramLaunch()).toBeNull();
  });
});

describe("exchanging a launch", () => {
  it("names an account nobody linked apart from any other refusal", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(json({ code: "TELEGRAM_ACCOUNT_NOT_LINKED" }, 403));
    await expect(exchangeTelegramLaunch(LAUNCH, false)).rejects.toBeInstanceOf(TelegramAccountNotLinkedError);

    vi.mocked(fetch).mockResolvedValueOnce(json({ code: "APP_ACCESS_INVALID" }, 401));
    await expect(exchangeTelegramLaunch(LAUNCH, false)).rejects.toBeInstanceOf(TelegramLaunchRefusedError);
  });
});

describe("Telegram credentials", () => {
  it("start with the token the access page was given, once", async () => {
    rememberTelegramLaunch(LAUNCH, { accessToken: "handed-over", expiresAt: Date.now() + 3_600_000 });

    const credentials = new TelegramCredentials(LAUNCH);
    expect(credentials.current()).toBe("handed-over");
    expect(await credentials.ready()).toBe("handed-over");
    expect(fetch).not.toHaveBeenCalled();
    // Taken, not shared: another client in the tab trades the launch itself.
    expect(new TelegramCredentials(LAUNCH).current()).toBeNull();
  });

  it("do not start a newer launch with the token traded for an older one", () => {
    rememberTelegramLaunch("older-launch", { accessToken: "older-token", expiresAt: Date.now() + 3_600_000 });

    expect(new TelegramCredentials(LAUNCH).current()).toBeNull();
  });

  it("trade the launch again for a token about to expire, before it does", async () => {
    vi.useFakeTimers();
    vi.mocked(fetch).mockResolvedValueOnce(granted("first", 120_000)).mockResolvedValueOnce(granted("second"));

    const credentials = new TelegramCredentials(LAUNCH);
    expect(await credentials.ready()).toBe("first");
    await vi.advanceTimersByTimeAsync(60_001);

    expect(credentials.current()).toBe("second");
    const [url, init] = vi.mocked(fetch).mock.calls[1];
    expect(url).toBe("/_lemma/app-access/telegram");
    expect(init).toMatchObject({ body: JSON.stringify({ init_data: LAUNCH }) });
  });

  it("ask again for a token that ran out after its renewal failed", async () => {
    vi.useFakeTimers();
    vi.mocked(fetch)
      .mockResolvedValueOnce(granted("first", 120_000))
      .mockResolvedValueOnce(json({}, 503))
      .mockResolvedValueOnce(granted("second"));

    const credentials = new TelegramCredentials(LAUNCH);
    expect(await credentials.ready()).toBe("first");
    // The renewal before expiry gets no answer; the token then runs out.
    await vi.advanceTimersByTimeAsync(120_001);

    expect(await credentials.ready()).toBe("second");
  });

  it("let a failure to answer reach the caller, not a token that ran out", async () => {
    vi.useFakeTimers();
    vi.mocked(fetch).mockResolvedValueOnce(granted("first", 120_000)).mockResolvedValue(json({}, 503));

    const credentials = new TelegramCredentials(LAUNCH);
    await credentials.ready();
    await vi.advanceTimersByTimeAsync(120_001);

    await expect(credentials.ready()).rejects.toBeInstanceOf(TelegramLaunchRefusedError);
  });

  it("share one question between callers asking at once", async () => {
    vi.mocked(fetch).mockResolvedValue(granted("only"));
    const credentials = new TelegramCredentials(LAUNCH);
    await Promise.all([credentials.renew(), credentials.renew(), credentials.ready()]);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("an app opened from a Telegram bot", () => {
  it("calls the API with Telegram's token, not a session cookie", async () => {
    rememberTelegramLaunch(LAUNCH, { accessToken: "pod-token", expiresAt: Date.now() + 3_600_000 });

    const auth = new AuthManager(API, "https://workspace.example.test/auth");

    expect(auth.isTokenMode).toBe(true);
    expect(auth.getBearerToken()).toBe("pod-token");
  });

  const openedFrom = (launch: string) => vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, hash: `#tgWebAppData=${encodeURIComponent(launch)}` } as Location);

  it("trades the launch it was opened with when its access cookie let it straight in", async () => {
    // The access page never ran, so nothing was kept for this tab.
    openedFrom(LAUNCH);
    vi.mocked(fetch).mockResolvedValueOnce(granted("pod-token"));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    await auth.ready();

    expect(auth.isTokenMode).toBe(true);
    expect(auth.getBearerToken()).toBe("pod-token");
    // Kept, for when the app routes away from that address.
    expect(window.sessionStorage.getItem("lemma:telegram-launch")).toBe(LAUNCH);
  });

  it("falls back to its Lemma session when the launch is for an account nobody linked", async () => {
    openedFrom(LAUNCH);
    vi.mocked(fetch).mockResolvedValueOnce(json({ code: "TELEGRAM_ACCOUNT_NOT_LINKED" }, 403));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    const state = await auth.checkAuth();

    expect(auth.isTokenMode).toBe(false);
    expect(state.status).toBe("unauthenticated");
    expect(window.sessionStorage.getItem("lemma:telegram-launch")).toBeNull();
  });

  it.each([429, 503])("reads an app host that answered %i as unreachable, not signed out", async (status) => {
    window.sessionStorage.setItem("lemma:telegram-launch", LAUNCH);
    vi.mocked(fetch).mockResolvedValueOnce(json({}, status));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    const state = await auth.checkAuth();

    expect(state.status).toBe("unreachable");
    expect(auth.isTokenMode).toBe(true);
    expect(window.sessionStorage.getItem("lemma:telegram-launch")).toBe(LAUNCH);
  });

  it("prefers the launch Telegram opened it with to one kept from earlier", async () => {
    window.sessionStorage.setItem("lemma:telegram-launch", "older-launch");
    openedFrom(LAUNCH);
    vi.mocked(fetch).mockResolvedValueOnce(granted("pod-token"));

    await new AuthManager(API, "https://workspace.example.test/auth").ready();

    expect(vi.mocked(fetch).mock.calls[0][1]).toMatchObject({ body: JSON.stringify({ init_data: LAUNCH }) });
  });

  it("lets a request made before checkAuth fall back to the Lemma session too", async () => {
    openedFrom(LAUNCH);
    vi.mocked(fetch).mockResolvedValueOnce(json({ code: "TELEGRAM_ACCOUNT_NOT_LINKED" }, 403));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    await expect(auth.ready()).resolves.toBeUndefined();

    expect(auth.isTokenMode).toBe(false);
    expect(auth.getRequestInit().credentials).toBe("include");
  });

  it("retries a refused request on the Lemma session when the launch is refused", async () => {
    rememberTelegramLaunch(LAUNCH, { accessToken: "expired", expiresAt: Date.now() + 3_600_000 });
    vi.mocked(fetch).mockResolvedValueOnce(json({ code: "APP_ACCESS_INVALID" }, 401));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");

    await expect(auth.renewEmbeddedToken()).resolves.toBe(true);
    expect(auth.isTokenMode).toBe(false);
  });

  it("fails a request, without signing out, when the app host does not answer a renewal", async () => {
    rememberTelegramLaunch(LAUNCH, { accessToken: "expired", expiresAt: Date.now() + 3_600_000 });
    vi.mocked(fetch).mockResolvedValueOnce(json({}, 503));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");

    await expect(auth.renewEmbeddedToken()).rejects.toBeInstanceOf(TelegramLaunchRefusedError);
    expect(auth.isTokenMode).toBe(true);
    expect(window.sessionStorage.getItem("lemma:telegram-launch")).toBe(LAUNCH);
  });

  it("uses the session, not the launch in its address, when asked for the session only", () => {
    openedFrom(LAUNCH);

    const auth = new AuthManager(API, "https://workspace.example.test/auth", null, null, { sessionOnly: true });

    expect(auth.isTokenMode).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("lets every request waiting on one refused launch fall back to the session", async () => {
    openedFrom(LAUNCH);
    vi.mocked(fetch).mockResolvedValueOnce(json({ code: "TELEGRAM_ACCOUNT_NOT_LINKED" }, 403));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    await expect(Promise.all([auth.ready(), auth.ready(), auth.checkAuth()])).resolves.toBeDefined();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(auth.isTokenMode).toBe(false);
  });

  it("does not sign in a user answered on a launch refused while the check was out", async () => {
    rememberTelegramLaunch(LAUNCH, { accessToken: "pod-token", expiresAt: Date.now() + 3_600_000 });
    let answerMe: (response: Response) => void = () => undefined;
    vi.mocked(fetch).mockImplementation((url) => String(url).endsWith("/users/me")
      ? new Promise<Response>((resolve) => { answerMe = resolve; })
      : Promise.resolve(json({ code: "APP_ACCESS_INVALID" }, 401)));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    const first = auth.checkAuth();
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    await auth.renewEmbeddedToken();
    answerMe(json({ id: "someone", email: "someone@example.test" }));
    await first;

    // Asked again on the session, which this page does not have.
    await vi.waitFor(() => expect(auth.getState().status).toBe("unauthenticated"));
  });

  it("asks the session who this is once a launch it already showed a user for is refused", async () => {
    rememberTelegramLaunch(LAUNCH, { accessToken: "pod-token", expiresAt: Date.now() + 3_600_000 });
    vi.mocked(Session.doesSessionExist).mockResolvedValueOnce(true);
    vi.mocked(fetch).mockImplementation((url, init) => {
      if (!String(url).endsWith("/users/me")) return Promise.resolve(json({ code: "APP_ACCESS_INVALID" }, 401));
      const bearer = new Headers(init?.headers).has("Authorization");
      return Promise.resolve(json({ id: bearer ? "telegram-user" : "session-user", email: "x@example.test" }));
    });

    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    expect((await auth.checkAuth()).user?.id).toBe("telegram-user");
    await auth.renewEmbeddedToken();

    await vi.waitFor(() => expect(auth.getState().user?.id).toBe("session-user"));
  });

  it("ignores a token kept for testing when asked for the session only", () => {
    window.localStorage.setItem("lemma_token", "kept-test-token");
    try {
      const auth = new AuthManager(API, "https://workspace.example.test/auth", null, null, { sessionOnly: true });

      expect(auth.isTokenMode).toBe(false);
      expect(auth.getBearerToken()).toBeNull();
      expect(auth.getRequestInit().credentials).toBe("include");
      // Anywhere else the kept token still wins.
      expect(new AuthManager(API, "https://workspace.example.test/auth").getBearerToken()).toBe("kept-test-token");
    } finally {
      window.localStorage.removeItem("lemma_token");
    }
  });

  it("does not sign back in a check that a sign-out outdated while the launch was refused", async () => {
    openedFrom(LAUNCH);
    vi.mocked(Session.doesSessionExist).mockResolvedValue(true);
    let refuse: (response: Response) => void = () => undefined;
    vi.mocked(fetch).mockImplementation((url) => String(url).endsWith("/users/me")
      ? Promise.resolve(json({ id: "session-user", email: "x@example.test" }))
      : new Promise<Response>((resolve) => { refuse = resolve; }));

    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    const checking = auth.checkAuth();
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    await auth.signOut();
    refuse(json({ code: "TELEGRAM_ACCOUNT_NOT_LINKED" }, 403));
    await checking;

    expect(auth.getState().status).toBe("unauthenticated");
    vi.mocked(Session.doesSessionExist).mockResolvedValue(false);
  });

  it("keeps a live stream going on the session when its launch is refused", async () => {
    rememberTelegramLaunch(LAUNCH, { accessToken: "pod-token", expiresAt: Date.now() + 3_600_000 });
    vi.mocked(fetch).mockResolvedValueOnce(json({ code: "APP_ACCESS_INVALID" }, 401));
    vi.mocked(Session.attemptRefreshingSession).mockResolvedValueOnce(true);
    vi.mocked(Session.getAccessToken).mockResolvedValueOnce("session-token");

    const auth = new AuthManager(API, "https://workspace.example.test/auth");

    await expect(auth.refreshAccessToken()).resolves.toBe("session-token");
    expect(auth.isTokenMode).toBe(false);
  });

  it("keeps its session cookie when the access page did not use a launch", () => {
    const auth = new AuthManager(API, "https://workspace.example.test/auth");
    expect(auth.isTokenMode).toBe(false);
  });
});
