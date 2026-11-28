import type { GeneratedClientAdapter } from "../generated.js";
import type { CreateFunctionRequest } from "../openapi_client/models/CreateFunctionRequest.js";
import type { ExecuteFunctionRequest } from "../openapi_client/models/ExecuteFunctionRequest.js";
import type { FunctionPermissionsReplaceRequest } from "../openapi_client/models/FunctionPermissionsReplaceRequest.js";
import type { UpdateFunctionRequest } from "../openapi_client/models/UpdateFunctionRequest.js";
import type { FunctionRevisionResponse } from "../openapi_client/models/FunctionRevisionResponse.js";
import type { FunctionRunResponse } from "../openapi_client/models/FunctionRunResponse.js";
import { FunctionsService } from "../openapi_client/services/FunctionsService.js";
import { FunctionRunFailedError } from "../http.js";
import { functionRunPollDelay, isTerminalFunctionStatus, normalizeRunStatus, sleep } from "../run-utils.js";
import type { RunFunctionOptions, WaitFunctionRunOptions } from "../types.js";

/**
 * How long a synchronous run is given before the call gives up: the server's
 * default time to start an API function plus its time to run one, and a margin
 * for the round trip. The client's ordinary 30 s timeout dropped any run past
 * it while the run went on. A run that may take longer belongs on
 * `runs.start` + `runs.wait`, which hold no request open.
 */
export const FUNCTION_SYNC_RUN_TIMEOUT_MS = (120 + 120 + 15) * 1000;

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

  /** Run a function — convenience alias for `functions.runs.create`, matching the
   *  Python SDK's `functions.run(name, input)` and the unified `.run` verb. */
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

  private execute(name: string, options: RunFunctionOptions, wait: boolean, timeoutMs?: number) {
    return this.client.request(() => {
      const payload: ExecuteFunctionRequest & { wait?: boolean } = {
        input_data: options.input as ExecuteFunctionRequest["input_data"],
        // Runs a specific built revision instead of the live one. Requires
        // function.update -- running a superseded build is an authoring
        // action, not an execution one.
        revision: options.revision,
        // Sent only when it changes something, so an older server that does
        // not know the field still accepts the body.
        ...(wait ? {} : { wait: false }),
      };
      return FunctionsService.functionRun(this.podId(), name, payload);
    }, timeoutMs === undefined ? {} : { timeoutMs });
  }

  readonly runs = {
    /** Run and wait for the result in one request. An API function's run comes
     *  back finished; a JOB's comes back queued. The request may stay open as
     *  long as the run can take (`timeoutMs`, default
     *  {@link FUNCTION_SYNC_RUN_TIMEOUT_MS}). */
    create: (name: string, options: RunFunctionOptions = {}) =>
      this.execute(name, options, true, options.timeoutMs ?? FUNCTION_SYNC_RUN_TIMEOUT_MS),

    /** Queue a run and return at once, still pending -- for a run that may
     *  outlast the caller's connection. Follow it with `runs.wait`. */
    start: (name: string, options: RunFunctionOptions = {}) =>
      this.execute(name, options, false, options.timeoutMs),

    /**
     * Read a run back until it finishes, and return it. Throws
     * `FunctionRunFailedError` when it finished FAILED or CANCELLED, and an
     * `Error` named `TimeoutError` when `timeoutMs` passes
     * first (the run goes on).
     */
    wait: async (name: string, runId: string, options: WaitFunctionRunOptions = {}): Promise<FunctionRunResponse> => {
      const startedAt = Date.now();
      for (let attempt = 0; ; attempt++) {
        const run = await this.runs.get(name, runId);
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
