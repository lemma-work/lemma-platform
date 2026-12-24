/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * One member's own instance of a PER_MEMBER schedule.
 */
export type EnrolmentResponse = {
    consecutive_failures?: number;
    created_at: string;
    is_active: boolean;
    /**
     * Why the platform paused it for this member, e.g. `consecutive_failures` or `NEEDS_YOUR_SETUP`. Absent when they turned it off themselves.
     */
    paused_reason?: (string | null);
    /**
     * Your own account it listens through, when it listens for an event. Shown only to you.
     */
    pod_account_id?: (string | null);
    schedule_id: string;
    updated_at: string;
    user_id: string;
};
