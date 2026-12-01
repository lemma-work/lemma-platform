import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LemmaClient } from "../client.js";
import type { GeneratedClientAdapter } from "../generated.js";
import { FunctionsNamespace } from "../namespaces/functions.js";
import { FunctionsService } from "../openapi_client/services/FunctionsService.js";
import type { FunctionRun } from "../types.js";
import { useFunctionRun, type UseFunctionRunResult } from "../react/index.js";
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
