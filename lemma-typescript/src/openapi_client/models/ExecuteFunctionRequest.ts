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
     * Start the run later, once, at this time (with a timezone): it is queued now, PENDING until then, and the call answers 202 at once whatever `wait` says. Its start window counts from `run_at`. It must be at least a few seconds away (RUN_AT_TOO_SOON) and within the pod's horizon, 7 days by default (RUN_AT_TOO_FAR); a pod has at most so many delayed runs waiting (TOO_MANY_DELAYED_RUNS). Cancel it before then with the run's cancel endpoint. Needs function.execute, like any run.
     */
    run_at?: (string | null);
    /**
     * Wait for the run to finish and answer with it (200). False queues the run and answers at once with it still pending (202): read it back with the run endpoint until its status is final. A JOB function is always queued, whatever this says.
     */
    wait?: boolean;
};
