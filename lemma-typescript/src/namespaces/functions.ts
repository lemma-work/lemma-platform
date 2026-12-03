import type { GeneratedClientAdapter } from "../generated.js";
import type { CreateFunctionRequest } from "../openapi_client/models/CreateFunctionRequest.js";
import type { ExecuteFunctionRequest } from "../openapi_client/models/ExecuteFunctionRequest.js";
import type { FunctionPermissionsReplaceRequest } from "../openapi_client/models/FunctionPermissionsReplaceRequest.js";
import type { UpdateFunctionRequest } from "../openapi_client/models/UpdateFunctionRequest.js";
import type { FunctionRevisionResponse } from "../openapi_client/models/FunctionRevisionResponse.js";
import type { FunctionRunResponse } from "../openapi_client/models/FunctionRunResponse.js";
import { FunctionsService } from "../openapi_client/services/FunctionsService.js";
import { ApiError, FunctionRunFailedError } from "../http.js";
import { functionRunPollDelay, isTerminalFunctionStatus, normalizeRunStatus, sleep } from "../run-utils.js";
import type { RunFunctionOptions, WaitFunctionRunOptions } from "../types.js";

/** Longest gap between reads of an unfinished run in `runs.wait`. */
const FUNCTION_RUN_MAX_POLL_MS = 5000;

const FAILED_STATUSES = new Set(["FAILED", "CANCELLED"]);

export class FunctionsNamespace {
  constructor(private readonly client: GeneratedClientAdapter, private readonly podId: () => string) {}

  list(options: { limit?: number; pageToken?: string } = {}) {
    return this.client.request(() => FunctionsService.functionList(this.podId(), options.limit ?? 100, options.pageToken));
  }
  create(payload: CreateFunctionRequest) {
    return this.client.request(() => FunctionsService.functionCreate(this.podId(), payload));
  }
  get(name: string) {
    return this.client.request(() => FunctionsService.functionGet(this.podId(), name));
  }
  update(name: string, payload: UpdateFunctionRequest) {
    return this.client.request(() => FunctionsService.functionUpdate(this.podId(), name, payload));
  }
  delete(name: string) {
    return this.client.request(() => FunctionsService.functionDelete(this.podId(), name));
  }

  /** Let a contact's conversation call this function, or stop it. It runs as its
   *  owner's runs do, held to its own grants, and is told the asking contact as
   *  `contact_id` in its input. */
  setContactsInvoke(name: string, enabled: boolean) {
    return this.client.request(() =>
      FunctionsService.functionContactsUpdate(this.podId(), name, { contacts_invoke: enabled }),
    );
  }

  /** Run a function and wait for its finished run — alias for
   *  `functions.runs.create`, matching the Python SDK's `functions.run`. */
  run(name: string, options: RunFunctionOptions = {}) {
    return this.runs.create(name, options);
  }

  readonly permissions = {
    get: (name: string) =>
      this.client.request(() => FunctionsService.functionPermissionsGet(this.podId(), name)),

    replace: (name: string, payload: FunctionPermissionsReplaceRequest) =>
      this.client.request(() => FunctionsService.functionPermissionsReplace(this.podId(), name, payload)),
  };

  readonly revisions = {
    /** One page of this function's built revisions, newest first. */
    list: (name: string, options?: { limit?: number; pageToken?: string | null }) =>
      this.client.request(() =>
        FunctionsService.functionRevisionList(
          this.podId(),
          name,
          options?.limit,
          options?.pageToken,
        ),
      ),

    /** Every revision, newest first, paged to exhaustion. See `apps.allReleases`. */
    listAll: async (name: string, pageSize = 200) => {
      const items: FunctionRevisionResponse[] = [];
      let pageToken: string | null | undefined;
      const seen = new Set<string>();
      for (;;) {
        const page = await this.revisions.list(name, { limit: pageSize, pageToken });
        items.push(...(page.items ?? []));
        pageToken = page.next_page_token;
        if (typeof pageToken !== "string" || !pageToken) return items;
        if (seen.has(pageToken)) {
          throw new Error(`Revision pages for function "${name}" repeated page token "${pageToken}"; stopping.`);
        }
        seen.add(pageToken);
      }
    },

    /** One revision, with its source and the schemas its code implements. */
    get: (name: string, revisionRef: string) =>
      this.client.request(() => FunctionsService.functionRevisionGet(this.podId(), name, revisionRef)),

    /**
     * Make an existing revision live. Its schemas are restored with it, since
     * they are the contract its code implements; the response reports whether
     * that contract differs from the one that was live.
     */
    promote: (name: string, revisionRef: string) =>
      this.client.request(() => FunctionsService.functionRevisionPromote(this.podId(), name, revisionRef)),
  };

