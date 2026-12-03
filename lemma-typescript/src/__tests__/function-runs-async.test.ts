import { afterEach, describe, expect, it, vi } from "vitest";
import type { GeneratedClientAdapter } from "../generated.js";
import { ApiError, FunctionRunFailedError } from "../http.js";
import { FunctionsNamespace } from "../namespaces/functions.js";
import { FunctionsService } from "../openapi_client/services/FunctionsService.js";

/**
 * A browser call to a function used to be dropped at the client's 30 s request
 * timeout -- or a proxy's limit -- while the run went on. A run is now queued
 * and read back until it finishes, so no request is held open for the run.
 */

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

function recordingAdapter() {
  const adapter = { request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter;
  return { adapter };
}

const run = (status: string, extra: Record<string, unknown> = {}) =>
  ({ id: "run-1", status, function_id: "fn", ...extra }) as never;

describe("function runs", () => {
  it("create queues the run and reads it back rather than holding one request open", async () => {
    const { adapter } = recordingAdapter();
    const spy = vi.spyOn(FunctionsService, "functionRun").mockResolvedValue(run("PENDING") as never);
    const reads = [run("RUNNING"), run("COMPLETED", { output_data: { ok: true } })];
    vi.spyOn(FunctionsService, "functionRunGet").mockImplementation((() =>
      Promise.resolve(reads.shift())) as never);
    vi.useFakeTimers();

    const finished = new FunctionsNamespace(adapter, () => "pod1").runs.create("sync", { input: { a: 1 } });
    await vi.runAllTimersAsync();

    await expect(finished).resolves.toMatchObject({ status: "COMPLETED", output_data: { ok: true } });
    expect(spy.mock.calls[0][2]).toMatchObject({ input_data: { a: 1 }, wait: false });
  });

  it("run throws a failed run with its error and logs", async () => {
    const { adapter } = recordingAdapter();
    vi.spyOn(FunctionsService, "functionRun").mockResolvedValue(run("PENDING") as never);
    vi.spyOn(FunctionsService, "functionRunGet").mockResolvedValue(
      run("FAILED", { error: "ValueError: bad", logs: "step 1" }) as never,
    );

    const failure = await new FunctionsNamespace(adapter, () => "pod1")
      .run("sync", { input: {} })
      .catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(FunctionRunFailedError);
    expect((failure as FunctionRunFailedError).logs).toBe("step 1");
  });

  it("create asks a server from before `wait` again without it", async () => {
    const { adapter } = recordingAdapter();
    const spy = vi
      .spyOn(FunctionsService, "functionRun")
      .mockRejectedValueOnce(new ApiError(422, "Validation error", undefined, [{ loc: ["body", "wait"] }]))
      .mockResolvedValueOnce(run("COMPLETED") as never);

    const finished = await new FunctionsNamespace(adapter, () => "pod1").runs.create("sync", { input: {} });

    expect(finished).toMatchObject({ status: "COMPLETED" });
    expect(spy.mock.calls[0][2]).toHaveProperty("wait", false);
    expect(spy.mock.calls[1][2]).not.toHaveProperty("wait");
  });

  it("start asks the server not to wait", async () => {
    const { adapter } = recordingAdapter();
    const spy = vi.spyOn(FunctionsService, "functionRun").mockResolvedValue(run("PENDING") as never);

    const started = await new FunctionsNamespace(adapter, () => "pod1").runs.start("slow", { input: {} });

    expect(started).toMatchObject({ status: "PENDING" });
    expect(spy.mock.calls[0][2]).toMatchObject({ wait: false });
  });

  it("start with `at` sends run_at as an instant, from a Date, a string or ms from now", async () => {
    const { adapter } = recordingAdapter();
    const spy = vi.spyOn(FunctionsService, "functionRun").mockResolvedValue(run("PENDING") as never);
    const functions = new FunctionsNamespace(adapter, () => "pod1");

    await functions.runs.start("digest", { at: new Date("2026-12-04T09:00:00Z") });
    await functions.runs.start("digest", { at: "2026-12-04T10:00:00+01:00" });
    const before = Date.now();
    await functions.runs.start("digest", { at: 60_000 });

    expect(spy.mock.calls[0][2]).toMatchObject({ run_at: "2026-12-04T09:00:00.000Z", wait: false });
    expect(spy.mock.calls[1][2]).toMatchObject({ run_at: "2026-12-04T10:00:00+01:00" });
    const later = Date.parse(String((spy.mock.calls[2][2] as { run_at: string }).run_at));
    expect(later - before).toBeGreaterThanOrEqual(60_000);
    expect(later - before).toBeLessThan(65_000);
  });

  it("create refuses `at`, which never waits", async () => {
    const { adapter } = recordingAdapter();
    const spy = vi.spyOn(FunctionsService, "functionRun");

    await expect(
      new FunctionsNamespace(adapter, () => "pod1").runs.create("digest", { at: 60_000 }),
    ).rejects.toThrow(/runs.start/);
    expect(spy).not.toHaveBeenCalled();
  });

  it("cancel posts to the run's cancel route", async () => {
    const { adapter } = recordingAdapter();
    const spy = vi.spyOn(FunctionsService, "functionRunCancel").mockResolvedValue(run("CANCELLED") as never);

    const cancelled = await new FunctionsNamespace(adapter, () => "pod1").runs.cancel("digest", "run-1");

    expect(cancelled).toMatchObject({ status: "CANCELLED" });
    expect(spy).toHaveBeenCalledWith("pod1", "digest", "run-1");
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
