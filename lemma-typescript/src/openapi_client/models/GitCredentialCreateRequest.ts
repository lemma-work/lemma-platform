/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type GitCredentialCreateRequest = {
    /**
     * `read` needs `connector.read` and can only read code. `write` needs `connector.use` and can also push and open pull requests.
     */
    access?: GitCredentialCreateRequest.access;
    /**
     * The one `owner/repo` the token is for.
     */
    repository: string;
};
export namespace GitCredentialCreateRequest {
    /**
     * `read` needs `connector.read` and can only read code. `write` needs `connector.use` and can also push and open pull requests.
     */
    export enum access {
        READ = 'read',
        WRITE = 'write',
    }
}
