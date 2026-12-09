/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type PartToRecordRequest = {
    kind: PartToRecordRequest.kind;
    name: string;
    origin: PartToRecordRequest.origin;
};
export namespace PartToRecordRequest {
    export enum kind {
        TABLE = 'TABLE',
        FUNCTION = 'FUNCTION',
        AGENT = 'AGENT',
        WORKFLOW = 'WORKFLOW',
        SCHEDULE = 'SCHEDULE',
        APP = 'APP',
        SURFACE = 'SURFACE',
    }
    export enum origin {
        CREATED = 'created',
        ADOPTED = 'adopted',
    }
}
