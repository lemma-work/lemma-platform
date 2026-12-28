import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthManager } from "../auth.js";
import { LemmaClient } from "../client.js";
import { watchDatastoreChanges } from "../datastore-changes.js";
import { GeneratedClientAdapter } from "../generated.js";
import { HttpClient, RateLimitError, ServerError } from "../http.js";
import { OpenAPI } from "../openapi_client/core/OpenAPI.js";
import { request as generatedRequest } from "../openapi_client/core/request.js";
import { useAuth } from "../react/index.js";

/**
 * What a client asks of a server that is failing.
 *
 * Every one of these is work added exactly when the server has least to spare,
 * by every page open at the time, so each is held to a number.
 */

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const API = "https://api.example.test";
const MINUTE = 60_000;
const roots: Root[] = [];

async function render(component: () => null): Promise<Root> {
  const root = createRoot(document.createElement("div"));
  roots.push(root);
  await act(async () => { root.render(createElement(component)); });
  return root;
}

/** Time passing with the page drawn as it goes: state set inside one `act`
 *  is only applied at its end. */
async function pass(ms: number): Promise<void> {
  for (let gone = 0; gone < ms; gone += 100) {
    await act(async () => { await vi.advanceTimersByTimeAsync(100); });
  }
}

const reply = (status: number, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify({ message: "x" }), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });

beforeEach(() => { vi.useFakeTimers(); });

afterEach(async () => {
  await act(async () => { for (const root of roots.splice(0)) root.unmount(); });
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("looking for a server that is up but cannot say who is signed in", () => {
  /** `takesMs` is how long the server takes to answer anything. */
  function outage(takesMs = 150) {
    const asked = { live: 0, me: 0 };
    const server = { failing: true };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (takesMs) await new Promise((resolve) => { setTimeout(resolve, takesMs); });
      if (String(url).endsWith("/health/live")) { asked.live += 1; return reply(200); }
      asked.me += 1;
      return server.failing ? reply(503) : new Response(JSON.stringify({ id: "u1", email: "a@example.test" }), { status: 200 });
    }));
    const auth = new AuthManager(API, "https://auth.example.test", "token");
    return { asked, server, auth, client: { auth } as unknown as LemmaClient };
  }

  it("asks less and less often, however long it lasts", async () => {
    const { asked, client } = outage();
    await render(() => { useAuth(client); return null; });
    await pass(5 * MINUTE);
    const before = asked.live + asked.me;
    await pass(MINUTE);
    // A look is a probe and a session check; at the longest wait that is a
    // look every fifteen to thirty seconds.
    expect(asked.live + asked.me - before).toBeLessThanOrEqual(8);
    expect(asked.live + asked.me - before).toBeGreaterThanOrEqual(2);
  });

  it("finds a server that comes back after a long time, with nobody doing anything", async () => {
    const { server, auth, client } = outage();
    await render(() => { useAuth(client); return null; });
    await pass(10 * MINUTE);
    server.failing = false;
    await pass(35_000);
    expect(auth.getState().status).toBe("authenticated");
  });

  it("is not held up by a look that is never answered", async () => {
    const { auth, client } = outage();
    const answering = globalThis.fetch;
    let hanging = false;
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      if (!hanging || !String(url).endsWith("/health/live")) return answering(url, init);
      return new Promise((_, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
      });
    }));
    const root = await render(() => { useAuth(client); return null; });
    await pass(1_000);
    hanging = true;
    await pass(10_000);
    await act(async () => { root.unmount(); });
    // The connection that hung is left behind, and the server is well again.
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (String(url).endsWith("/health/live")
      ? reply(200)
      : new Response(JSON.stringify({ id: "u1", email: "a@example.test" }), { status: 200 }))));
    await render(() => { useAuth(client); return null; });
    await pass(45_000);
    expect(auth.getState().status).toBe("authenticated");
  });

  /** A server that never answers who is signed in while `hanging`. */
  function silent() {
    const server = { hanging: false, me: 200 };
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      if (String(url).endsWith("/health/live")) return Promise.resolve(reply(200));
      if (server.hanging) {
        return new Promise((_, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
        });
      }
      return Promise.resolve(new Response(JSON.stringify({ id: "u1", email: "a@example.test" }), { status: server.me }));
    }));
    const auth = new AuthManager(API, "https://auth.example.test", "token");
    return { server, auth, client: { auth } as unknown as LemmaClient };
  }

  it("is not held up by a check of the session that is never answered", async () => {
    const { server, auth, client } = silent();
    server.hanging = true;
    await render(() => { useAuth(client); return null; });
    await pass(30_300);
    expect(auth.getState().status).toBe("unreachable");
    server.hanging = false;
    await pass(5_000);
    expect(auth.getState().status).toBe("authenticated");
  });

  it("goes on looking when the check it waited for no longer matters", async () => {
    const { server, auth, client } = silent();
    server.me = 503;
    await render(() => { useAuth(client); return null; });
    server.hanging = true;
    await pass(3_000);
    expect(auth.getState().status).toBe("loading");
    // Another request is refused, and the page asks once more.
    server.hanging = false;
    await act(async () => { auth.markUnauthenticated(); });
    await act(async () => { await auth.checkAuth(); });
    expect(auth.getState().status).toBe("unreachable");
    server.me = 200;
    await pass(5_000);
    expect(auth.getState().status).toBe("authenticated");
  });

  it("asks once however many components want to know", async () => {
    const { asked, client } = outage();
    for (let mounted = 0; mounted < 10; mounted += 1) {
      await render(() => { useAuth(client); return null; });
    }
    asked.live = 0;
    await pass(4 * MINUTE);
    const early = asked.live;
    await pass(MINUTE);
    expect(asked.live).toBeLessThanOrEqual(20);
    expect(asked.live).toBeGreaterThan(early);
  });

  it("does not start again for a component mounted anew by each look", async () => {
    const { asked, auth, client } = outage();
    let root = await render(() => { useAuth(client); return null; });
    // What a guard does that draws a loading screen while the session is asked about.
    const stop = auth.subscribe((state) => {
      if (state.status !== "unreachable") return;
      queueMicrotask(() => {
        root.unmount();
        root = createRoot(document.createElement("div"));
        roots.push(root);
        root.render(createElement(() => { useAuth(client); return null; }));
      });
    });
    await pass(5 * MINUTE);
    const before = asked.live + asked.me;
    await pass(MINUTE);
    stop();
    expect(asked.live + asked.me - before).toBeLessThanOrEqual(8);
    expect(asked.live + asked.me - before).toBeGreaterThanOrEqual(2);
  });

  it.each([0, 150])("finds a server that was only restarting within a few seconds, answers taking %i ms", async (takesMs) => {
    const { server, auth, client } = outage(takesMs);
    await render(() => { useAuth(client); return null; });
    await pass(2_000);
    server.failing = false;
    await pass(5_000);
    expect(auth.getState().status).toBe("authenticated");
  });
});

