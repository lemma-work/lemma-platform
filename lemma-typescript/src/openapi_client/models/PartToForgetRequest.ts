/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type PartToForgetRequest = {
    kind: PartToForgetRequest.kind;
    name: string;
};
export namespace PartToForgetRequest {
    export enum kind {
        TABLE = 'TABLE',
        FUNCTION = 'FUNCTION',
        AGENT = 'AGENT',
        WORKFLOW = 'WORKFLOW',
        SCHEDULE = 'SCHEDULE',
        APP = 'APP',
        SURFACE = 'SURFACE',
    }
}
