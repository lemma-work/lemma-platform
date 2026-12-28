import { afterEach, describe, expect, it, vi } from "vitest";

import type { HttpClient } from "../http.js";
import {
  MachinesNamespace,
  machinePathRef,
  type MachineProcessEvent,
  type WebSocketFactory,
} from "../namespaces/machines.js";

interface Asked {
  method: string;
  path: string;
  options: { params?: Record<string, unknown>; body?: unknown };
}

/** An HttpClient that answers from `answers`, keyed by "METHOD path". */
function fakeHttp(answers: Record<string, unknown | ((asked: Asked) => unknown)> = {}) {
  const asked: Asked[] = [];
  const http = {
    getBaseUrl: () => "https://api.example.test",
    async request(method: string, path: string, options: Asked["options"] = {}) {
      const entry = { method, path, options };
      asked.push(entry);
      const answer = answers[`${method} ${path}`];
      return typeof answer === "function" ? (answer as (a: Asked) => unknown)(entry) : answer;
    },
  } as unknown as HttpClient;
  return { http, asked };
}

afterEach(() => vi.restoreAllMocks());

describe("machine refs in paths", () => {
  it("writes a pod machine's display form with a colon, each part escaped", () => {
    expect(machinePathRef("pod:abc-123/build box")).toBe("pod:abc-123:build%20box");
    expect(machinePathRef("pod:abc-123:build")).toBe("pod:abc-123:build");
    expect(machinePathRef("mine:laptop")).toBe("mine:laptop");
    expect(machinePathRef("me")).toBe("me");
    expect(machinePathRef("a/b")).toBe("a%2Fb");
  });

  it("calls the route for the encoded ref", async () => {
    const { http, asked } = fakeHttp({ "POST /machines/pod:p1:ci:restart": undefined });
    await new MachinesNamespace(http).restart("pod:p1/ci");
    expect(asked[0]).toMatchObject({ method: "POST", path: "/machines/pod:p1:ci:restart" });
  });

  it("lists a pod's machines by pod id", async () => {
    const { http, asked } = fakeHttp({ "GET /machines": { machines: [{ ref: "pod:p1/ci" }] } });
    const machines = await new MachinesNamespace(http).list({ podId: "p1" });
    expect(machines).toEqual([{ ref: "pod:p1/ci" }]);
    expect(asked[0].options.params).toEqual({ pod_id: "p1" });
  });
});

interface ScriptedSocket {
  sent: string[];
  emit(message: unknown): void;
  close(): void;
}

/** A socket that runs `script` once it is open. */
function fakeSocket(script: (socket: ScriptedSocket) => void) {
  const opened: FakeSocket[] = [];
  class FakeSocket {
    readyState = 0;
    sent: string[] = [];
    onmessage: ((event: { data: string }) => void) | null = null;
    onclose: (() => void) | null = null;
    onerror: (() => void) | null = null;
    constructor(readonly url: string) {
      opened.push(this);
      queueMicrotask(() => {
        this.readyState = 1;
        script(this);
      });
    }
    emit(message: unknown) {
      this.onmessage?.({ data: JSON.stringify(message) });
    }
    send(data: string) {
      this.sent.push(data);
    }
    close() {
      this.readyState = 3;
      this.onclose?.();
    }
  }
  return { factory: FakeSocket as unknown as WebSocketFactory, opened };
}

async function collect(events: AsyncIterable<MachineProcessEvent>): Promise<MachineProcessEvent[]> {
  const seen: MachineProcessEvent[] = [];
  for await (const event of events) seen.push(event);
  return seen;
}

