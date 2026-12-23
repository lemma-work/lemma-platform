/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { OwnedResourcesResponse } from './OwnedResourcesResponse.js';
/**
 * What a person owns in this pod.
 */
export type MemberWorkResponse = {
    /**
     * Whether they are still in this pod.
     */
    is_member: boolean;
    resources: Array<OwnedResourcesResponse>;
    user_id: string;
};