describe("retrying a request the server could not answer", () => {
  function auth(): AuthManager {
    return new AuthManager(API, "https://auth.example.test", "token");
  }

  it("still gets one request past a blip", async () => {
    const fetched = vi.fn().mockResolvedValueOnce(reply(503)).mockResolvedValue(reply(200));
    vi.stubGlobal("fetch", fetched);
    const answered = new HttpClient(API, auth()).request("GET", "/x");
    await vi.advanceTimersByTimeAsync(2_000);
    await expect(answered).resolves.toBeDefined();
    expect(fetched).toHaveBeenCalledTimes(2);
  });

  it("does not multiply a page of requests while everything fails", async () => {
    const fetched = vi.fn(async () => reply(503));
    vi.stubGlobal("fetch", fetched);
    const session = auth();
    const http = new HttpClient(API, session);
    // A client scoped to a pod is a client of its own on the same session.
    const scoped = new HttpClient(API, session);
    const page = async () => {
      fetched.mockClear();
      const all = Array.from({ length: 40 }, (_, at) => (at % 2 ? http : scoped).request("GET", `/x/${at}`).catch(() => undefined));
      await vi.advanceTimersByTimeAsync(MINUTE);
      await Promise.all(all);
      return fetched.mock.calls.length;
    };
    // The first finds out, at the price of half of it again.
    expect(await page()).toBeLessThanOrEqual(60);
    expect(await page()).toBe(40);
    expect(await page()).toBe(40);
  });

  it("gets a whole page of requests past the same blip", async () => {
    const seen = new Set<string>();
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const first = !seen.has(String(url));
      seen.add(String(url));
      return reply(first ? 503 : 200);
    }));
    const http = new HttpClient(API, auth());
    // More than once: a retry that worked is not held against the next.
    for (let blip = 0; blip < 3; blip += 1) {
      const all = Promise.allSettled(Array.from({ length: 20 }, (_, at) => http.request("GET", `/${blip}/${at}`)));
      await vi.advanceTimersByTimeAsync(5_000);
      expect((await all).filter((one) => one.status === "rejected")).toEqual([]);
    }
  });

  it("keeps getting requests past blips that take more than one try", async () => {
    const tries = new Map<string, number>();
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const tried = (tries.get(String(url)) ?? 0) + 1;
      tries.set(String(url), tried);
      return reply(tried <= 2 ? 503 : 200);
    }));
    const http = new HttpClient(API, auth());
    const adapter = new GeneratedClientAdapter(API, auth());
    for (let at = 0; at < 60; at += 1) {
      const both = Promise.allSettled([
        http.request("GET", `/x/${at}`),
        adapter.request(() => generatedRequest(OpenAPI, { method: "GET", url: `/y/${at}` })),
      ]);
      await vi.advanceTimersByTimeAsync(10_000);
      expect((await both).map((one) => one.status), `request ${at}`).toEqual(["fulfilled", "fulfilled"]);
    }
  });

  it("retries again once the server has been answering", async () => {
    let status = 503;
    const fetched = vi.fn(async () => reply(status));
    vi.stubGlobal("fetch", fetched);
    const http = new HttpClient(API, auth());
    for (let at = 0; at < 20; at += 1) {
      const lost = http.request("GET", "/x").catch(() => undefined);
      await vi.advanceTimersByTimeAsync(5_000);
      await lost;
    }
    status = 200;
    for (let at = 0; at < 20; at += 1) await http.request("GET", "/x");
    fetched.mockClear();
    fetched.mockResolvedValueOnce(reply(503));
    const answered = http.request("GET", "/x");
    await vi.advanceTimersByTimeAsync(2_000);
    await expect(answered).resolves.toBeDefined();
    expect(fetched).toHaveBeenCalledTimes(2);
  });

  it("waits as long as a rate limit says, on the generated client too", async () => {
    const fetched = vi.fn().mockResolvedValueOnce(reply(429, { "Retry-After": "7" })).mockResolvedValue(reply(200));
    vi.stubGlobal("fetch", fetched);
    const adapter = new GeneratedClientAdapter(API, auth());
    const answered = adapter.request(() => generatedRequest(OpenAPI, { method: "GET", url: "/x" }));
    await vi.advanceTimersByTimeAsync(6_900);
    expect(fetched).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(200);
    await expect(answered).resolves.toBeDefined();
    expect(fetched).toHaveBeenCalledTimes(2);
  });

  it("says how long a rate limit asked for when it gives up", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => reply(429, { "Retry-After": "7", "X-Request-Id": "req-1" })));
    const adapter = new GeneratedClientAdapter(API, auth(), { maxRetries: 0 });
    const refused = await adapter
      .request(() => generatedRequest(OpenAPI, { method: "GET", url: "/x" }))
      .catch((error: unknown) => error);
    expect(refused).toBeInstanceOf(RateLimitError);
    expect((refused as RateLimitError).retryAfterMs).toBe(7_000);
    expect((refused as RateLimitError).requestId).toBe("req-1");
  });

  it("says how long a server that is failing asked for", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => reply(503, { "Retry-After": "30" })));
    const refused = await Promise.all([
      new HttpClient(API, auth(), { maxRetries: 0 }).request("GET", "/x"),
      new GeneratedClientAdapter(API, auth(), { maxRetries: 0 })
        .request(() => generatedRequest(OpenAPI, { method: "GET", url: "/x" })),
    ].map((one) => one.catch((error: unknown) => error)));
    for (const error of refused) {
      expect(error).toBeInstanceOf(ServerError);
      expect((error as ServerError).retryAfterMs).toBe(30_000);
    }
  });

  it("repeats what was refused, wherever the clients have been pointed since", async () => {
    const sent: { url: string; as: string | null; body: unknown }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
      sent.push({ url: String(url), as: new Headers(init.headers).get("Authorization"), body: init.body });
      return sent.length === 1 ? reply(429, { "Retry-After": "20" }) : reply(200);
    }));
    const one = new LemmaClient({ apiUrl: API, authUrl: "https://auth.example.test", podId: "first", token: "one" });
    const other = new LemmaClient({ apiUrl: "https://other.example.test", authUrl: "https://auth.example.test", podId: "elsewhere", token: "other" });
    const created = one.records.create("notes", { title: "mine" });
    await vi.advanceTimersByTimeAsync(1_000);
    one.setPodId("second");
    await other.tables.list();
    await vi.advanceTimersByTimeAsync(20_000);
    await created;
    expect(sent).toHaveLength(3);
    expect(sent[0].url).toContain(`${API}/pods/first/`);
    expect(sent[2]).toEqual(sent[0]);
    expect(sent[2].as).toBe("Bearer one");
  });

  /** Two writes put off by the server, and what the session does meanwhile. */
  async function putOff(meanwhile: (client: LemmaClient, signedIn: { id: string }) => unknown) {
    const signedIn = { id: "u1" };
    const sent: { as: string | null; cookies: unknown }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
      if (String(url).endsWith("/users/me")) return new Response(JSON.stringify({ ...signedIn, email: "a@example.test" }), { status: 200 });
      sent.push({ as: new Headers(init.headers).get("Authorization"), cookies: init.credentials });
      return sent.length <= 2 ? reply(429, { "Retry-After": "20" }) : reply(200);
    }));
    const client = new LemmaClient({ apiUrl: API, authUrl: "https://auth.example.test", podId: "p", token: "one" });
    await client.auth.checkAuth();
    const writes = [
      client.records.create("notes", { title: "mine" }),
      new HttpClient(API, client.auth).request("POST", "/x", { body: { title: "mine" } }),
    ].map((one) => one.then(() => "sent", (error: unknown) => error));
    await vi.advanceTimersByTimeAsync(1_000);
    await meanwhile(client, signedIn);
    await vi.advanceTimersByTimeAsync(20_000);
    return { sent, ended: await Promise.all(writes) };
  }

  it.each([
    ["whoever asked has signed out", (client: LemmaClient) => client.auth.signOut()],
    ["somebody else is signed in", (client: LemmaClient, signedIn: { id: string }) => {
      signedIn.id = "u2";
      return client.auth.checkAuth();
    }],
  ])("does not repeat it once %s", async (_, meanwhile) => {
    const { sent, ended } = await putOff(meanwhile);
    expect(sent).toHaveLength(2);
    for (const error of ended) expect(error).toBeInstanceOf(RateLimitError);
  });

  it("does when their session only had to be looked at again", async () => {
    const { sent, ended } = await putOff((client) => {
      client.auth.markUnauthenticated();
      return client.auth.checkAuth();
    });
    expect(ended).toEqual(["sent", "sent"]);
    expect(sent.every((one) => one.as === "Bearer one")).toBe(true);
  });

  it("repeats it with its own cookie policy, whoever else is asking at that moment", async () => {
    const sent: { url: string; cookies: unknown }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
      sent.push({ url: String(url), cookies: init.credentials });
      return sent.length === 1 ? reply(429, { "Retry-After": "20" }) : reply(200);
    }));
    const session = (isTokenMode: boolean, token: () => string | null) =>
      ({ isTokenMode, getBearerToken: token, ready: async () => undefined }) as unknown as AuthManager;
    const ask = (adapter: GeneratedClientAdapter, url: string) =>
      adapter.request(() => generatedRequest(OpenAPI, { method: "GET", url }));
    const other = new GeneratedClientAdapter(API, session(false, () => null));
    let reads = 0;
    const one = new GeneratedClientAdapter(API, session(true, () => {
      reads += 1;
      if (reads === 2) void ask(other, "/theirs");
      return "t";
    }));
    const answered = ask(one, "/mine");
    await vi.advanceTimersByTimeAsync(21_000);
    await answered;
    expect(sent.filter((each) => each.url.endsWith("/mine")).map((each) => each.cookies)).toEqual(["omit", "omit"]);
    expect(sent.filter((each) => each.url.endsWith("/theirs")).map((each) => each.cookies)).toEqual(["include"]);
  });
});

