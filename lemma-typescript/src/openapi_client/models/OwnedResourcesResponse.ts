/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * How much of one kind of resource a person owns here.
 */
export type OwnedResourcesResponse = {
    /**
     * Whether you may hand this kind over: you could already change and delete any of them.
     */
    can_hand_over: boolean;
    count: number;
    /**
     * Of `count`, the ones only that person can see.
     */
    personal_count: number;
    resource_type: string;
};
