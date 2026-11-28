import { afterEach, describe, expect, it, vi } from "vitest";
import type { GeneratedClientAdapter } from "../generated.js";
import { FunctionRunFailedError } from "../http.js";
import { FUNCTION_SYNC_RUN_TIMEOUT_MS, FunctionsNamespace } from "../namespaces/functions.js";
import { FunctionsService } from "../openapi_client/services/FunctionsService.js";

/**
 * A browser call to a function used to be dropped at the client's 30 s request
 * timeout while the run went on. A run can now be started without waiting and
 * waited on by reading it back, and a waiting call is given as long as the
 * run can take.
 */

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

function recordingAdapter() {
  const timeouts: Array<number | undefined> = [];
  const adapter = {
    request: (op: () => unknown, options: { timeoutMs?: number } = {}) => {
      timeouts.push(options.timeoutMs);
      return op();
    },
  } as unknown as GeneratedClientAdapter;
  return { adapter, timeouts };
}

const run = (status: string, extra: Record<string, unknown> = {}) =>
  ({ id: "run-1", status, function_id: "fn", ...extra }) as never;

describe("function runs", () => {
  it("create waits as long as an API function may take, not 30 s", async () => {
    const { adapter, timeouts } = recordingAdapter();
    const spy = vi.spyOn(FunctionsService, "functionRun").mockResolvedValue(run("COMPLETED") as never);

    await new FunctionsNamespace(adapter, () => "pod1").runs.create("sync", { input: { a: 1 } });

    expect(timeouts).toEqual([FUNCTION_SYNC_RUN_TIMEOUT_MS]);
    expect(FUNCTION_SYNC_RUN_TIMEOUT_MS).toBeGreaterThan(30_000);
    expect(spy.mock.calls[0][2]).not.toHaveProperty("wait");
  });

  it("start asks the server not to wait", async () => {
    const { adapter } = recordingAdapter();
    const spy = vi.spyOn(FunctionsService, "functionRun").mockResolvedValue(run("PENDING") as never);

    const started = await new FunctionsNamespace(adapter, () => "pod1").runs.start("slow", { input: {} });

    expect(started).toMatchObject({ status: "PENDING" });
    expect(spy.mock.calls[0][2]).toMatchObject({ wait: false });
  });

  it("wait reads the run back until it finishes", async () => {
    const { adapter } = recordingAdapter();
    const reads = [run("PENDING"), run("RUNNING"), run("COMPLETED", { output_data: { ok: true } })];
    vi.spyOn(FunctionsService, "functionRunGet").mockImplementation((() =>
      Promise.resolve(reads.shift())) as never);
    const seen: string[] = [];

    const finished = await new FunctionsNamespace(adapter, () => "pod1").runs.wait("slow", "run-1", {
      maxPollIntervalMs: 1,
      onRun: (r) => seen.push(String(r.status)),
    });

    expect(finished).toMatchObject({ status: "COMPLETED" });
    expect(seen).toEqual(["PENDING", "RUNNING", "COMPLETED"]);
  });

  it("wait throws the failed run with its logs", async () => {
    const { adapter } = recordingAdapter();
    vi.spyOn(FunctionsService, "functionRunGet").mockResolvedValue(
      run("FAILED", { error: "ValueError: bad", logs: "step 1" }) as never,
    );

    const failure = await new FunctionsNamespace(adapter, () => "pod1").runs
      .wait("slow", "run-1")
      .catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(FunctionRunFailedError);
    expect((failure as FunctionRunFailedError).logs).toBe("step 1");
    expect((failure as FunctionRunFailedError).error).toBe("ValueError: bad");
  });

  it("wait gives up after its timeout", async () => {
    const { adapter } = recordingAdapter();
    vi.spyOn(FunctionsService, "functionRunGet").mockResolvedValue(run("RUNNING") as never);

    await expect(
      new FunctionsNamespace(adapter, () => "pod1").runs.wait("slow", "run-1", {
        timeoutMs: 5,
        maxPollIntervalMs: 1,
      }),
    ).rejects.toThrow(/did not finish within 5ms/);
  });
});
