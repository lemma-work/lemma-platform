import type { GeneratedClientAdapter } from "../generated.js";
import type { CreateScheduleRequest } from "../openapi_client/models/CreateScheduleRequest.js";
import type { ScheduleType } from "../openapi_client/models/ScheduleType.js";
import type { ScheduleRunStatus } from "../openapi_client/models/ScheduleRunStatus.js";
import type { UpdateScheduleRequest } from "../openapi_client/models/UpdateScheduleRequest.js";
import { SchedulesService } from "../openapi_client/services/SchedulesService.js";

export interface ScheduleListOptions {
  scheduleType?: ScheduleType | null;
  isActive?: boolean | null;
  agentName?: string | null;
  workflowName?: string | null;
  name?: string | null;
  limit?: number;
  pageToken?: string | null;
}

export interface ScheduleRunListOptions {
  limit?: number;
  /** One status, as the API spells it: `"COMPLETED"`, `"DEAD_LETTERED"`, ... */
  status?: `${ScheduleRunStatus}` | null;
  skipped?: boolean | null;
}

export class SchedulesNamespace {
  constructor(
    private readonly client: GeneratedClientAdapter,
    private readonly podId: () => string,
  ) {}

  list(options: ScheduleListOptions = {}) {
    return this.client.request(() =>
      SchedulesService.scheduleList(
        this.podId(),
        options.scheduleType,
        options.isActive,
        options.agentName,
        options.workflowName,
        options.name,
        options.limit ?? 100,
        options.pageToken,
      ),
    );
  }

  create(payload: CreateScheduleRequest) {
    return this.client.request(() => SchedulesService.scheduleCreate(this.podId(), payload));
  }

  /**
   * What a schedule here can start on: the platform's own events, then every
   * event on an MCP server behind one of the pod's connectors the caller may use.
   */
  events() {
    return this.client.request(() => SchedulesService.scheduleEventList(this.podId()));
  }

  get(scheduleId: string) {
    return this.client.request(() => SchedulesService.scheduleGet(this.podId(), scheduleId));
  }

  update(scheduleId: string, payload: UpdateScheduleRequest) {
    return this.client.request(() => SchedulesService.scheduleUpdate(this.podId(), scheduleId, payload));
  }

  delete(scheduleId: string) {
    return this.client.request(() => SchedulesService.scheduleDelete(this.podId(), scheduleId));
  }

  /**
   * A schedule's runs, newest first. `status` keeps runs reporting that status
   * (a target's outcome once it has one); `skipped: true` keeps only events the
   * schedule's filter skipped and `skipped: false` leaves them out.
   */
  runs(scheduleId: string, options: ScheduleRunListOptions = {}) {
    return this.client.request(() =>
      SchedulesService.scheduleRunList(
        this.podId(),
        scheduleId,
        options.limit ?? 100,
        (options.status ?? undefined) as ScheduleRunStatus | undefined,
        options.skipped,
      ),
    );
  }

  /**
   * What a trigger let pass without firing, newest first, aggregated: one item
   * per delivered page and reason (`bulk_write`, `import_write`, `fire_cap`)
   * with its `count`. Pass the response's `next_page_token` back as
   * `pageToken` for the next page.
   */
  skips(scheduleId: string, options: { limit?: number; pageToken?: string | null } = {}) {
    return this.client.request(() =>
      SchedulesService.scheduleSkipList(
        this.podId(),
        scheduleId,
        options.limit ?? 50,
        options.pageToken ?? undefined,
      ),
    );
  }

  /**
   * Start one run of a TIME schedule now, outside its timing, as the caller;
   * answers the run (`PROCESSING` until its target is handed over). Held to the
   * schedule's daily ceiling and `max_concurrent_runs` like any firing. A
   * WEBHOOK or DATASTORE schedule is refused (422), as is a paused one (409).
   */
  runNow(scheduleId: string) {
    return this.client.request(() =>
      SchedulesService.scheduleRunCreate(this.podId(), scheduleId),
    );
  }

  /** Run a failed or dead-lettered run again with the same event; answers the new run. */
  retryRun(scheduleId: string, runId: string) {
    return this.client.request(() =>
      SchedulesService.scheduleRunRetry(this.podId(), scheduleId, runId),
    );
  }

  /** Who has a PER_MEMBER schedule on: everyone, if you may change it; otherwise only you. */
  enrolments(scheduleId: string) {
    return this.client.request(() =>
      SchedulesService.scheduleEnrolmentList(this.podId(), scheduleId),
    );
  }

  /**
   * Turn a PER_MEMBER schedule on for yourself: it runs as you, with your
   * accounts, from now on. One that listens for an event listens on your own
   * account: `podAccountId` says which, when you have several.
   */
  turnOnForMe(scheduleId: string, options: { podAccountId?: string } = {}) {
    return this.client.request(() =>
      SchedulesService.scheduleEnrolmentTurnOn(this.podId(), scheduleId, options.podAccountId),
    );
  }

  /** Turn a PER_MEMBER schedule off for yourself. Others' stay on. */
  turnOffForMe(scheduleId: string) {
    return this.client.request(() =>
      SchedulesService.scheduleEnrolmentTurnOff(this.podId(), scheduleId),
    );
  }
}
