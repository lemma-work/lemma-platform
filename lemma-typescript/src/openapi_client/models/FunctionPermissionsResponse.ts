/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { FunctionResourcePermissionResponse } from './FunctionResourcePermissionResponse.js';
import type { WaitingTableGrantResponse } from './WaitingTableGrantResponse.js';
export type FunctionPermissionsResponse = {
    function_id: string;
    function_name: string;
    grants?: Array<FunctionResourcePermissionResponse>;
    /**
     * Grants held for tables the pod does not have yet. Filled in on a replace with hold_missing_tables; empty otherwise.
     */
    waiting?: Array<WaitingTableGrantResponse>;
};
