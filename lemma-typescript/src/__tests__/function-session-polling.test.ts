import { act, createElement, StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LemmaClient } from "../client.js";
import type { GeneratedClientAdapter } from "../generated.js";
import { FunctionsNamespace } from "../namespaces/functions.js";
import { FunctionsService } from "../openapi_client/services/FunctionsService.js";
import type { FunctionRun } from "../types.js";
import {
  useFunctionRun,
  useFunctionSession,
  type UseFunctionRunResult,
  type UseFunctionSessionResult,
} from "../react/index.js";
import { functionRunPollDelay } from "../run-utils.js";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const roots: Root[] = [];

function functionRun(status: string, output: Record<string, unknown> | null = null): FunctionRun {
  return {
    id: "run-1",
    function_id: "fn-1",
    status,
    input_data: {},
    output_data: output,
    created_at: "2026-11-18T12:00:00.000Z",
  } as unknown as FunctionRun;
}

/** A client whose function runs are the SDK's own, over a stubbed service:
 *  the hook starts a run and waits on it through `runs.start` / `runs.wait`. */
function fakeClient(started: FunctionRun, read: () => FunctionRun) {
  const adapter = { request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter;
  const start = vi.spyOn(FunctionsService, "functionRun").mockResolvedValue(started as never);
  const get = vi.spyOn(FunctionsService, "functionRunGet").mockImplementation((async () => read()) as never);
  const client = {
    podId: "pod-1",
    withPod() {
      return this;
    },
    functions: new FunctionsNamespace(adapter, () => "pod-1"),
  } as unknown as LemmaClient;
  return { client, start, get };
}

async function mount(client: LemmaClient) {
  const hook = { current: null as UseFunctionRunResult | null };

  function Harness() {
    hook.current = useFunctionRun({ client, podId: "pod-1", functionName: "save" });
    return null;
  }

  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  roots.push(root);
  await act(async () => {
    root.render(createElement(Harness));
  });
  return hook;
}

afterEach(async () => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  while (roots.length > 0) {
    const root = roots.pop();
    if (!root) continue;
    await act(async () => root.unmount());
  }
  document.body.innerHTML = "";
});

describe("running a function from an app", () => {
  it("takes an API function's finished run as the answer, without reading it back", async () => {
    const finished = functionRun("COMPLETED", { saved: true });
    const { client, start, get } = fakeClient(finished, () => finished);
    const hook = await mount(client);

    await act(async () => {
      await hook.current?.start({ amount: 3 });
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });

    expect(start).toHaveBeenCalledTimes(1);
    expect(get).not.toHaveBeenCalled();
    expect(hook.current?.isFinished).toBe(true);
    expect(hook.current?.finalOutput).toEqual({ saved: true });
  });

  it("sees a JOB that finishes within a second without waiting out a two-second poll", async () => {
    vi.useFakeTimers();
    const finishesAt = Date.now() + 600;
    const { client } = fakeClient(functionRun("PENDING"), () =>
      Date.now() >= finishesAt ? functionRun("COMPLETED", { saved: true }) : functionRun("RUNNING"),
    );
    const hook = await mount(client);

    let started: Promise<unknown> | undefined;
    await act(async () => {
      started = hook.current?.start({ amount: 3 });
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(hook.current?.isFinished).toBe(false);

    // Finished at 600 ms; looked at again at 750 ms, not at 2000 ms.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(900);
      await started;
    });

    expect(hook.current?.isFinished).toBe(true);
    expect(hook.current?.finalOutput).toEqual({ saved: true });
  });
});

