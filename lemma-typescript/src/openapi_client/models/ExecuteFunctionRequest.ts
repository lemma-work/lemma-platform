/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { JsonObject } from './JsonObject.js';
/**
 * Request to execute a function.
 */
export type ExecuteFunctionRequest = {
    input_data?: JsonObject;
    /**
     * Run a specific revision instead of the live one -- a revision number ('r12') or a hash prefix. Requires function.update: running a superseded build is an authoring action, not an execution one.
     */
    revision?: (string | null);
    /**
     * Wait for the run to finish and answer with it (200). False queues the run and answers at once with it still pending (202): read it back with the run endpoint until its status is final. A JOB function is always queued, whatever this says.
     */
    wait?: boolean;
};
