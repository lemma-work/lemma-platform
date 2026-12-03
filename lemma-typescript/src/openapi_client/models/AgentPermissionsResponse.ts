/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { AgentResourcePermissionResponse } from './AgentResourcePermissionResponse.js';
import type { WaitingTableGrantResponse } from './WaitingTableGrantResponse.js';
export type AgentPermissionsResponse = {
    agent_id: string;
    agent_name: string;
    grants?: Array<AgentResourcePermissionResponse>;
    /**
     * Grants held for tables the pod does not have yet. Filled in on a replace with hold_missing_tables; empty otherwise.
     */
    waiting?: Array<WaitingTableGrantResponse>;
};
