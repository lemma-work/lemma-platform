/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { FunctionResourcePermissionRequest } from './FunctionResourcePermissionRequest.js';
export type FunctionPermissionsReplaceRequest = {
    grants?: Array<FunctionResourcePermissionRequest>;
    /**
     * Hold each grant on a table the pod does not have yet, instead of refusing the request: it is granted when a pod-wide table of that name is created. Held grants are replaced like the rest, so a replace that no longer names the table stops waiting for it. Without it, a grant on an unknown table is a 400.
     */
    hold_missing_tables?: boolean;
};
