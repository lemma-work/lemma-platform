/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { PartToForgetRequest } from './PartToForgetRequest.js';
export type ClaimInstallPartsRequest = {
    /**
     * Claim every part the install records as adopted, instead of naming them in `parts`.
     */
    all_adopted?: boolean;
    /**
     * The parts to claim, by kind and name.
     */
    parts?: Array<PartToForgetRequest>;
};
