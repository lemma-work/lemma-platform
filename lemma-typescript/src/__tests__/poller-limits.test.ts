import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LemmaClient } from "../client.js";
import { AgentController } from "../core/agent/index.js";
import { WorkflowController } from "../core/workflow/index.js";
import { EmbeddedCredentials, TOKEN_MESSAGE } from "../embedded.js";
import type { HttpClient } from "../http.js";
import { MachineExecution, MachinesNamespace, type MachineProcessEvent } from "../namespaces/machines.js";
import {
  useAssistantSession,
  useFunctionSession,
  type UseAssistantSessionResult,
  type UseFunctionSessionResult,
} from "../react/index.js";

/**
 * What follows something on the server asks about it at a bounded rate, and
 * stops when there is nothing left to follow: the owner has gone, the thing
 * is over, or the server says it is not there.
 */

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const MINUTE = 60_000;
/** How long the fake server takes: a loop is only seen when answers take time. */
const REPLY_MS = 100;
const reply = <T,>(value: T) => new Promise<T>((resolve) => { setTimeout(() => resolve(value), REPLY_MS); });
const refuse = (statusCode: number, more: Record<string, unknown> = {}) => reply(null).then(() => {
  throw Object.assign(new Error("Refused"), { statusCode, ...more });
});

const roots: Root[] = [];

