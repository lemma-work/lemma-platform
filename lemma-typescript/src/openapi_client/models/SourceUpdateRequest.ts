/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * Absent is unchanged. Only `confirm_answers` can be cleared.
 */
export type SourceUpdateRequest = {
    /**
     * Answer people outside the pod here, or stop.
     */
    answers_outsiders?: (boolean | null);
    /**
     * Hold an agent's answer until the member it was made for says it can be posted here: `true` always, `false` never, `null` when people outside the pod are known to be in the group.
     */
    confirm_answers?: (boolean | null);
    /**
     * `me`: answer for its outsiders yourself from now on.
     */
    owner?: (string | null);
};
