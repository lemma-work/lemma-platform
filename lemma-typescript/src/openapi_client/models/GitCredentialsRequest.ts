/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type GitCredentialsRequest = {
    /**
     * `read` needs `connector.read` and, for a connector that acts as the organization's GitHub App, gets a token that can only read. `write` can also push and open pull requests. A connector that runs as a person's account always needs `connector.use`: its token cannot be narrowed. An App token lasts an hour and is not renewed while the process runs; a service gets a fresh one when it is started again.
     */
    access?: GitCredentialsRequest.access;
    /**
     * The pod connector whose GitHub account or App `git` and `gh` use, e.g. `github`. On a pod machine only a connector that acts as the organization's GitHub App is accepted: a person's account token would be readable by everyone who can use the machine.
     */
    connector: string;
    /**
     * Further permissions for a GitHub App token, beyond `contents` (and `pull_requests` to write), e.g. `{"issues": "write"}`. Only `actions`, `checks`, `deployments`, `issues`, `pull_requests`, `statuses`; `write` needs `access: write`. Refused with `GIT_CREDENTIALS_PERMISSION_NOT_GRANTED` when the installation has not granted the App that permission. Ignored for a connector that runs as a person's account, whose token cannot be narrowed.
     */
    permissions?: (Record<string, 'read' | 'write'> | null);
    /**
     * `owner/repo`, one owner. Required for a connector that acts as the GitHub App: its token reaches only these.
     */
    repositories?: (Array<string> | null);
};
export namespace GitCredentialsRequest {
    /**
     * `read` needs `connector.read` and, for a connector that acts as the organization's GitHub App, gets a token that can only read. `write` can also push and open pull requests. A connector that runs as a person's account always needs `connector.use`: its token cannot be narrowed. An App token lasts an hour and is not renewed while the process runs; a service gets a fresh one when it is started again.
     */
    export enum access {
        READ = 'read',
        WRITE = 'write',
    }
}
