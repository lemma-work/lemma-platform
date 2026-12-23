/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * Whether agents may use what they keep about the person in shared chats.
 */
export type SharedChatMemoryRequest = {
    /**
     * True lets agents answering this person in a group or channel other people read use what they remember about them. Their own chats always do, and nothing is ever added to it from a shared chat.
     */
    allowed: boolean;
};
