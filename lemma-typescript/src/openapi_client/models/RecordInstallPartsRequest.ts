/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { PartToForgetRequest } from './PartToForgetRequest.js';
import type { PartToRecordRequest } from './PartToRecordRequest.js';
export type RecordInstallPartsRequest = {
    digest?: (string | null);
    /**
     * Parts no longer the bundle's -- removed, or a table detached, by an upgrade done outside the server's import. Their records go, so a later uninstall does not act on them and no other bundle's part of the same name is counted as held by this one. A part not recorded is ignored.
     */
    forget?: Array<PartToForgetRequest>;
    parts?: Array<PartToRecordRequest>;
    version?: (string | null);
};
