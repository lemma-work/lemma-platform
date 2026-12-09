/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { UninstallStepResponse } from './UninstallStepResponse.js';
export type UninstallBundleResponse = {
    bundle_key: string;
    /**
     * Every step landed and the install record is gone. False on a dry run, and when a step failed: the steps before it are done and no longer recorded, so asking again continues.
     */
    completed: boolean;
    dry_run: boolean;
    steps?: Array<UninstallStepResponse>;
    warnings?: Array<string>;
};
