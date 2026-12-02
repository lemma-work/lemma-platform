/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type UninstallStepResponse = {
    action: UninstallStepResponse.action;
    error?: (string | null);
    kind: UninstallStepResponse.kind;
    name: string;
    reason: string;
    /**
     * PLANNED on a dry run. KEPT: a part planned for deletion that was changed (or made again under the same name) after the plan was made, so it was left as it is; `error` says so.
     */
    status: UninstallStepResponse.status;
};
export namespace UninstallStepResponse {
    export enum action {
        DELETE = 'DELETE',
        DETACH = 'DETACH',
        KEEP = 'KEEP',
    }
    export enum kind {
        TABLE = 'TABLE',
        FUNCTION = 'FUNCTION',
        AGENT = 'AGENT',
        WORKFLOW = 'WORKFLOW',
        SCHEDULE = 'SCHEDULE',
        APP = 'APP',
        SURFACE = 'SURFACE',
    }
    /**
     * PLANNED on a dry run. KEPT: a part planned for deletion that was changed (or made again under the same name) after the plan was made, so it was left as it is; `error` says so.
     */
    export enum status {
        PLANNED = 'PLANNED',
        DONE = 'DONE',
        KEPT = 'KEPT',
        FAILED = 'FAILED',
    }
}
