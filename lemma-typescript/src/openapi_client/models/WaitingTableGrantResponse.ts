/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * A workload's grant on a table the pod does not have yet: held under the
 * table's name, and granted when a pod-wide table of that name is created.
 */
export type WaitingTableGrantResponse = {
    permission_ids?: Array<string>;
    /**
     * The table the grant waits for.
     */
    resource_name: string;
};
