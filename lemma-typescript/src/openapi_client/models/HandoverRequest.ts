/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type HandoverRequest = {
    /**
     * Whose work to hand over. They may have left the pod already.
     */
    from_user_id: string;
    /**
     * Also hand over what only that person could see. Refused while they are still in the pod.
     */
    include_personal?: boolean;
    /**
     * The member of this pod who takes it on.
     */
    to_user_id: string;
};
