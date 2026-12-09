/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * One push of the notice to the member, outside Lemma.
 */
export type NoticeDeliveryResponse = {
    id: string;
    platform?: (string | null);
    /**
     * PENDING, SENT, FAILED (to be tried again), SKIPPED or DEAD.
     */
    status: string;
};
