/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { NoticeDeliveryResponse } from './NoticeDeliveryResponse.js';
export type NoticeResponse = {
    channel_id: string;
    /**
     * Where the line has gone outside Lemma so far. A push may be planned after the line is written; read the notice back (`GET .../notices/{message_id}`) to follow it.
     */
    deliveries?: Array<NoticeDeliveryResponse>;
    message_id: string;
    /**
     * How many more notices the caller may send this minute. Absent on a read, or when it could not be counted.
     */
    remaining_this_minute?: (number | null);
};