describe("exec", () => {
  const started = { id: "proc-1", command: "ls", cwd: "/home/user", state: "running" };

  it("works in the client's pod on your own machine, and in its own on a pod's", async () => {
    const { http, asked } = fakeHttp({
      "POST /machines/me/processes": started,
      "POST /machines/pod:p2:ci/processes": started,
    });
    const bound = new MachinesNamespace(http, { podId: () => "p1" });

    await bound.processes.start("me", { command: "ls" });
    await bound.processes.start("me", { command: "ls", podId: "p3" });
    await bound.processes.start("pod:p2:ci", { command: "ls", podId: "p3" });
    await new MachinesNamespace(http).processes.start("me", { command: "ls" });

    const pods = asked.map(({ options }) => (options.body as { pod_id?: string }).pod_id);
    expect(pods).toEqual(["p1", "p3", undefined, undefined]);
  });

  it("streams output and the exit over the process socket", async () => {
    const { http, asked } = fakeHttp({ "POST /machines/me/processes": started });
    const { factory, opened } = fakeSocket((socket) => {
      socket.emit({ type: "output", sequence: 1, channel: "stdout", data: "a\n" });
      socket.emit({ type: "output", sequence: 2, channel: "stderr", data: "b\n" });
      socket.emit({ type: "exit", state: "succeeded", exit_code: 0 });
    });
    const machines = new MachinesNamespace(http, { WebSocket: factory, bearerToken: () => "tok" });

    const run = await machines.exec("me", { command: "ls", timeoutSeconds: 5, tty: { cols: 80, rows: 24 } });
    const events = await collect(run);

    expect(run.id).toBe("proc-1");
    expect(asked[0].options.body).toMatchObject({
      command: "ls",
      timeout_seconds: 5,
      tty: { cols: 80, rows: 24 },
    });
    expect(opened[0].url).toBe(
      "wss://api.example.test/machines/me/processes/proc-1/stream?access_token=tok",
    );
    expect(events).toEqual([
      { type: "output", sequence: 1, channel: "stdout", data: "a\n" },
      { type: "output", sequence: 2, channel: "stderr", data: "b\n" },
      { type: "exit", state: "succeeded", exit_code: 0 },
    ]);
  });

  it("carries on by polling from the last sequence when the socket drops", async () => {
    const { http, asked } = fakeHttp({
      "POST /machines/pod:p1:ci/processes": started,
      "GET /machines/pod:p1:ci/processes/proc-1/output": ({ options }: Asked) =>
        options.params?.after === 1
          ? { chunks: [{ sequence: 2, channel: "stdout", data: "two" }], next_sequence: 2, state: "failed", exit_code: 3 }
          : { chunks: [], next_sequence: 0, state: "running" },
    });
    const { factory } = fakeSocket((socket) => {
      socket.emit({ type: "output", sequence: 1, channel: "stdout", data: "one" });
      socket.close();
    });
    const machines = new MachinesNamespace(http, { WebSocket: factory });

    const events = await collect(await machines.exec("pod:p1/ci", { command: "make" }));

    expect(events.map((e) => (e.type === "output" ? e.data : `exit ${e.exit_code}`))).toEqual([
      "one",
      "two",
      "exit 3",
    ]);
    expect(asked.at(-1)?.options.params).toEqual({ after: 1, wait_seconds: 20 });
  });

  it("polls when there is no WebSocket at all", async () => {
    let page = 0;
    const { http } = fakeHttp({
      "POST /machines/me/processes": started,
      "GET /machines/me/processes/proc-1/output": () =>
        ++page === 1
          ? { chunks: [{ sequence: 1, channel: "pty", data: "$ " }], next_sequence: 1, state: "running" }
          : { chunks: [], next_sequence: 1, state: "cancelled", exit_code: null },
    });
    const machines = new MachinesNamespace(http, { WebSocket: null });

    const run = await machines.exec("me", { command: "bash" });

    expect(await collect(run)).toEqual([
      { type: "output", sequence: 1, channel: "pty", data: "$ " },
      { type: "exit", state: "cancelled", exit_code: null },
    ]);
  });

  it("types into the socket while it is open, and by request otherwise", async () => {
    const { http, asked } = fakeHttp({ "POST /machines/me/processes": started });
    let socketRef: ScriptedSocket | null = null;
    const { factory } = fakeSocket((socket) => {
      socketRef = socket;
    });
    const machines = new MachinesNamespace(http, { WebSocket: factory });
    const run = await machines.exec("me", { command: "bash" });

    await run.input("before");
    expect(asked.at(-1)).toMatchObject({ path: "/machines/me/processes/proc-1:input", options: { body: { data: "before" } } });

    const iterator = run[Symbol.asyncIterator]();
    const pending = iterator.next();
    await new Promise((resolve) => setTimeout(resolve, 0));
    await run.input("ls\n");
    await run.resize(100, 30);
    expect(socketRef!.sent.map((s) => JSON.parse(s))).toEqual([
      { type: "input", data: "ls\n" },
      { type: "resize", cols: 100, rows: 30 },
    ]);
    socketRef!.emit({ type: "exit", state: "succeeded", exit_code: 0 });
    expect((await pending).value).toEqual({ type: "exit", state: "succeeded", exit_code: 0 });
  });
});
