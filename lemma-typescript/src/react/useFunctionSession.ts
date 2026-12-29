import { useCallback, useEffect, useRef, useState } from "react";
import type { LemmaClient } from "../client.js";
import { FunctionRunFailedError } from "../http.js";
import { refreshFailureKind } from "../reachability.js";
import {
  functionRunPollDelay,
  isTerminalFunctionStatus,
  normalizeRunStatus,
  sleep,
  unansweredWait,
} from "../run-utils.js";
import type { FunctionRun, FunctionRunSummary } from "../types.js";
import { useSameClient } from "./same-client.js";
import { normalizeError, resolvePodClient, resolvePodId } from "./utils.js";

export interface UseFunctionSessionOptions {
  client: LemmaClient;
  podId?: string;
  functionName?: string;
  runId?: string | null;
  autoPoll?: boolean;
  /** Longest wait between looks at an unfinished run. The first look comes
   *  sooner and the wait doubles up to this. */
  pollIntervalMs?: number;
  onRun?: (run: FunctionRun) => void;
  onError?: (error: unknown) => void;
}

export interface UseFunctionSessionResult {
  runId: string | null;
  run: FunctionRun | null;
  status?: string;
  isPolling: boolean;
  error: Error | null;
  setRunId: (runId: string | null) => void;
  /**
   * Start a run and wait for it, updating the state as it goes. The latest
   * start wins: a second start stops the first one's wait, and unmounting
   * stops it too. A start cut short that way resolves with its run as last
   * seen (unfinished) and no longer touches the state.
   */
  start: (options?: {
    functionName?: string;
    input?: Record<string, unknown>;
    connect?: boolean;
    /**
     * Run a specific built revision instead of the live one -- a revision
     * number ("r12") or a hash prefix. Requires `function.update`.
     */
    revision?: string;
  }) => Promise<FunctionRun>;
  refresh: (runId?: string | null) => Promise<FunctionRun | null>;
  listHistory: (options?: {
    functionName?: string;
    limit?: number;
    pageToken?: string;
  }) => Promise<FunctionRunSummary[]>;
}

function resolveFunctionName(base?: string, override?: string): string {
  const resolved = override ?? base;
  if (!resolved) {
    throw new Error("functionName is required.");
  }
  return resolved;
}

