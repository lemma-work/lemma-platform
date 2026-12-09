import type { GeneratedClientAdapter } from "../generated.js";
import type { HttpClient } from "../http.js";
import type { WorkflowCreateRequest } from "../openapi_client/models/WorkflowCreateRequest.js";
import type { WorkflowGraphUpdateRequest } from "../openapi_client/models/WorkflowGraphUpdateRequest.js";
import type { WorkflowRunFormSubmitRequest } from "../openapi_client/models/WorkflowRunFormSubmitRequest.js";
import type { WorkflowRunResponse } from "../openapi_client/models/WorkflowRunResponse.js";
import type { WorkflowRunStatus } from "../openapi_client/models/WorkflowRunStatus.js";
import type { WorkflowUpdateRequest } from "../openapi_client/models/WorkflowUpdateRequest.js";
import { WorkflowsService } from "../openapi_client/services/WorkflowsService.js";
import { parseSSEJson, readSSE } from "../streams.js";

/**
 * One frame of a run's stream: the whole run and whether it has finished, or
 * the server saying its read broke off (`error`, with a message).
 */
export type WorkflowRunStreamFrame =
  | { type: "run" | "completed"; data: WorkflowRunResponse }
  | { type: "error"; data: string };

/**
 * A run's stream ended before the run did: the server's read broke off, or the
 * connection closed without a `completed` frame. The run itself goes on;
 * watching again picks it up from how it stands then.
 */
export class WorkflowRunStreamInterruptedError extends Error {
  override name = "WorkflowRunStreamInterruptedError";
  constructor(
    message: string,
    /** The last state the stream delivered, if any. */
    readonly lastRun?: WorkflowRunResponse,
  ) {
    super(message);
  }
}

export class WorkflowsNamespace {
  constructor(
    private readonly client: GeneratedClientAdapter,
    private readonly http: HttpClient,
    private readonly podId: () => string,
  ) {}

  list(options: { limit?: number; pageToken?: string } = {}) {
    return this.client.request(() => WorkflowsService.workflowList(this.podId(), options.limit ?? 100, options.pageToken));
  }

  create(payload: WorkflowCreateRequest) {
    return this.client.request(() => WorkflowsService.workflowCreate(this.podId(), payload));
  }

  get(workflowName: string) {
    return this.client.request(() => WorkflowsService.workflowGet(this.podId(), workflowName));
  }

  update(workflowName: string, payload: WorkflowUpdateRequest) {
    return this.client.request(() => WorkflowsService.workflowUpdate(this.podId(), workflowName, payload));
  }

  delete(workflowName: string) {
    return this.client.request(() => WorkflowsService.workflowDelete(this.podId(), workflowName));
  }

  visualize(workflowName: string) {
    return this.client.request(() => WorkflowsService.workflowVisualize(this.podId(), workflowName));
  }

  readonly graph = {
    update: (workflowName: string, graph: WorkflowGraphUpdateRequest) =>
      this.client.request(() => WorkflowsService.workflowGraphUpdate(this.podId(), workflowName, graph)),
  };

