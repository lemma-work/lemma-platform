/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { EnrolmentResponse } from './EnrolmentResponse.js';
import type { ListeningResponse } from './ListeningResponse.js';
import type { ScheduleFireStatus } from './ScheduleFireStatus.js';
import type { ScheduleType } from './ScheduleType.js';
/**
 * Schedule detail response.
 */
export type ScheduleDetailResponse = {
    /**
     * Deprecated and always null; see `pod_connector`.
     * @deprecated
     */
    account_id?: (string | null);
    agent_id: (string | null);
    agent_name?: (string | null);
    /**
     * What the caller may do with this schedule. `schedule.update` covers pausing and resuming it as well as changing it. On somebody else's `PERSONAL` schedule (`user_id` is not the caller) it covers only the former: changing what the schedule does is its owner's alone, and is refused with `SCHEDULE_PERSONAL_EDIT_REFUSED`.
     */
    allowed_actions?: Array<string>;
    config: Record<string, any>;
    connector_trigger_id: (string | null);
    consecutive_failures?: number;
    created_at: string;
    /**
     * PER_MEMBER: how many members have it on.
     */
    enrolled_count?: (number | null);
    filter_instruction: (string | null);
    filter_output_schema: (Record<string, any> | null);
    id: string;
    include_outside_rows?: boolean;
    instruction?: (string | null);
    is_active: boolean;
    is_internal: boolean;
    kind?: ScheduleDetailResponse.kind;
    last_error?: (string | null);
    last_fire_status?: (ScheduleFireStatus | null);
    last_fired_at?: (string | null);
    last_run_id?: (string | null);
    /**
     * Why the last event started nothing, when `last_fire_status` is `FILTERED`: `filter` (the schedule's filter said no, or could not tell), `condition_not_met`, `max_concurrent_runs`, `fire_cap`, `run_person_account_inactive`, or another of the reasons a run's `metadata.skipped_because` and a skip's `reason` give. Absent when the event started something, or no reason was kept.
     */
    last_skipped_because?: (string | null);
    /**
     * For a schedule on an MCP server's event: whether it is still hearing from the server. Absent for every other schedule.
     */
    listening?: (ListeningResponse | null);
    /**
     * PER_MEMBER: whether it runs for you, and why not if paused.
     */
    my_enrolment?: (EnrolmentResponse | null);
    name: (string | null);
    /**
     * TIME schedules: the next instant it fires, in UTC. Absent while paused, after a one-time schedule has fired, and for other types.
     */
    next_fire_at?: (string | null);
    /**
     * `next_fire_at` read in the schedule's `config.timezone` (UTC when it sets none), as an ISO 8601 time with its offset.
     */
    next_fire_at_local?: (string | null);
    /**
     * True when the failure breaker paused this schedule, as opposed to a person pausing it. Reactivating resets the failure count.
     */
    readonly paused_by_failures: boolean;
    /**
     * Who paused it, when a person did. Absent for a platform pause.
     */
    paused_by_user_id?: (string | null);
    /**
     * Why the platform paused this schedule: `fire_cap` (it fired more than its daily ceiling), `consecutive_failures`, `fire_failed` (a scheduled run could not be started), `SCHEDULE_OWNER_LEFT_POD`, `SCHEDULE_OWNER_INACTIVE` (that person's account is closed), `STEWARD_LEFT` (a team schedule's runner left), `MCP_AUTHOR_LEFT_POD`, `MCP_SUBSCRIPTION_LAPSED`, `MCP_CONNECTOR_UNRESOLVED`, `SOURCE_GONE`, `ORG_STOOD_DOWN`, or another system reason. Absent while it runs, or when a person paused it (see `paused_by_user_id`). Reactivating clears it.
     */
    paused_reason?: (string | null);
    /**
     * The pod connector it listens through, by slug.
     */
    pod_connector?: (string | null);
    pod_id: (string | null);
    schedule_type: ScheduleType;
    updated_at: string;
    user_id: string;
    visibility: string;
    workflow_id: (string | null);
    workflow_name?: (string | null);
};
export namespace ScheduleDetailResponse {
    export enum kind {
        PERSONAL = 'PERSONAL',
        TEAM = 'TEAM',
        PER_MEMBER = 'PER_MEMBER',
    }
}
