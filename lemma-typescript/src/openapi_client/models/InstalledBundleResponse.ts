/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { InstalledPartResponse } from './InstalledPartResponse.js';
export type InstalledBundleResponse = {
    /**
     * The bundle's pod.json name as a slug: what it is installed as.
     */
    bundle_key: string;
    created_at: string;
    digest?: (string | null);
    installed_by?: (string | null);
    part_count: number;
    /**
     * Empty in a listing.
     */
    parts?: Array<InstalledPartResponse>;
    updated_at: string;
    version?: (string | null);
};