describe("a live socket the server takes and then drops", () => {
  function watch(lastsMs: number) {
    const opened: number[] = [];
    vi.stubGlobal("WebSocket", class {
      onopen: (() => void) | null = null;
      onmessage: ((event: { data: string }) => void) | null = null;
      onclose: ((event: { code: number }) => void) | null = null;
      onerror: (() => void) | null = null;
      constructor() {
        opened.push(Date.now());
        setTimeout(() => {
          this.onmessage?.({ data: JSON.stringify({ type: "ready" }) });
          setTimeout(() => this.onclose?.({ code: 1011 }), lastsMs);
        }, 50);
      }
      send() {}
      close() {}
    });
    vi.spyOn(Math, "random").mockReturnValue(0.5);
    const auth = { getAccessToken: async () => "T", refreshAccessToken: async () => "T" };
    const handle = watchDatastoreChanges(API, auth, "pod-1", { onChange: () => undefined });
    return { opened, handle };
  }

  it("is opened less and less often", async () => {
    const { opened, handle } = watch(0);
    await vi.advanceTimersByTimeAsync(5 * MINUTE);
    const before = opened.length;
    await vi.advanceTimersByTimeAsync(MINUTE);
    handle.close();
    expect(opened.length - before).toBeLessThanOrEqual(6);
    expect(opened.length - before).toBeGreaterThanOrEqual(2);
  });

  it("is opened again at once when it had been working", async () => {
    const { opened, handle } = watch(MINUTE);
    await vi.advanceTimersByTimeAsync(10 * MINUTE);
    handle.close();
    expect(opened.length).toBeGreaterThanOrEqual(9);
    // Up to the end: the last one opened is no older than any was when the
    // next took its place.
    for (const [at, when] of [...opened.slice(1), Date.now()].entries()) {
      expect(when - opened[at]).toBeLessThanOrEqual(MINUTE + 1_000);
    }
  });
});
