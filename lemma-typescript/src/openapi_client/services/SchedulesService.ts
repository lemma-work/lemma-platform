/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { CreateScheduleRequest } from '../models/CreateScheduleRequest.js';
import type { EnrolmentListResponse } from '../models/EnrolmentListResponse.js';
import type { EnrolmentResponse } from '../models/EnrolmentResponse.js';
import type { EventCatalogResponse } from '../models/EventCatalogResponse.js';
import type { ScheduleDetailResponse } from '../models/ScheduleDetailResponse.js';
import type { ScheduleListResponse } from '../models/ScheduleListResponse.js';
import type { ScheduleRunListResponse } from '../models/ScheduleRunListResponse.js';
import type { ScheduleRunResponse } from '../models/ScheduleRunResponse.js';
import type { ScheduleRunStatus } from '../models/ScheduleRunStatus.js';
import type { ScheduleType } from '../models/ScheduleType.js';
import type { TriggerSkipListResponse } from '../models/TriggerSkipListResponse.js';
import type { UpdateScheduleRequest } from '../models/UpdateScheduleRequest.js';
import type { CancelablePromise } from '../core/CancelablePromise.js';
import { OpenAPI } from '../core/OpenAPI.js';
import { request as __request } from '../core/request.js';
export class SchedulesService {
    /**
     * List Events
     * What standing work here can start on: the platform's own events, then
     * every event on an MCP server behind one of the pod's connectors the caller
     * may use. A connected app's catalog triggers are listed per install
     * (`connector.trigger.list`).
     * @param podId
     * @returns EventCatalogResponse Successful Response
     * @throws ApiError
     */
    public static scheduleEventList(
        podId: string,
    ): CancelablePromise<EventCatalogResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/events',
            path: {
                'pod_id': podId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Schedules
     * List pod schedules.
     * @param podId
     * @param scheduleType
     * @param isActive
     * @param agentName
     * @param workflowName
     * @param name
     * @param limit
     * @param pageToken
     * @returns ScheduleListResponse Successful Response
     * @throws ApiError
     */
    public static scheduleList(
        podId: string,
        scheduleType?: (ScheduleType | null),
        isActive?: (boolean | null),
        agentName?: (string | null),
        workflowName?: (string | null),
        name?: (string | null),
        limit: number = 100,
        pageToken?: (string | null),
    ): CancelablePromise<ScheduleListResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/schedules',
            path: {
                'pod_id': podId,
            },
            query: {
                'schedule_type': scheduleType,
                'is_active': isActive,
                'agent_name': agentName,
                'workflow_name': workflowName,
                'name': name,
                'limit': limit,
                'page_token': pageToken,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Create Schedule
     * Create a new pod schedule.
     * @param podId
     * @param requestBody
     * @returns ScheduleDetailResponse Successful Response
     * @throws ApiError
     */
    public static scheduleCreate(
        podId: string,
        requestBody: CreateScheduleRequest,
    ): CancelablePromise<ScheduleDetailResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/schedules',
            path: {
                'pod_id': podId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Delete Schedule
     * Delete a schedule.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns void
     * @throws ApiError
     */
    public static scheduleDelete(
        podId: string,
        scheduleName: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/schedules/{schedule_name}',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Schedule
     * Get a schedule.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns ScheduleDetailResponse Successful Response
     * @throws ApiError
     */
    public static scheduleGet(
        podId: string,
        scheduleName: string,
    ): CancelablePromise<ScheduleDetailResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/schedules/{schedule_name}',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Update Schedule
     * Update a schedule.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @param requestBody
     * @returns ScheduleDetailResponse Successful Response
     * @throws ApiError
     */
    public static scheduleUpdate(
        podId: string,
        scheduleName: string,
        requestBody: UpdateScheduleRequest,
    ): CancelablePromise<ScheduleDetailResponse> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/pods/{pod_id}/schedules/{schedule_name}',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Enrolments
     * Who has a per-member schedule on: everyone, for those who may change
     * it; only yourself, for everyone else.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns EnrolmentListResponse Successful Response
     * @throws ApiError
     */
    public static scheduleEnrolmentList(
        podId: string,
        scheduleName: string,
    ): CancelablePromise<EnrolmentListResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/schedules/{schedule_name}/enrolments',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Turn Off For Me
     * Turn a per-member schedule off for yourself. Others' stay on.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns void
     * @throws ApiError
     */
    public static scheduleEnrolmentTurnOff(
        podId: string,
        scheduleName: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/schedules/{schedule_name}/enrolments/me',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Turn On For Me
     * Turn a per-member schedule on for yourself: it runs as you, with your
     * accounts, at every fire from now on. One that listens for an event listens
     * on your own account, and is refused until you have connected one.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @param podAccountId For one that listens for an event: which of your own accounts in the pod it listens through. Omitted: the one it used before, else your default for its connector. Never somebody else's, nor one shared with the pod.
     * @returns EnrolmentResponse Successful Response
     * @throws ApiError
     */
    public static scheduleEnrolmentTurnOn(
        podId: string,
        scheduleName: string,
        podAccountId?: (string | null),
    ): CancelablePromise<EnrolmentResponse> {
        return __request(OpenAPI, {
            method: 'PUT',
            url: '/pods/{pod_id}/schedules/{schedule_name}/enrolments/me',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            query: {
                'pod_account_id': podAccountId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Schedule Runs
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @param limit
     * @param status Only runs that report this status -- the target's outcome once there is one.
     * @param skipped true: only events the schedule's filter skipped. false: leave them out, which is what a busy webhook schedule's history usually needs. Omitted: both.
     * @returns ScheduleRunListResponse Successful Response
     * @throws ApiError
     */
    public static scheduleRunList(
        podId: string,
        scheduleName: string,
        limit: number = 100,
        status?: (ScheduleRunStatus | null),
        skipped?: (boolean | null),
    ): CancelablePromise<ScheduleRunListResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/schedules/{schedule_name}/runs',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            query: {
                'limit': limit,
                'status': status,
                'skipped': skipped,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Create Schedule Run
     * Start one run of a TIME schedule now, outside its timing.
     *
     * Takes no body. The run carries what the schedule's own firing would, is
     * held to the same daily ceiling and `max_concurrent_runs`, and its target
     * is started by the same job, so the run answers `PROCESSING` until it is
     * handed over. It runs as the person asking, who must be able to change the
     * schedule and run its target; its metadata says `manual: true` and who
     * started it. Refused with 422 for a WEBHOOK or DATASTORE schedule, which
     * has no event to carry, and with 409 while the schedule is paused, has no
     * target, is full, or has reached its daily ceiling.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns ScheduleRunResponse Successful Response
     * @throws ApiError
     */
    public static scheduleRunCreate(
        podId: string,
        scheduleName: string,
    ): CancelablePromise<ScheduleRunResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/schedules/{schedule_name}/runs',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            errors: {
                404: `No such schedule in this pod.`,
                409: `The schedule is paused, has no target, is full, or has reached its daily ceiling.`,
                422: `A WEBHOOK or DATASTORE schedule, which has no event to carry.`,
            },
        });
    }
    /**
     * Retry Schedule Run
     * @param podId
     * @param runId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns ScheduleRunResponse Successful Response
     * @throws ApiError
     */
    public static scheduleRunRetry(
        podId: string,
        runId: string,
        scheduleName: string,
    ): CancelablePromise<ScheduleRunResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/schedules/{schedule_name}/runs/{run_id}/retry',
            path: {
                'pod_id': podId,
                'run_id': runId,
                'schedule_name': scheduleName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Schedule Skips
     * What the trigger let pass without firing -- e.g. the changes of a bulk
     * write or an import it is set to skip -- newest first.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @param limit
     * @param pageToken
     * @returns TriggerSkipListResponse Successful Response
     * @throws ApiError
     */
    public static scheduleSkipList(
        podId: string,
        scheduleName: string,
        limit: number = 50,
        pageToken?: (string | null),
    ): CancelablePromise<TriggerSkipListResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/schedules/{schedule_name}/skips',
            path: {
                'pod_id': podId,
                'schedule_name': scheduleName,
            },
            query: {
                'limit': limit,
                'page_token': pageToken,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
}
