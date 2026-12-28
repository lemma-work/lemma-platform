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
const refuse = (statusCode: number) => reply(null).then(() => {
  throw Object.assign(new Error("Refused"), { statusCode });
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
  async function session(get: () => Promise<unknown>) {
    const client = {
      podId: "pod-1",
      withPod() { return this; },
      functions: { runs: { get } },
    } as unknown as LemmaClient;
    const onError = vi.fn();
    const hook = { current: null as UseFunctionSessionResult | null };
    const root = createRoot(document.createElement("div"));
    roots.push(root);
    await act(async () => {
      root.render(createElement(() => {
        hook.current = useFunctionSession({ client, functionName: "save", runId: "run-1", onError });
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

  it("stops when the server refuses the run", async () => {
    const get = vi.fn((): Promise<unknown> => refuse(404));
    const { now } = await session(get);
    await pass(MINUTE);
    expect(get).toHaveBeenCalledTimes(1);
    expect(now().isPolling).toBe(false);
    expect(now().error).not.toBeNull();
  });
});

describe("the token of an app in a frame", () => {
  it("is asked for once a minute at most on a clock running fast", async () => {
    let asked = 0;
    const host = { postMessage: (question: { id: string }) => {
      asked += 1;
      setTimeout(() => window.dispatchEvent(new MessageEvent("message", { source: host as unknown as Window, data: {
        id: question.id, type: TOKEN_MESSAGE, token: `token-${asked}`, expiresAt: new Date(Date.now() - 1_000).toISOString(),
      } })), REPLY_MS);
    } };
    const parent = Object.getOwnPropertyDescriptor(window, "parent");
    Object.defineProperty(window, "parent", { configurable: true, value: host });
    try {
      void new EmbeddedCredentials().renew();
      await pass(5 * MINUTE);
      expect(asked).toBeLessThanOrEqual(6);
      expect(asked).toBeGreaterThanOrEqual(4);
    } finally {
      if (parent) Object.defineProperty(window, "parent", parent);
      vi.clearAllTimers();
    }
  });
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