  /** Queue a run (`wait: false`) and return it as the server answered. */
  private async queue(name: string, options: RunFunctionOptions): Promise<FunctionRunResponse> {
    const payload: ExecuteFunctionRequest = {
      input_data: options.input as ExecuteFunctionRequest["input_data"],
      // Runs a specific built revision instead of the live one. Requires
      // function.update -- running a superseded build is an authoring
      // action, not an execution one.
      revision: options.revision,
      run_at: runAt(options.at),
    };
    try {
      return await this.client.request(() =>
        FunctionsService.functionRun(this.podId(), name, { ...payload, wait: false }),
      );
    } catch (error) {
      // A server from before `wait` refuses the field (its request model
      // forbids extras); it runs the function within the request instead.
      if (!(error instanceof ApiError) || error.statusCode !== 422 || !mentionsWait(error)) throw error;
      return this.client.request(() => FunctionsService.functionRun(this.podId(), name, payload));
    }
  }

  readonly runs = {
    /**
     * Run a function and wait for its finished run. The run is queued and read
     * back rather than held open in one request, which a proxy in front of the
     * API cuts while the run goes on. Waits for every run, a JOB's included,
     * up to `timeoutMs` (default: no limit). Throws `FunctionRunFailedError`
     * -- carrying the run, its error and its logs -- when it finished FAILED or
     * CANCELLED.
     */
    create: async (name: string, options: RunFunctionOptions = {}): Promise<FunctionRunResponse> => {
      if (options.at !== undefined) throw new Error("`at` starts a run later: use runs.start, then runs.wait");
      const started = await this.queue(name, options);
      const status = normalizeRunStatus(started.status);
      if (isTerminalFunctionStatus(status)) {
        if (status && FAILED_STATUSES.has(status)) throw new FunctionRunFailedError(started);
        return started;
      }
      return this.runs.wait(name, started.id, { timeoutMs: options.timeoutMs, signal: options.signal });
    },

    /** Queue a run and return at once, still pending -- for a run that may
     *  outlast the caller's connection. Follow it with `runs.wait`. With
     *  `at`, it starts then, once. */
    start: (name: string, options: RunFunctionOptions = {}) => this.queue(name, options),

    /** Cancel a run that has not finished -- a delayed one before its time
     *  never starts. Your own run takes `function.execute`; anybody else's
     *  `function.update`. A finished run is refused (409). */
    cancel: (name: string, runId: string) =>
      this.client.request(() => FunctionsService.functionRunCancel(this.podId(), name, runId)),

    /**
     * Read a run back until it finishes, and return it. Throws
     * `FunctionRunFailedError` when it finished FAILED or CANCELLED, and an
     * `Error` named `TimeoutError` when `timeoutMs` passes
     * first (the run goes on).
     */
    wait: async (name: string, runId: string, options: WaitFunctionRunOptions = {}): Promise<FunctionRunResponse> => {
      const startedAt = Date.now();
      for (let attempt = 0; ; attempt++) {
        options.signal?.throwIfAborted();
        const run = await this.runs.get(name, runId);
        // Aborted while the read was in flight: its answer is no longer wanted.
        options.signal?.throwIfAborted();
        options.onRun?.(run);
        const status = normalizeRunStatus(run.status);
        if (isTerminalFunctionStatus(status)) {
          if (status && FAILED_STATUSES.has(status)) throw new FunctionRunFailedError(run);
          return run;
        }
        let delay = functionRunPollDelay(attempt, options.maxPollIntervalMs ?? FUNCTION_RUN_MAX_POLL_MS);
        if (options.timeoutMs !== undefined) {
          const remaining = options.timeoutMs - (Date.now() - startedAt);
          if (remaining <= 0) {
            const timedOut = new Error(`Function run ${runId} did not finish within ${options.timeoutMs}ms`);
            timedOut.name = "TimeoutError";
            throw timedOut;
          }
          delay = Math.min(delay, remaining);
        }
        await sleep(delay, options.signal);
      }
    },

    list: (name: string, params: { limit?: number; pageToken?: string } = {}) =>
      this.client.request(() => FunctionsService.functionRunList(this.podId(), name, params.limit ?? 100, params.pageToken)),
    get: (name: string, runId: string) =>
      this.client.request(() => FunctionsService.functionRunGet(this.podId(), name, runId)),
  };
}

function mentionsWait(error: ApiError): boolean {
  return `${error.message} ${JSON.stringify(error.details ?? null)}`.includes("wait");
}

/** `at` as the API reads it: an ISO 8601 instant, or undefined to start now. */
export function runAt(at: Date | string | number | undefined): string | undefined {
  if (at === undefined) return undefined;
  if (typeof at === "number") return new Date(Date.now() + at).toISOString();
  if (typeof at === "string") return at;
  return at.toISOString();
}