export function useFunctionSession({
  client,
  podId,
  functionName,
  runId: externalRunId = null,
  autoPoll = true,
  pollIntervalMs = 2000,
  onRun,
  onError,
}: UseFunctionSessionOptions): UseFunctionSessionResult {
  const clientRef = useSameClient(client);
  const [runId, setRunIdState] = useState<string | null>(externalRunId);
  const [run, setRun] = useState<FunctionRun | null>(null);
  const [status, setStatus] = useState<string | undefined>(undefined);
  const [isPolling, setIsPolling] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const onRunRef = useRef(onRun);
  const onErrorRef = useRef(onError);
  // The id of a run already held in its final state, which nothing needs to
  // fetch again.
  const finishedRunIdRef = useRef<string | null>(null);
  // The id of a run `start` is waiting on itself; the effects leave it alone
  // rather than read it a second time.
  const waitingRunIdRef = useRef<string | null>(null);
  // The latest `start`'s wait. A second `start` aborts the first one's, and
  // so does unmounting: only the latest start's run reaches the state.
  const startControllerRef = useRef<AbortController | null>(null);
  // The poll loop or `start` that `isPolling` speaks for: the latest to begin.
  // One that was called off can end after the next has begun, and its end is
  // not the end of the polling.
  const pollerRef = useRef<AbortSignal | null>(null);
  /** The error shown for a read the server did not answer, until it does. */
  const unansweredRef = useRef<Error | null>(null);

  useEffect(() => { onRunRef.current = onRun; }, [onRun]);
  useEffect(() => () => {
    startControllerRef.current?.abort();
    startControllerRef.current = null;
  }, []);
  useEffect(() => { onErrorRef.current = onError; }, [onError]);

  const beginPolling = useCallback((poller: AbortSignal) => {
    pollerRef.current = poller;
    setIsPolling(true);
  }, []);
  const endPolling = useCallback((poller: AbortSignal) => {
    if (pollerRef.current !== poller) return;
    pollerRef.current = null;
    setIsPolling(false);
  }, []);

  const setRunId = useCallback((nextRunId: string | null) => {
    setRunIdState(nextRunId);
    if (!nextRunId) {
      setRun(null);
      setStatus(undefined);
    }
  }, []);

  useEffect(() => {
    setRunIdState((current) => current === externalRunId ? current : externalRunId);
    if (!externalRunId) {
      setRun(null);
      setStatus(undefined);
    }
  }, [externalRunId]);

  /** Reads the run. `unanswered` is the server not having said anything about
   *  it, as against refusing, and `tell` whether that is news: a refusal
   *  always is. What comes back once `signal` is aborted is not the state of
   *  the run being followed, and is dropped. */
  const look = useCallback(async (
    id: string,
    { tell = true, signal }: { tell?: boolean; signal?: AbortSignal } = {},
  ): Promise<{ run: FunctionRun | null; unanswered: { error: unknown } | null }> => {
    let read = false;
    try {
      const scopedClient = resolvePodClient(clientRef.current, resolvePodId(clientRef.current, podId));
      const name = resolveFunctionName(functionName);
      const nextRun = await scopedClient.functions.runs.get(name, id);
      if (signal?.aborted) return { run: null, unanswered: null };
      read = true;

      setRun(nextRun);
      const nextStatus = normalizeRunStatus(nextRun.status);
      if (isTerminalFunctionStatus(nextStatus)) {
        finishedRunIdRef.current = id;
      }
      setStatus(nextStatus);
      onRunRef.current?.(nextRun);

      return { run: nextRun, unanswered: null };
    } catch (refreshError) {
      if (signal?.aborted) return { run: null, unanswered: null };
      // Once the run has been read, what failed is the caller's own `onRun`.
      const unanswered = !read && refreshFailureKind(refreshError) === "unreachable" ? { error: refreshError } : null;
      if (tell || !unanswered) {
        const normalized = normalizeError(refreshError, "Failed to fetch function run.");
        if (unanswered) unansweredRef.current = normalized;
        setError(normalized);
        onErrorRef.current?.(refreshError);
      }
      return { run: null, unanswered };
    }
  }, [clientRef, functionName, podId]);

  const refresh = useCallback(async (explicitRunId?: string | null): Promise<FunctionRun | null> => {
    const id = explicitRunId ?? runId;
    return id ? (await look(id)).run : null;
  }, [look, runId]);

  const listHistory = useCallback(async (options: {
    functionName?: string;
    limit?: number;
    pageToken?: string;
  } = {}): Promise<FunctionRunSummary[]> => {
    try {
      const scopedClient = resolvePodClient(clientRef.current, resolvePodId(clientRef.current, podId));
      const name = resolveFunctionName(functionName, options.functionName);
      const response = await scopedClient.functions.runs.list(name, {
        limit: options.limit,
        pageToken: options.pageToken,
      });

      return response.items ?? [];
    } catch (listError) {
      const normalized = normalizeError(listError, "Failed to list function runs.");
      setError(normalized);
      onErrorRef.current?.(listError);
      return [];
    }
  }, [clientRef, functionName, podId]);

  const start = useCallback(async (options: {
    functionName?: string;
    input?: Record<string, unknown>;
    connect?: boolean;
    revision?: string;
  } = {}): Promise<FunctionRun> => {
    startControllerRef.current?.abort();
    const controller = new AbortController();
    startControllerRef.current = controller;
    const current = () => !controller.signal.aborted;

    setError(null);

    const scopedClient = resolvePodClient(clientRef.current, resolvePodId(clientRef.current, podId));
    const name = resolveFunctionName(functionName, options.functionName);

    // Queued, not run inside this request: a run longer than the client's
    // request timeout used to be dropped by the browser while it went on.
    const created = await scopedClient.functions.runs.start(name, {
      input: options.input,
      revision: options.revision,
    });
    let latest: FunctionRun = created;

    const observe = (next: FunctionRun) => {
      latest = next;
      // A later start, or unmounting, took over: this run no longer owns the
      // state, and writing it would mix two runs together.
      if (!current()) return;
      const nextStatus = normalizeRunStatus(next.status);
      if (isTerminalFunctionStatus(nextStatus)) {
        finishedRunIdRef.current = next.id;
      }
      setRun(next);
      setStatus(nextStatus);
      onRunRef.current?.(next);
    };

    if (!current()) return created;
    if (options.connect === false || isTerminalFunctionStatus(created.status)) {
      setRunIdState(created.id);
      observe(created);
      return created;
    }

    waitingRunIdRef.current = created.id;
    setRunIdState(created.id);
    observe(created);
    beginPolling(controller.signal);
    try {
      return await scopedClient.functions.runs.wait(name, created.id, {
        maxPollIntervalMs: pollIntervalMs,
        onRun: observe,
        signal: controller.signal,
      });
    } catch (waitError) {
      // A failed run is still the run the caller asked for, as it was when
      // this answered with the run itself.
      if (waitError instanceof FunctionRunFailedError) {
        return waitError.run as FunctionRun;
      }
      // Superseded or unmounted: not an error, and nothing left to report it
      // to. The caller gets the run as it was last seen, unfinished.
      if (!current()) {
        return latest;
      }
      const normalized = normalizeError(waitError, "Failed while waiting for function run.");
      setError(normalized);
      onErrorRef.current?.(waitError);
      throw waitError;
    } finally {
      if (waitingRunIdRef.current === created.id) {
        waitingRunIdRef.current = null;
      }
      endPolling(controller.signal);
      if (startControllerRef.current === controller) {
        startControllerRef.current = null;
      }
    }
  }, [beginPolling, clientRef, endPolling, functionName, podId, pollIntervalMs]);

  useEffect(() => {
    // With polling on, the poll's first look is this fetch; doing both read
    // the same run twice at once.
    if (!runId || autoPoll || finishedRunIdRef.current === runId || waitingRunIdRef.current === runId) {
      return;
    }

    const controller = new AbortController();
    let cancelled = false;
    (async () => {
      try {
        await refresh(runId);
      } catch {
        if (!cancelled) {
          // refresh handles errors internally
        }
      }
    })();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [autoPoll, refresh, runId]);

  useEffect(() => {
    if (!autoPoll || !runId || finishedRunIdRef.current === runId || waitingRunIdRef.current === runId) {
      return;
    }

    let active = true;
    const abortController = new AbortController();

    const loop = async () => {
      beginPolling(abortController.signal);
      let attempt = 0;
      let failures = 0;

      while (active) {
        const { run: latest, unanswered } = await look(runId, { tell: failures === 0, signal: abortController.signal });
        if (!latest && !unanswered) break;
        if (latest && failures > 0) {
          setError((shown) => (shown === unansweredRef.current ? null : shown));
          failures = 0;
        }
        const latestStatus = normalizeRunStatus(latest?.status);

        if (latestStatus && isTerminalFunctionStatus(latestStatus)) {
          break;
        }

        try {
          if (!unanswered) {
            await sleep(functionRunPollDelay(attempt, pollIntervalMs), abortController.signal);
            attempt += 1;
          } else {
            // The server could not be asked. The run goes on without it.
            const wait = unansweredWait(unanswered.error, failures);
            failures += 1;
            await sleep(wait, abortController.signal);
          }
        } catch (sleepError) {
          if (sleepError instanceof Error && sleepError.name === "AbortError") {
            break;
          }
          throw sleepError;
        }
      }
    };

    void loop().catch((pollError) => {
      const normalized = normalizeError(pollError, "Failed while polling function run.");
      setError(normalized);
      onErrorRef.current?.(pollError);
    }).finally(() => { endPolling(abortController.signal); });

    return () => {
      active = false;
      abortController.abort();
    };
  }, [autoPoll, beginPolling, endPolling, look, pollIntervalMs, runId]);

  return {
    runId,
    run,
    status,
    isPolling,
    error,
    setRunId,
    start,
    refresh,
    listHistory,
  };
}
