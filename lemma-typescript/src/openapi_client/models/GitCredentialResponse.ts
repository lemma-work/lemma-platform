/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type GitCredentialResponse = {
    access: GitCredentialResponse.access;
    expires_at: string;
    repository: string;
    /**
     * The App's installation token, narrowed to `repository` and `access`. Put it where only the process that needs it reads it.
     */
    token: string;
    /**
     * What git sends as the user name: `x-access-token`.
     */
    username: string;
};
export namespace GitCredentialResponse {
    export enum access {
        READ = 'read',
        WRITE = 'write',
    }
}