describe("starting runs from an app", () => {
  it("lets the latest start win: the first run's wait stops and never touches the state", async () => {
    vi.useFakeTimers();
    const runA = { ...functionRun("PENDING"), id: "run-a" } as FunctionRun;
    const runB = { ...functionRun("PENDING"), id: "run-b" } as FunctionRun;
    const adapter = { request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter;
    vi.spyOn(FunctionsService, "functionRun")
      .mockResolvedValueOnce(runA as never)
      .mockResolvedValueOnce(runB as never);
    const reads: string[] = [];
    vi.spyOn(FunctionsService, "functionRunGet").mockImplementation((async (_pod: string, _fn: string, id: string) => {
      reads.push(id);
      // A never finishes; B finishes on its first read.
      return id === "run-a"
        ? ({ ...functionRun("RUNNING"), id: "run-a" } as FunctionRun)
        : ({ ...functionRun("COMPLETED", { from: "b" }), id: "run-b" } as FunctionRun);
    }) as never);
    const client = {
      podId: "pod-1",
      withPod() {
        return this;
      },
      functions: new FunctionsNamespace(adapter, () => "pod-1"),
    } as unknown as LemmaClient;
    const hook = await mount(client);

    let first: Promise<unknown> | undefined;
    await act(async () => {
      first = hook.current?.start({ n: 1 });
      await vi.advanceTimersByTimeAsync(300);
    });
    await act(async () => {
      await hook.current?.start({ n: 2 });
    });
    const readsOfA = reads.filter((id) => id === "run-a").length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });

    // The first start settled with its run as last seen, unfinished.
    await expect(first).resolves.toMatchObject({ id: "run-a", status: "RUNNING" });
    expect(reads.filter((id) => id === "run-a").length).toBe(readsOfA);
    expect(hook.current?.isFinished).toBe(true);
    expect(hook.current?.finalOutput).toEqual({ from: "b" });
  });

  it("stops waiting when the component unmounts", async () => {
    vi.useFakeTimers();
    let reads = 0;
    const { client } = fakeClient(functionRun("PENDING"), () => {
      reads += 1;
      return functionRun("RUNNING");
    });
    const hook = await mount(client);

    let started: Promise<unknown> | undefined;
    await act(async () => {
      started = hook.current?.start({ amount: 3 });
      await vi.advanceTimersByTimeAsync(1000);
    });
    const root = roots.pop();
    await act(async () => root?.unmount());
    const readsAtUnmount = reads;
    await vi.advanceTimersByTimeAsync(30_000);

    await expect(started).resolves.toMatchObject({ status: "RUNNING" });
    expect(reads).toBe(readsAtUnmount);
  });
});

async function session({ strict = false } = {}) {
  vi.useFakeTimers();
  const server = { replyMs: 100, starts: "" };
  const finished = new Set<string>();
  const run = (id: string) => ({ ...functionRun(finished.has(id) ? "COMPLETED" : "RUNNING"), id });
  const answer = (id: string) =>
    new Promise((resolve) => { setTimeout(() => resolve(run(id)), server.replyMs); });
  const { client, start, get } = fakeClient(functionRun("PENDING"), () => functionRun("RUNNING"));
  start.mockImplementation((() => answer(server.starts)) as never);
  get.mockImplementation(((_pod: string, _name: string, id: string) => answer(id)) as never);

  const hook = { current: null as UseFunctionSessionResult | null };
  const Harness = ({ runId, autoPoll }: { runId: string | null; autoPoll: boolean }) => {
    hook.current = useFunctionSession({ client, functionName: "save", runId, autoPoll });
    return null;
  };
  const root = createRoot(document.createElement("div"));
  roots.push(root);
  return {
    server,
    get,
    start,
    now: () => hook.current!,
    finish: (id: string) => { finished.add(id); },
    show: (runId: string | null, { autoPoll = true } = {}) => act(async () => {
      const harness = createElement(Harness, { runId, autoPoll });
      root.render(strict ? createElement(StrictMode, null, harness) : harness);
    }),
    select: (runId: string | null) => act(async () => { hook.current!.setRunId(runId); }),
    begin: async (id: string) => {
      let ended: Promise<unknown> = Promise.resolve();
      await act(async () => {
        server.starts = id;
        ended = hook.current!.start().catch((error: unknown) => error);
      });
      return () => ended;
    },
    pass: async (ms: number) => {
      for (let at = 0; at < ms; at += 50) await act(async () => { await vi.advanceTimersByTimeAsync(50); });
    },
  };
}

