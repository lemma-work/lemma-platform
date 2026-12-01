/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type InstalledPartResponse = {
    /**
     * The part's fingerprint when it was recorded. A part whose fingerprint has changed since was edited, and an upgrade or uninstall keeps it.
     */
    content_hash?: (string | null);
    created_at: string;
    /**
     * Whether the part's fingerprint now differs from the recorded one (somebody changed it since), or the part of that name is another one, made again after the install. An upgrade keeps an edited part as it is rather than rewriting it. Null when the pod no longer has it.
     */
    edited?: (boolean | null);
    kind: InstalledPartResponse.kind;
    name: string;
    /**
     * created: the bundle made this part or wrote its content. adopted: it was already in the pod and the bundle left it as it was.
     */
    origin: InstalledPartResponse.origin;
    /**
     * Whether the pod still has the part. Null in a parts listing that did not check.
     */
    present?: (boolean | null);
    resource_id?: (string | null);
};
export namespace InstalledPartResponse {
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
     * created: the bundle made this part or wrote its content. adopted: it was already in the pod and the bundle left it as it was.
     */
    export enum origin {
        CREATED = 'created',
        ADOPTED = 'adopted',
    }
}