beforeEach(() => { vi.useFakeTimers(); });
afterEach(async () => {
  await act(async () => { for (const root of roots.splice(0)) root.unmount(); });
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function pass(ms: number): Promise<void> {
  for (let at = 0; at < ms; at += 250) {
    await act(async () => { await vi.advanceTimersByTimeAsync(Math.min(250, ms - at)); });
  }
}

describe("following a workflow run", () => {
  function runs(first: Record<string, unknown> = { status: "RUNNING" }) {
    let now: Record<string, unknown> = { id: "run-1", ...first };
    const get = vi.fn(() => reply(now));
    const client = {
      podId: "pod-1",
      withPod() { return this; },
      workflows: { runs: {
        get,
        list: vi.fn(() => refuse(403)),
        create: vi.fn(() => reply(now)),
        submitForm: vi.fn(() => reply(now)),
      } },
    } as unknown as LemmaClient;
    return { client, get, become: (next: Record<string, unknown>) => { now = { id: "run-1", ...next }; } };
  }
  const follow = (client: LemmaClient, pollIntervalMs?: number) =>
    new WorkflowController({ client, pollIntervalMs, scope: { podId: "pod-1", flowName: "flow" } });
  const onPerson = { status: "WAITING", active_wait: { wait_type: "HUMAN", node_id: "form" } };

  it("does not start for an owner that left while the run was being made", async () => {
    const server = runs();
    const controller = follow(server.client);
    void controller.start();
    await pass(REPLY_MS / 2);
    controller.destroy();
    await pass(MINUTE);
    expect(server.get).not.toHaveBeenCalled();
  });

  it("works again for an owner that came back", async () => {
    const server = runs();
    const controller = follow(server.client);
    controller.subscribe(() => undefined);
    controller.destroy();
    controller.subscribe(() => undefined);
    void controller.start();
    await pass(10_000);
    expect(server.get.mock.calls.length).toBeGreaterThanOrEqual(4);
    controller.destroy();
  });

  it("looks every two seconds at first, and less often at a run where nothing happens", async () => {
    const server = runs();
    const controller = follow(server.client);
    controller.setRunId("run-1");
    await pass(20_000);
    expect(server.get.mock.calls.length).toBeGreaterThanOrEqual(9);
    await pass(5 * MINUTE);
    server.get.mockClear();
    await pass(MINUTE);
    expect(server.get.mock.calls.length).toBeLessThanOrEqual(6);
    // It has moved on: looked at often again.
    server.become({ status: "RUNNING", current_node_id: "next" });
    await pass(10_000);
    server.get.mockClear();
    await pass(20_000);
    expect(server.get.mock.calls.length).toBeGreaterThanOrEqual(9);
    controller.destroy();
  });

  it("looks four times a minute at a run waiting on a person, and sees it answered elsewhere", async () => {
    const server = runs(onPerson);
    const controller = follow(server.client);
    controller.setRunId("run-1");
    await pass(MINUTE);
    expect(server.get.mock.calls.length).toBeLessThanOrEqual(5);
    server.become({ status: "RUNNING" });
    await pass(16_000);
    expect(controller.getState().status).toBe("RUNNING");
    controller.destroy();
  });

  it("is back to every two seconds as soon as the form is answered here", async () => {
    const server = runs(onPerson);
    const controller = follow(server.client);
    controller.setRunId("run-1");
    await pass(2_000);
    server.become({ status: "RUNNING" });
    void controller.resume({ inputs: { ok: true } });
    await pass(1_000);
    server.become({ status: "COMPLETED" });
    await pass(3_000);
    expect(controller.getState()).toMatchObject({ status: "COMPLETED", isPolling: false });
  });

  it("follows the next run at once when the one before it waits on a person", async () => {
    const server = runs(onPerson);
    const controller = follow(server.client);
    controller.setRunId("run-1");
    await pass(3_000);
    server.become({ status: "RUNNING" });
    void controller.start();
    await pass(1_000);
    server.become({ status: "COMPLETED" });
    await pass(3_000);
    expect(controller.getState().status).toBe("COMPLETED");
  });

  it("outlasts a server that does not answer, looking less often, and says so once", async () => {
    const onError = vi.fn();
    const server = runs();
    const controller = new WorkflowController({ client: server.client, scope: { podId: "pod-1", flowName: "flow" }, onError });
    controller.setRunId("run-1");
    await pass(5_000);
    server.get.mockImplementation(() => refuse(503));
    await pass(5 * MINUTE);
    server.get.mockClear();
    await pass(MINUTE);
    expect(server.get.mock.calls.length).toBeLessThanOrEqual(4);
    expect(onError).toHaveBeenCalledTimes(1);
    server.get.mockImplementation(() => reply({ id: "run-1", status: "COMPLETED" }));
    await pass(31_000);
    expect(controller.getState()).toMatchObject({ status: "COMPLETED", isPolling: false, error: null });
  });

  it("stops when the server refuses the run", async () => {
    const server = runs();
    server.get.mockImplementation(() => refuse(404));
    const controller = follow(server.client);
    controller.setRunId("run-1");
    await pass(MINUTE);
    expect(server.get).toHaveBeenCalledTimes(1);
    expect(controller.getState()).toMatchObject({ isPolling: false });
    expect(controller.getState().error).not.toBeNull();
  });

  it("is over with the run, though the page fails at what it is told", async () => {
    const onError = vi.fn();
    const server = runs({ status: "COMPLETED" });
    const onRun = () => { throw new TypeError("undefined is not a function"); };
    const controller = new WorkflowController({ client: server.client, scope: { podId: "pod-1", flowName: "flow" }, onError, onRun });
    controller.setRunId("run-1");
    await pass(MINUTE);
    expect(server.get).toHaveBeenCalledTimes(1);
    expect(onError).toHaveBeenCalledTimes(1);
    expect(controller.getState()).toMatchObject({ status: "COMPLETED", isPolling: false });
  });

  it("does not take back an error of something else once it is answered", async () => {
    const server = runs();
    server.get.mockImplementationOnce(() => refuse(503));
    const controller = follow(server.client);
    controller.setRunId("run-1");
    await pass(250);
    expect(controller.getState().error).toMatchObject({ statusCode: 503 });
    void controller.listHistory({});
    await pass(10_000);
    expect(server.get.mock.calls.length).toBeGreaterThan(1);
    expect(controller.getState().error).toMatchObject({ statusCode: 403 });
  });

  it("says that the run was refused, though it had already said there was no answer", async () => {
    const onError = vi.fn();
    const server = runs();
    server.get.mockImplementationOnce(() => refuse(503)).mockImplementation(() => refuse(404));
    const controller = new WorkflowController({ client: server.client, scope: { podId: "pod-1", flowName: "flow" }, onError });
    controller.setRunId("run-1");
    await pass(MINUTE);
    expect(onError.mock.calls.map(([error]) => (error as { statusCode: number }).statusCode)).toEqual([503, 404]);
    expect(controller.getState().error).toMatchObject({ statusCode: 404 });
  });

  it("leaves a server that is limiting it alone for as long as it asked", async () => {
    const server = runs();
    server.get.mockImplementationOnce(() => refuse(429, { retryAfterMs: 20_000 }));
    const controller = follow(server.client);
    controller.setRunId("run-1");
    await pass(20_000);
    expect(server.get).toHaveBeenCalledTimes(1);
    await pass(1_000);
    expect(server.get).toHaveBeenCalledTimes(2);
    controller.destroy();
  });

  it("is not undone by a look that was still out when the form was answered", async () => {
    const server = runs(onPerson);
    const controller = follow(server.client);
    controller.setRunId("run-1");
    await pass(1_000);
    // The next look is slow, and says what was true when it was made.
    server.get.mockImplementationOnce(() => new Promise((resolve) => { setTimeout(() => resolve({ id: "run-1", ...onPerson }), 5_000); }));
    await pass(15_000);
    server.become({ status: "COMPLETED" });
    await act(async () => { void controller.resume({ inputs: { ok: true } }); });
    await pass(10_000);
    expect(controller.getState()).toMatchObject({ status: "COMPLETED", isPolling: false });
  });

  it("looks twice a second at most, whatever interval it is given", async () => {
    const server = runs();
    const controller = follow(server.client, 0);
    controller.setRunId("run-1");
    await pass(MINUTE);
    expect(server.get.mock.calls.length).toBeLessThanOrEqual(120);
    controller.destroy();
  });
});

describe("a machine process's output", () => {
  function machine(options: { chatty?: boolean } = {}) {
    let sequence = 0;
    let done = false;
    const output = vi.fn((after: number, wait: number) => {
      const page = () => ({
        chunks: options.chatty ? [{ sequence: (sequence += 1), channel: "stdout", data: "x" }] : [],
        next_sequence: Math.max(after, sequence),
        state: done ? "succeeded" : "running",
        exit_code: done ? 0 : null,
      });
      // With nothing to say, the server holds the question.
      return options.chatty || done ? reply(null).then(page) : new Promise((resolve) => { setTimeout(() => resolve(page()), wait * 1_000); });
    });
    const http = {
      getBaseUrl: () => "https://api.example.test",
      request: (_method: string, _path: string, given: { params: { after?: number; wait_seconds?: number } }) =>
        output(given.params.after ?? 0, given.params.wait_seconds ?? 0),
    } as unknown as HttpClient;
    const machines = new MachinesNamespace(http, { WebSocket: null });
    return { output, finish: () => { done = true; }, execution: new MachineExecution(machines, "me", { id: "p1" } as never) };
  }

  it("is asked for once a second at most while the process never stops writing", async () => {
    const { output, execution, finish } = machine({ chatty: true });
    const ended = execution.wait();
    await pass(MINUTE);
    expect(output.mock.calls.length).toBeGreaterThanOrEqual(50);
    // A burst of ten, and one a second.
    expect(output.mock.calls.length).toBeLessThanOrEqual(71);
    finish();
    await pass(2_000);
    await expect(ended).resolves.toEqual({ state: "succeeded", exit_code: 0 });
  });

  it("is not asked for again once the reader's signal is aborted", async () => {
    const { output, execution } = machine({ chatty: true });
    const leaving = new AbortController();
    const seen: MachineProcessEvent[] = [];
    const reading = (async () => { for await (const event of execution.events(0, { signal: leaving.signal })) seen.push(event); })();
    await pass(5_000);
    leaving.abort();
    const asked = output.mock.calls.length;
    await pass(1_000);
    await reading;
    await pass(MINUTE);
    expect(output.mock.calls.length).toBe(asked);
    expect(seen.length).toBeGreaterThan(0);
  });

  it("ends with the reader's signal, whatever is still to come", async () => {
    // Held by the server, which has nothing to say.
    const called = new AbortController();
    const asked: (AbortSignal | undefined)[] = [];
    const quiet = new MachineExecution(new MachinesNamespace({
      getBaseUrl: () => "https://api.example.test",
      request: (_method: string, _path: string, given: { signal?: AbortSignal }) => {
        asked.push(given.signal);
        return new Promise((_, reject) => {
          given.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
        });
      },
    } as unknown as HttpClient, { WebSocket: null }), "me", { id: "p1" } as never);
    let ended = false;
    const reading = (async () => { for await (const event of quiet.events(0, { signal: called.signal })) void event; ended = true; })();
    await pass(5_000);
    called.abort();
    await pass(250);
    expect(ended).toBe(true);
    await reading;
    expect(asked).toHaveLength(1);
  });

  it.each(["polled", "over a socket"])("says nothing more once called off, with more of it in hand, %s", async (how) => {
    const said = ["one", "two"].map((data, at) => ({ sequence: at + 1, channel: "stdout", data }));
    class Socket {
      readyState = 1;
      onmessage: ((message: { data: string }) => void) | null = null;
      constructor() {
        setTimeout(() => {
          for (const chunk of said) this.onmessage?.({ data: JSON.stringify({ type: "output", ...chunk }) });
          this.onmessage?.({ data: JSON.stringify({ type: "exit", state: "succeeded", exit_code: 0 }) });
        }, REPLY_MS);
      }
      close() {}
    }
    const machines = new MachinesNamespace({
      getBaseUrl: () => "https://api.example.test",
      request: () => reply({ chunks: said, next_sequence: 2, state: "succeeded", exit_code: 0 }),
    } as unknown as HttpClient, { WebSocket: how === "polled" ? null : Socket as never });
    const execution = new MachineExecution(machines, "me", { id: "p1" } as never);
    const calledOff = new AbortController();
    const seen: string[] = [];
    const reading = (async () => {
      for await (const event of execution.events(0, { signal: calledOff.signal })) {
        seen.push(event.type === "output" ? event.data : "exit");
        calledOff.abort();
      }
    })();
    await pass(1_000);
    await reading;
    expect(seen).toEqual(["one"]);
  });

  it("is no longer listened for once called off between two reads", async () => {
    const opened: Socket[] = [];
    class Socket {
      readyState = 1;
      onmessage: ((message: { data: string }) => void) | null = null;
      constructor() { opened.push(this); }
      close = vi.fn(() => { this.readyState = 3; });
      says(sequence: number) {
        this.onmessage?.({ data: JSON.stringify({ type: "output", sequence, channel: "stdout", data: "x" }) });
      }
    }
    const request = vi.fn(() => reply(undefined));
    const machines = new MachinesNamespace(
      { getBaseUrl: () => "https://api.example.test", request } as unknown as HttpClient,
      { WebSocket: Socket as never },
    );
    const execution = new MachineExecution(machines, "me", { id: "p1" } as never);
    const calledOff = new AbortController();
    const events = execution.events(0, { signal: calledOff.signal });
    const first = events.next();
    opened[0].says(1);
    await expect(first).resolves.toMatchObject({ value: { sequence: 1 } });

    calledOff.abort();
    expect(opened[0].close).toHaveBeenCalledTimes(1);
    opened[0].says(2);
    await expect(events.next()).resolves.toMatchObject({ done: true });
    expect(opened).toHaveLength(1);
    expect(opened[0].close).toHaveBeenCalledTimes(1);
    expect(request).not.toHaveBeenCalled();
  });

  it("says nothing once called off, though it was just being handed over", async () => {
    const opened: Socket[] = [];
    class Socket {
      readyState = 1;
      onmessage: ((message: { data: string }) => void) | null = null;
      constructor() { opened.push(this); }
      close() { this.readyState = 3; }
    }
    const http = { getBaseUrl: () => "https://api.example.test", request: () => reply(undefined) } as unknown as HttpClient;
    const execution = new MachineExecution(new MachinesNamespace(http, { WebSocket: Socket as never }), "me", { id: "p1" } as never);
    const calledOff = new AbortController();
    const events = execution.events(0, { signal: calledOff.signal });
    const first = events.next();
    opened[0].onmessage?.({ data: JSON.stringify({ type: "exit", state: "succeeded", exit_code: 0 }) });
    await Promise.resolve();
    calledOff.abort();
    await expect(first).resolves.toMatchObject({ done: true });
  });

  it("leaves nothing behind on the signal that called it off", async () => {
    const opened: Socket[] = [];
    class Socket {
      readyState = 1;
      onmessage: ((message: { data: string }) => void) | null = null;
      constructor() { opened.push(this); }
      close() { this.readyState = 3; }
    }
    const http = { getBaseUrl: () => "https://api.example.test", request: () => reply(undefined) } as unknown as HttpClient;
    const execution = new MachineExecution(new MachinesNamespace(http, { WebSocket: Socket as never }), "me", { id: "p1" } as never);
    const calledOff = new AbortController();
    const { signal } = calledOff;
    const kept = new Set<unknown>();
    const add = signal.addEventListener.bind(signal);
    const remove = signal.removeEventListener.bind(signal);
    signal.addEventListener = (type: string, listener: never, options?: AddEventListenerOptions) => {
      if (!options?.once) kept.add(listener);
      add(type, listener, options);
    };
    signal.removeEventListener = (type: string, listener: never) => {
      kept.delete(listener);
      remove(type, listener);
    };
    const events = execution.events(0, { signal });
    const first = events.next();
    opened[0].onmessage?.({ data: JSON.stringify({ type: "output", sequence: 1, channel: "stdout", data: "x" }) });
    await first;
    calledOff.abort();
    expect(kept.size).toBe(0);
  });

  it("of a command that is soon over is there as soon as it is", async () => {
    const { output, execution, finish } = machine({ chatty: true });
    let endedAt = 0;
    const startedAt = Date.now();
    const ended = execution.wait().then(() => { endedAt = Date.now(); });
    await pass(REPLY_MS * 3);
    finish();
    await pass(2_000);
    await ended;
    expect(endedAt - startedAt).toBeLessThanOrEqual(REPLY_MS * 5);
    expect(output.mock.calls.length).toBeLessThanOrEqual(5);
  });
});

describe("following a function run", () => {
  async function session(get: () => Promise<unknown>, onRun?: () => void) {
    const client = {
      podId: "pod-1",
      withPod() { return this; },
      functions: { runs: { get, list: () => refuse(403) } },
    } as unknown as LemmaClient;
    const onError = vi.fn();
    const hook = { current: null as UseFunctionSessionResult | null };
    const root = createRoot(document.createElement("div"));
    roots.push(root);
    await act(async () => {
      root.render(createElement(() => {
        hook.current = useFunctionSession({ client, functionName: "save", runId: "run-1", onError, onRun });
        return null;
      }));
    });
    return { now: () => hook.current!, onError };
  }

  it("outlasts a server that does not answer, looking less often, and says so once", async () => {
    const get = vi.fn((): Promise<unknown> => reply({ id: "run-1", status: "RUNNING" }));
    const { now, onError } = await session(get);
    await pass(5_000);
    get.mockImplementation(() => refuse(503));
    await pass(5 * MINUTE);
    get.mockClear();
    await pass(MINUTE);
    expect(get.mock.calls.length).toBeLessThanOrEqual(4);
    expect(onError).toHaveBeenCalledTimes(1);
    get.mockImplementation(() => reply({ id: "run-1", status: "COMPLETED" }));
    await pass(31_000);
    expect(now()).toMatchObject({ status: "COMPLETED", isPolling: false, error: null });
  });

  it("says that the run was refused, though it had already said there was no answer", async () => {
    const get = vi.fn((): Promise<unknown> => refuse(404)).mockImplementationOnce(() => refuse(503));
    const { now, onError } = await session(get);
    await pass(MINUTE);
    expect(onError.mock.calls.map(([error]) => (error as { statusCode: number }).statusCode)).toEqual([503, 404]);
    expect(now().error).toMatchObject({ statusCode: 404 });
  });

  it("leaves a server that is limiting it alone for as long as it asked", async () => {
    const get = vi.fn((): Promise<unknown> => reply({ id: "run-1", status: "RUNNING" }))
      .mockImplementationOnce(() => refuse(429, { retryAfterMs: 20_000 }));
    await session(get);
    await pass(20_000);
    expect(get).toHaveBeenCalledTimes(1);
    await pass(1_000);
    expect(get.mock.calls.length).toBeGreaterThan(1);
  });

  it("stops when the server refuses the run", async () => {
    const get = vi.fn((): Promise<unknown> => refuse(404));
    const { now } = await session(get);
    await pass(MINUTE);
    expect(get).toHaveBeenCalledTimes(1);
    expect(now().isPolling).toBe(false);
    expect(now().error).not.toBeNull();
  });

  it("is over with the run, though the page fails at what it is told", async () => {
    const get = vi.fn((): Promise<unknown> => reply({ id: "run-1", status: "COMPLETED" }));
    const { now, onError } = await session(get, () => { throw new TypeError("undefined is not a function"); });
    await pass(MINUTE);
    expect(get).toHaveBeenCalledTimes(1);
    expect(onError).toHaveBeenCalledTimes(1);
    expect(now()).toMatchObject({ status: "COMPLETED", isPolling: false });
  });

  it("does not take back an error of something else once it is answered", async () => {
    const get = vi.fn((): Promise<unknown> => reply({ id: "run-1", status: "RUNNING" })).mockImplementationOnce(() => refuse(503));
    const { now } = await session(get);
    await pass(250);
    expect(now().error).toMatchObject({ statusCode: 503 });
    await act(async () => { void now().listHistory(); });
    await pass(10_000);
    expect(get.mock.calls.length).toBeGreaterThan(1);
    expect(now().error).toMatchObject({ statusCode: 403 });
  });
});

describe("the token of an app in a frame", () => {
  /** A view whose tokens last this long, for as long as `run` takes. */
  async function framed(lastsMs: number, run: (credentials: EmbeddedCredentials, view: { asked: number; endsAt: number }) => Promise<void>) {
    const view = { asked: 0, endsAt: 0 };
    const host = { postMessage: (question: { id: string }) => {
      view.asked += 1;
      setTimeout(() => {
        view.endsAt = Date.now() + lastsMs;
        window.dispatchEvent(new MessageEvent("message", { source: host as unknown as Window, data: {
          id: question.id, type: TOKEN_MESSAGE, token: `token-${view.asked}`, expiresAt: new Date(view.endsAt).toISOString(),
        } }));
      }, REPLY_MS);
    } };
    const parent = Object.getOwnPropertyDescriptor(window, "parent");
    Object.defineProperty(window, "parent", { configurable: true, value: host });
    try {
      const credentials = new EmbeddedCredentials();
      void credentials.renew();
      await run(credentials, view);
    } finally {
      if (parent) Object.defineProperty(window, "parent", parent);
      vi.clearAllTimers();
    }
  }

  it("is asked for once a minute at most on a clock running fast", () => framed(-1_000, async (_, view) => {
    await pass(5 * MINUTE);
    expect(view.asked).toBeLessThanOrEqual(6);
    expect(view.asked).toBeGreaterThanOrEqual(4);
  }));

  it.each([30_000, MINUTE, 90_000])("that lasts %i ms is renewed before it is over", (lastsMs) => framed(lastsMs, async (_, view) => {
    await pass(1_000);
    for (let gone = 0; gone < 5 * MINUTE; gone += 1_000) {
      await pass(1_000);
      expect(view.endsAt).toBeGreaterThan(Date.now());
    }
    expect(view.asked).toBeLessThanOrEqual(Math.ceil((5 * MINUTE) / (lastsMs / 3)));
  }));
});

describe("a conversation's stream", () => {
  const auth = { getState: () => ({ status: "authenticated", user: null }), subscribe: () => () => undefined };
  function sse(...events: Record<string, unknown>[]): ReadableStream<Uint8Array> {
    const encoder = new TextEncoder();
    return new ReadableStream<Uint8Array>({ start(controller) {
      for (const event of events) controller.enqueue(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
      controller.close();
    } });
  }
  /** A stream that says these and stays open until it is aborted. */
  function openStream(signal: AbortSignal | undefined, ...events: Record<string, unknown>[]): ReadableStream<Uint8Array> {
    const encoder = new TextEncoder();
    return new ReadableStream<Uint8Array>({ start(controller) {
      for (const event of events) controller.enqueue(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
      signal?.addEventListener("abort", () => controller.error(Object.assign(new Error("Aborted"), { name: "AbortError" })));
    } });
  }
  function conversations(parts: Record<string, unknown>) {
    const record = { id: "conv-1", pod_id: "pod-1", status: "WAITING" };
    const get = vi.fn((): Promise<unknown> => reply(record));
    const list = vi.fn((): Promise<unknown> => reply({ items: [], limit: 100, next_page_token: null }));
    const client = {
      podId: "pod-1", auth, withPod() { return this; },
      conversations: { get, list: async () => ({ items: [] }), messages: { list }, ...parts },
    } as unknown as LemmaClient;
    return { client, get, list, record };
  }
  async function session(client: LemmaClient) {
    const held: { now: UseAssistantSessionResult | null } = { now: null };
    const root = createRoot(document.createElement("div"));
    roots.push(root);
    const View = () => {
      held.now = useAssistantSession({ client, podId: "pod-1", conversationId: "conv-1", autoLoad: false, autoResume: false });
      return null;
    };
    await act(async () => { root.render(createElement(View)); });
    return { now: () => held.now! };
  }

  const follow = (client: LemmaClient) => new AgentController({ client, initialConversationId: "conv-1", scope: { podId: "pod-1" } });

  it.each([403, 404, 410])("is not gone back to once the conversation answers %i", async (status) => {
    const resumeStream = vi.fn(() => refuse(status));
    const server = conversations({ resumeStream, sendMessageStream: async () => {
      server.get.mockImplementation(() => refuse(status));
      server.list.mockImplementation(() => refuse(status));
      return sse({ type: "message", data: { id: "m1", role: "assistant", text: "Hi" } });
    } });
    const { now } = await session(server.client);
    await act(async () => { void now().sendMessage("Hello").catch(() => undefined); });
    await pass(5 * MINUTE);
    // One read before the send, one that was refused.
    expect(server.get.mock.calls.length).toBeLessThanOrEqual(2);
    expect(resumeStream).not.toHaveBeenCalled();
    expect(now().isStreaming).toBe(false);
    expect(now().error).not.toBeNull();
  });

  it("is not gone back to by a controller once somebody else is signed in", async () => {
    const theirs = { ...auth, person: {} };
    const resumeStream = vi.fn(async () => sse());
    const server = conversations({ resumeStream, sendMessageStream: async () => sse() });
    server.get.mockImplementation(() => reply({ ...server.record, status: "RUNNING" }));
    const controller = follow({ ...server.client, auth: theirs } as unknown as LemmaClient);
    void controller.sendMessage("Hello").catch(() => undefined);
    await pass(20_000);
    expect(resumeStream).toHaveBeenCalled();
    theirs.person = {};
    const asked = () => [server.get, server.list, resumeStream].map((one) => one.mock.calls.length);
    const before = asked();
    await pass(MINUTE);
    expect(asked()).toEqual(before);
  });

  it("is still gone back to when the server only failed to answer", async () => {
    const resumeStream = vi.fn(async () => sse({ type: "completed", data: { status: "COMPLETED" } }));
    let reads = 0;
    const server = conversations({ resumeStream, sendMessageStream: async () => sse({ type: "token", data: "Hi", kind: "text" }) });
    server.get.mockImplementation(() => ((reads += 1) === 2 ? refuse(503) : reply({ ...server.record, status: "RUNNING" })));
    const { now } = await session(server.client);
    await act(async () => { void now().sendMessage("Hello").catch(() => undefined); });
    await pass(20_000);
    expect(resumeStream).toHaveBeenCalled();
  });

  it("does not take down the one that replaced it", async () => {
    let sends = 0;
    const server = conversations({ sendMessageStream: async (_id: string, _payload: unknown, options: { signal?: AbortSignal }) => {
      sends += 1;
      return openStream(options.signal, { type: "token", data: sends === 1 ? "first" : "second", kind: "text" });
    } });
    const { now } = await session(server.client);
    await act(async () => { void now().sendMessage("One").catch(() => undefined); });
    await pass(1_000);
    expect(now().streamingText).toBe("first");
    await act(async () => { void now().sendMessage("Two").catch(() => undefined); });
    await pass(1_000);
    expect(now()).toMatchObject({ streamingText: "second", isStreaming: true });
    await act(async () => { now().cancel(); });
    await pass(1_000);
    expect(now()).toMatchObject({ streamingText: "", isStreaming: false });
  });

  it("that fails to open leaves the way clear for the next", async () => {
    const resumeStream = vi.fn(async () => sse({ type: "completed", data: { status: "COMPLETED" } }));
    const server = conversations({ resumeStream, sendMessageStream: () => refuse(500) });
    const { now } = await session(server.client);
    await act(async () => { void now().sendMessage("Hello").catch(() => undefined); });
    await pass(1_000);
    server.get.mockImplementation(() => reply({ ...server.record, status: "RUNNING" }));
    await act(async () => { void now().resumeIfRunning("conv-1", { expectRun: true }).catch(() => undefined); });
    await pass(5_000);
    expect(resumeStream).toHaveBeenCalledTimes(1);
  });

  it("called off by a newer one is not an error to show", async () => {
    const server = conversations({ resumeStream: vi.fn(async (_id: string, options: { signal: AbortSignal }) => {
      await new Promise((_, reject) => {
        options.signal.addEventListener("abort", () => reject(Object.assign(new Error("Left"), { name: "AbortError" })));
      });
    }) });
    const { now } = await session(server.client);
    await act(async () => { void now().resume("conv-1").catch(() => undefined); });
    await pass(500);
    await act(async () => { void now().resume("conv-1").catch(() => undefined); });
    await pass(500);
    expect(now().error).toBeNull();
  });

  it("is waited for in the conversation on screen, whatever is said of another", async () => {
    let running = false;
    const resumeStream = vi.fn(async () => sse({ type: "completed", data: { status: "COMPLETED" } }));
    const server = conversations({ resumeStream });
    server.get.mockImplementation(() => reply({ ...server.record, status: running ? "RUNNING" : "WAITING" }));
    const { now } = await session(server.client);
    await act(async () => { void now().resumeIfRunning("conv-1", { expectRun: "queued", force: true }); });
    await pass(1_000);
    await act(async () => { void now().resumeIfRunning("conv-0", { expectRun: "queued", force: true }); });
    await pass(1_000);
    running = true;
    await pass(MINUTE);
    expect(resumeStream).toHaveBeenCalledTimes(1);
  });

  it("is not opened by a controller whose owner has gone", async () => {
    const resumeStream = vi.fn(async () => sse());
    const server = conversations({ resumeStream });
    server.get.mockImplementation(() => reply({ ...server.record, status: "RUNNING" }));
    const controller = follow(server.client);
    void controller.resumeIfRunning("conv-1").catch(() => undefined);
    await pass(REPLY_MS / 2);
    controller.destroy();
    await pass(MINUTE);
    expect(resumeStream).not.toHaveBeenCalled();
  });

  it("of a message whose sender has gone is sent, and not followed", async () => {
    const signals: AbortSignal[] = [];
    const server = conversations({ resumeStream: vi.fn(), sendMessageStream: vi.fn(async (_id: string, _payload: unknown, options: { signal: AbortSignal }) => {
      signals.push(options.signal);
      return openStream(options.signal);
    }) });
    const controller = follow(server.client);
    void controller.sendMessage("Hello").catch(() => undefined);
    await pass(REPLY_MS / 2);
    controller.destroy();
    await pass(1_000);
    expect(signals).toHaveLength(1);
    expect(signals[0].aborted).toBe(true);
    expect(controller.getState().isStreaming).toBe(false);
  });

  it("of a conversation still being made when its owner went is not followed either", async () => {
    const signals: AbortSignal[] = [];
    const server = conversations({
      create: () => reply({ id: "conv-2", pod_id: "pod-1", status: "WAITING" }),
      sendMessageStream: async (_id: string, _payload: unknown, options: { signal: AbortSignal }) => {
        signals.push(options.signal);
        return openStream(options.signal);
      },
    });
    const controller = new AgentController({ client: server.client, scope: { podId: "pod-1" } });
    void controller.createConversation({ setActive: true }).then(() => controller.sendMessage("Hello")).catch(() => undefined);
    controller.destroy();
    await pass(2_000);
    expect(signals.map((signal) => signal.aborted)).toEqual([true]);
  });

  it("is not gone back to by a controller once the conversation is not there", async () => {
    const resumeStream = vi.fn(() => refuse(404));
    const server = conversations({ resumeStream, sendMessageStream: async () => {
      server.get.mockImplementation(() => refuse(404));
      return sse({ type: "token", data: "Hi", kind: "text" });
    } });
    const controller = follow(server.client);
    void controller.sendMessage("Hello").catch(() => undefined);
    await pass(5 * MINUTE);
    expect(server.get.mock.calls.length).toBeLessThanOrEqual(2);
    expect(resumeStream).not.toHaveBeenCalled();
    expect(controller.getState().isStreaming).toBe(false);
  });
});