  readonly runs = {
    /**
     * Create a run. A run takes no free-form input: when the workflow starts
     * with a form, the returned run is WAITING with `active_wait` describing
     * the form to render and submit via `runs.submitForm`. `about` names the
     * one record the run is about: it is read as you (404 when you cannot)
     * and becomes `start.payload`, as a table trigger's change would.
     */
    create: (
      workflowName: string,
      options: { about?: { table: string; recordId: string }; idempotencyKey?: string } = {},
    ) =>
      this.client.request(() =>
        WorkflowsService.workflowRunCreate(
          this.podId(),
          workflowName,
          options.idempotencyKey,
          options.about
            ? { about: { table: options.about.table, record_id: options.about.recordId } }
            : undefined,
        ),
      ),

    list: (workflowName: string, options: { limit?: number; pageToken?: string } = {}) =>
      this.client.request(() =>
        WorkflowsService.workflowRunList(this.podId(), workflowName, options.limit ?? 100, options.pageToken),
      ),

    /**
     * Runs across every workflow in the pod, newest first. Filter by
     * `status` (any of) and `workflowId`. Each run carries its `title` and,
     * while it has one, its active wait as `waiting_on`.
     */
    listInPod: (
      options: { status?: WorkflowRunStatus[]; workflowId?: string; limit?: number; pageToken?: string } = {},
    ) =>
      this.client.request(() =>
        WorkflowsService.workflowRunListForPod(
          this.podId(),
          options.limit ?? 50,
          options.status,
          options.workflowId,
          options.pageToken,
        ),
      ),

    waitingAssignedToMe: (options: { limit?: number; pageToken?: string } = {}) =>
      this.client.request(() =>
        WorkflowsService.workflowRunWaitingAssignedToMe(this.podId(), options.limit ?? 100, options.pageToken),
      ),

    get: (runId: string, podId = this.podId()) =>
      this.client.request(() => WorkflowsService.workflowRunGet(podId, runId)),

    /** Submit the form a run is waiting on. node_id must match active_wait.node_id. */
    submitForm: (runId: string, payload: WorkflowRunFormSubmitRequest, podId = this.podId()) =>
      this.client.request(() => WorkflowsService.workflowRunFormSubmit(podId, runId, payload)),

    visualize: (runId: string, podId = this.podId()) =>
      this.client.request(() => WorkflowsService.workflowRunVisualize(podId, runId)),

    cancel: (runId: string, podId = this.podId()) =>
      this.client.request(() => WorkflowsService.workflowRunCancel(podId, runId)),

    /**
     * Resume a failed run from the node that failed, keeping every earlier
     * node's output. Refused (409) unless that node is a function, decision,
     * loop or wait-until node.
     */
    retry: (runId: string, podId = this.podId()) =>
      this.http.request<WorkflowRunResponse>("POST", `/pods/${podId}/workflow-runs/${runId}/retry`),

    /**
     * Server-sent events carrying a run's state as it advances: the raw body,
     * for a caller that reads the frames itself (see `readSSE`). The first
     * frame is the whole run and so is every later one, so reconnecting is a
     * matter of replacing state. `watch` reads the frames for you.
     */
    stream: (runId: string, options: { podId?: string; signal?: AbortSignal } = {}) =>
      this.http.stream(`/pods/${options.podId ?? this.podId()}/workflow-runs/${runId}/stream`, {
        signal: options.signal,
      }),

    /**
     * The run, each time it changes, starting with how it stands now. Ends
     * after the run reaches a terminal status (the `completed` frame) or when
     * `signal` aborts. Throws `WorkflowRunStreamInterruptedError` when the
     * stream stops before either: watch again to carry on.
     */
    watch: (runId: string, options: { podId?: string; signal?: AbortSignal } = {}) =>
      this.watchRun(runId, options),
  };

  private async *watchRun(
    runId: string,
    options: { podId?: string; signal?: AbortSignal },
  ): AsyncGenerator<WorkflowRunResponse, void, unknown> {
    let last: WorkflowRunResponse | undefined;
    for await (const event of readSSE(await this.runs.stream(runId, options))) {
      const frame = parseSSEJson<WorkflowRunStreamFrame>(event);
      if (!frame?.data) continue;
      if (frame.type === "error") {
        throw new WorkflowRunStreamInterruptedError(String(frame.data), last);
      }
      last = frame.data;
      yield frame.data;
      if (frame.type === "completed") return;
    }
    // Closed without a `completed` frame. The caller's own abort is a normal
    // end; anything else left them holding a state that may still be moving.
    if (options.signal?.aborted) return;
    throw new WorkflowRunStreamInterruptedError(
      "The run's stream closed before the run finished. Watch it again to continue.",
      last,
    );
  }
}
