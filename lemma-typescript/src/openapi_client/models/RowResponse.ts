/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { SessionResponse } from './SessionResponse.js';
export type RowResponse = {
    ok?: boolean;
    /**
     * Only when new: keep it to come back. Null means keep the one you have.
     */
    secret?: (string | null);
    /**
     * Only when new: credentials to continue chatting.
     */
    session?: (SessionResponse | null);
};
