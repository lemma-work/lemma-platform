import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthManager } from "../auth.js";
import type { LemmaClient } from "../client.js";
import { watchDatastoreChanges } from "../datastore-changes.js";
import { GeneratedClientAdapter } from "../generated.js";
import { HttpClient, RateLimitError } from "../http.js";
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
    for (const [at, when] of opened.slice(1).entries()) {
      expect(when - opened[at]).toBeLessThanOrEqual(MINUTE + 1_000);
    }
  });
});
