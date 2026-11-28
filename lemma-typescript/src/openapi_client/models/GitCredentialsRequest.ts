/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type GitCredentialsRequest = {
    /**
     * `read` needs `connector.read` and, for a connector that acts as the organization's GitHub App, gets a token that can only read. A connector that runs as a person's account always needs `connector.use`: its token cannot be narrowed.
     */
    access?: GitCredentialsRequest.access;
    /**
     * The pod connector whose GitHub account or App `git` and `gh` use, e.g. `github`.
     */
    connector: string;
    /**
     * `owner/repo`, one owner. Required for a connector that acts as the GitHub App: its token reaches only these.
     */
    repositories?: (Array<string> | null);
};
export namespace GitCredentialsRequest {
    /**
     * `read` needs `connector.read` and, for a connector that acts as the organization's GitHub App, gets a token that can only read. A connector that runs as a person's account always needs `connector.use`: its token cannot be narrowed.
     */
    export enum access {
        READ = 'read',
        WRITE = 'write',
    }
}