describe("whether a run is being polled", () => {
  it("is still so when the last look at the run before is answered", async () => {
    const { server, now, finish, show, pass } = await session();
    server.replyMs = 1_000;
    await show("run-a");
    await pass(500);
    await show("run-b");
    await pass(600);
    expect(now()).toMatchObject({ runId: "run-b", isPolling: true });
    finish("run-b");
    await pass(10_000);
    expect(now()).toMatchObject({ runId: "run-b", status: "COMPLETED", isPolling: false });
  });

  it("is still so when the run before was between two looks", async () => {
    const { now, show, pass } = await session();
    await show("run-a");
    await pass(200);
    await show("run-b");
    await pass(50);
    expect(now()).toMatchObject({ runId: "run-b", isPolling: true });
  });

  it("is so under StrictMode, which begins twice", async () => {
    const { now, show, pass } = await session({ strict: true });
    await show("run-a");
    await pass(3_000);
    expect(now()).toMatchObject({ runId: "run-a", isPolling: true });
  });

  it("is still so when a started run takes over from the one on screen", async () => {
    const { now, finish, show, begin, pass } = await session();
    await show("run-a");
    await pass(200);
    await begin("run-b");
    await pass(200);
    expect(now()).toMatchObject({ runId: "run-b", isPolling: true });
    finish("run-b");
    await pass(10_000);
    expect(now()).toMatchObject({ runId: "run-b", status: "COMPLETED", isPolling: false });
  });

  it("is still so when a started run ends after another was put on screen", async () => {
    const { now, finish, show, select, begin, pass } = await session();
    await show(null);
    await begin("run-a");
    await pass(200);
    await select("run-b");
    finish("run-a");
    await pass(3_000);
    expect(now()).toMatchObject({ runId: "run-b", isPolling: true });
  });

  it("is over once no run is on screen", async () => {
    const { get, now, show, pass } = await session();
    await show("run-a");
    await pass(200);
    await show(null);
    await pass(200);
    expect(now().isPolling).toBe(false);
    get.mockClear();
    await pass(10_000);
    expect(get).not.toHaveBeenCalled();
  });

  it("is over when the start that took over is finished at once", async () => {
    const { now, finish, show, begin, pass } = await session();
    await show(null);
    await begin("run-a");
    await pass(200);
    expect(now().isPolling).toBe(true);
    finish("run-b");
    await begin("run-b");
    await pass(10_000);
    expect(now()).toMatchObject({ runId: "run-b", status: "COMPLETED", isPolling: false });
  });

  it("is over when the start that took over is refused", async () => {
    const { start, now, show, begin, pass } = await session();
    await show(null);
    await begin("run-a");
    await pass(200);
    start.mockRejectedValue(new Error("Refused"));
    await begin("run-b");
    await pass(10_000);
    expect(now().isPolling).toBe(false);
  });
});

describe("the run on screen", () => {
  it("is not said to be polled by a look nobody has answered, once it is taken off", async () => {
    const { server, now, show, pass } = await session();
    server.replyMs = 60_000;
    await show("run-a");
    await pass(200);
    expect(now().isPolling).toBe(true);
    await show(null);
    expect(now().isPolling).toBe(false);
  });

  it("is not said to be polled by a look nobody has answered, once polling is off", async () => {
    const { server, now, show, pass } = await session();
    server.replyMs = 60_000;
    await show("run-a");
    await pass(200);
    await show("run-a", { autoPoll: false });
    expect(now().isPolling).toBe(false);
  });

  it("is not said to be polled for a started run that is no longer it, which still ends", async () => {
    const { now, finish, show, select, begin, pass } = await session();
    await show(null, { autoPoll: false });
    const ended = await begin("run-a");
    await pass(200);
    expect(now().isPolling).toBe(true);
    await select("run-b");
    expect(now().isPolling).toBe(false);
    await select("run-a");
    expect(now().isPolling).toBe(true);
    await select("run-b");
    finish("run-a");
    await pass(5_000);
    await expect(ended()).resolves.toMatchObject({ id: "run-a", status: "COMPLETED" });
  });

  it("is not written over by a started run, though it was finished and seen before", async () => {
    const { now, finish, show, select, begin, pass } = await session();
    finish("run-b");
    await show("run-b");
    await pass(200);
    await begin("run-a");
    await pass(200);
    expect(now().run).toMatchObject({ id: "run-a" });
    await select("run-b");
    finish("run-a");
    await pass(5_000);
    expect(now()).toMatchObject({ runId: "run-b", status: "COMPLETED", run: { id: "run-b" } });
  });

  it("is none after a started run was taken off", async () => {
    const { now, show, select, begin, pass } = await session();
    await show(null);
    await begin("run-a");
    await pass(200);
    await select(null);
    await pass(5_000);
    expect(now()).toMatchObject({ runId: null, run: null, status: undefined });
  });

  it("is not written over by a late look at the one before, with polling off", async () => {
    const { server, now, show, pass } = await session();
    server.replyMs = 2_000;
    await show("run-a", { autoPoll: false });
    server.replyMs = 100;
    await show("run-b", { autoPoll: false });
    await pass(3_000);
    expect(now()).toMatchObject({ runId: "run-b", run: { id: "run-b" } });
  });

  it("is read again when a finished one is put back", async () => {
    const { now, finish, show, pass } = await session();
    finish("run-a");
    await show("run-a");
    await pass(200);
    await show(null);
    expect(now().run).toBeNull();
    await show("run-a");
    await pass(200);
    expect(now()).toMatchObject({ status: "COMPLETED", run: { id: "run-a" } });
  });
});

describe("functionRunPollDelay", () => {
  it("starts short and doubles up to the configured interval", () => {
    expect([0, 1, 2, 3, 4, 5].map((attempt) => functionRunPollDelay(attempt, 2000))).toEqual([
      250, 500, 1000, 2000, 2000, 2000,
    ]);
  });

  it("never waits longer than an interval shorter than the first step", () => {
    expect(functionRunPollDelay(0, 100)).toBe(100);
    expect(functionRunPollDelay(3, 100)).toBe(100);
  });
});
