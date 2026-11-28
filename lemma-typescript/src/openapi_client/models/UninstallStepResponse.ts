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
    export enum status {
        PLANNED = 'PLANNED',
        DONE = 'DONE',
        FAILED = 'FAILED',
    }
}
