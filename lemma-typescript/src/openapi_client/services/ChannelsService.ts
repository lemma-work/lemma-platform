/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { BlockResponse } from '../models/BlockResponse.js';
import type { BlocksResponse } from '../models/BlocksResponse.js';
import type { ChannelAnswerRequest } from '../models/ChannelAnswerRequest.js';
import type { ChannelCreateRequest } from '../models/ChannelCreateRequest.js';
import type { ChannelDetailResponse } from '../models/ChannelDetailResponse.js';
import type { ChannelEditRequest } from '../models/ChannelEditRequest.js';
import type { ChannelKind } from '../models/ChannelKind.js';
import type { ChannelListResponse } from '../models/ChannelListResponse.js';
import type { ChannelMessageResponse } from '../models/ChannelMessageResponse.js';
import type { ChannelMessagesResponse } from '../models/ChannelMessagesResponse.js';
import type { ChannelPostRequest } from '../models/ChannelPostRequest.js';
import type { ChannelReportRequest } from '../models/ChannelReportRequest.js';
import type { ChannelReportResponse } from '../models/ChannelReportResponse.js';
import type { ChannelUpdateRequest } from '../models/ChannelUpdateRequest.js';
import type { ContactStatus } from '../models/ContactStatus.js';
import type { DeliveriesResponse } from '../models/DeliveriesResponse.js';
import type { DeliveryResponse } from '../models/DeliveryResponse.js';
import type { InboxResponse } from '../models/InboxResponse.js';
import type { MembersAddRequest } from '../models/MembersAddRequest.js';
import type { MemberUpdateRequest } from '../models/MemberUpdateRequest.js';
import type { MyMembershipUpdate } from '../models/MyMembershipUpdate.js';
import type { ReadRequest } from '../models/ReadRequest.js';
import type { ReadResponse } from '../models/ReadResponse.js';
import type { SearchResponse } from '../models/SearchResponse.js';
import type { SenderKind } from '../models/SenderKind.js';
import type { TableGrantRequest } from '../models/TableGrantRequest.js';
import type { TableGrantResponse } from '../models/TableGrantResponse.js';
import type { TableGrantsResponse } from '../models/TableGrantsResponse.js';
import type { ThreadResponse } from '../models/ThreadResponse.js';
import type { CancelablePromise } from '../core/CancelablePromise.js';
import { OpenAPI } from '../core/OpenAPI.js';
import { request as __request } from '../core/request.js';
export class ChannelsService {
    /**
     * List Blocks
     * Everybody the reader blocked in this pod, newest first.
     * @param podId
     * @returns BlocksResponse Successful Response
     * @throws ApiError
     */
    public static channelBlockList(
        podId: string,
    ): CancelablePromise<BlocksResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/blocks',
            path: {
                'pod_id': podId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Unblock Person
     * Lift a block: their lines read as anybody's again, the old ones too. A
     * contact since merged is unblocked as the one they became, as blocking
     * them was; one since forgotten, by the id given.
     * @param podId
     * @param kind
     * @param personId
     * @returns void
     * @throws ApiError
     */
    public static channelBlockRemove(
        podId: string,
        kind: SenderKind,
        personId: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/blocks/{kind}:{person_id}',
            path: {
                'pod_id': podId,
                'kind': kind,
                'person_id': personId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Block Person
     * Block a member or a contact, for the reader alone. Blocking somebody
     * already blocked changes nothing. A reader keeps at most `MAX_BLOCKS` here
     * (409 `BLOCK_LIMIT`).
     * @param podId
     * @param kind
     * @param personId
     * @returns BlockResponse Successful Response
     * @throws ApiError
     */
    public static channelBlockAdd(
        podId: string,
        kind: SenderKind,
        personId: string,
    ): CancelablePromise<BlockResponse> {
        return __request(OpenAPI, {
            method: 'PUT',
            url: '/pods/{pod_id}/blocks/{kind}:{person_id}',
            path: {
                'pod_id': podId,
                'kind': kind,
                'person_id': personId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * List Channels
     * The channels the reader may see, most recently active first, each with
     * what is new in it for them and its last line.
     * @param podId
     * @param kind
     * @param archived
     * @param contactId Only this contact's channel.
     * @param assignee `me`, or a member's user id: contacts' channels assigned to them.
     * @param unassigned
     * @param status
     * @param needsPerson Only contacts' channels waiting on a person: open, unassigned, and the agent off or asking for one.
     * @param joined Only channels the reader is in.
     * @param sourceSurface A bot's surface name: only the groups it is in, each with its `source_settings`. Takes reading the bot.
     * @param cursor
     * @param limit
     * @returns ChannelListResponse Successful Response
     * @throws ApiError
     */
    public static channelList(
        podId: string,
        kind?: (ChannelKind | null),
        archived: boolean = false,
        contactId?: (string | null),
        assignee?: (string | null),
        unassigned: boolean = false,
        status?: (ContactStatus | null),
        needsPerson: boolean = false,
        joined: boolean = false,
        sourceSurface?: (string | null),
        cursor?: (string | null),
        limit: number = 50,
    ): CancelablePromise<ChannelListResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/channels',
            path: {
                'pod_id': podId,
            },
            query: {
                'kind': kind,
                'archived': archived,
                'contact_id': contactId,
                'assignee': assignee,
                'unassigned': unassigned,
                'status': status,
                'needs_person': needsPerson,
                'joined': joined,
                'source_surface': sourceSurface,
                'cursor': cursor,
                'limit': limit,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Create Channel
     * A group made in Lemma: public unless asked otherwise, with its maker as
     * its owner and the members and agents named in it. The same
     * `Idempotency-Key` from the same member returns the group it made; sent
     * with another title, topic or visibility, it is refused (422).
     * @param podId
     * @param requestBody
     * @param idempotencyKey
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    public static channelCreate(
        podId: string,
        requestBody: ChannelCreateRequest,
        idempotencyKey?: (string | null),
    ): CancelablePromise<ChannelDetailResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels',
            path: {
                'pod_id': podId,
            },
            headers: {
                'Idempotency-Key': idempotencyKey,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Create My Channel
     * Make the reader's own channel with the pod; 200 with it if it exists.
     * @param podId
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    public static channelMeCreate(
        podId: string,
    ): CancelablePromise<ChannelDetailResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/me',
            path: {
                'pod_id': podId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Delete Channel
     * Delete a group made in Lemma, and its timeline: its owners' or an
     * admin's. A channel an outside place feeds is archived instead.
     * @param podId
     * @param channelId
     * @returns void
     * @throws ApiError
     */
    public static channelDelete(
        podId: string,
        channelId: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/channels/{channel_id}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Get Channel
     * One channel, with the places it is fed from, its members and agents,
     * and how the reader hears of it.
     * @param podId
     * @param channelId
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    public static channelGet(
        podId: string,
        channelId: string,
    ): CancelablePromise<ChannelDetailResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/channels/{channel_id}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Update Channel
     * Change exactly the fields named; `null` clears.
     *
     * A group: `title`, `topic`, `visibility`, `archived`, `answers_shared`
     * (whether agents' answers made with the asker's access are read by
     * everybody here, or kept to the asker until they share one) -- its
     * owners' or an admin's. A contact's channel: `agents_answer`, `hand_back_after_hours`,
     * `status`, `assignee` -- for who may write to contacts. Switching the agent
     * on hands the contact back to it now: nobody is assigned.
     * @param podId
     * @param channelId
     * @param requestBody
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    public static channelUpdate(
        podId: string,
        channelId: string,
        requestBody: ChannelUpdateRequest,
    ): CancelablePromise<ChannelDetailResponse> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/pods/{pod_id}/channels/{channel_id}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Add Members
     * Add members of the pod, and the pod's agents, to a group. An agent
     * already in it answers as now asked.
     * @param podId
     * @param channelId
     * @param requestBody
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    public static channelMemberAdd(
        podId: string,
        channelId: string,
        requestBody: MembersAddRequest,
    ): CancelablePromise<ChannelDetailResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/{channel_id}/members',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Leave Channel
     * Leave a channel. Leaving one not joined is nothing; a member's own
     * channel cannot be left, nor a private group by the last person in it (409
     * `LAST_MEMBER`). A group's last owner leaving hands it to whoever has been
     * in it longest.
     * @param podId
     * @param channelId
     * @returns void
     * @throws ApiError
     */
    public static channelMemberLeave(
        podId: string,
        channelId: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/channels/{channel_id}/members/me',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Update My Membership
     * How the reader hears of this channel's lines outside the app. Absent is
     * unchanged; `null` clears `notify_via` (the pod's rule) and `muted_until`.
     * @param podId
     * @param channelId
     * @param requestBody
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    public static channelMemberMeUpdate(
        podId: string,
        channelId: string,
        requestBody: MyMembershipUpdate,
    ): CancelablePromise<ChannelDetailResponse> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/pods/{pod_id}/channels/{channel_id}/members/me',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Join Channel
     * Join a channel the reader may see: a public group, or -- holding
     * `contact.read` -- a contact's channel. Holding `channel.manage`, a private
     * group too, on request: how a pod admin finds and takes over a group nobody
     * let them into; it is logged. Joining one already joined is nothing.
     * @param podId
     * @param channelId
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    public static channelMemberJoin(
        podId: string,
        channelId: string,
    ): CancelablePromise<ChannelDetailResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/{channel_id}/members/me',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Remove Member
     * Take somebody out of a group -- its owners' or an editor's -- or leave a
     * channel oneself. A group keeps an owner, and a private one somebody in it
     * (409 `LAST_OWNER`, `LAST_MEMBER`): its last owner leaving hands it on.
     * @param podId
     * @param channelId
     * @param kind
     * @param memberId
     * @returns void
     * @throws ApiError
     */
    public static channelMemberRemove(
        podId: string,
        channelId: string,
        kind: SenderKind,
        memberId: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/channels/{channel_id}/members/{kind}:{member_id}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'kind': kind,
                'member_id': memberId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Update Member
     * A person's role (`owner` or `member`), or when an agent answers.
     * @param podId
     * @param channelId
     * @param kind
     * @param memberId
     * @param requestBody
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    public static channelMemberUpdate(
        podId: string,
        channelId: string,
        kind: SenderKind,
        memberId: string,
        requestBody: MemberUpdateRequest,
    ): CancelablePromise<ChannelDetailResponse> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/pods/{pod_id}/channels/{channel_id}/members/{kind}:{member_id}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'kind': kind,
                'member_id': memberId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * List Messages
     * The timeline, oldest first: the newest page, the page before
     * `before_seq`, or the page after `after_seq`. A thread's replies are not in
     * it; its first line counts them.
     * @param podId
     * @param channelId
     * @param beforeSeq
     * @param afterSeq
     * @param limit
     * @returns ChannelMessagesResponse Successful Response
     * @throws ApiError
     */
    public static channelMessageList(
        podId: string,
        channelId: string,
        beforeSeq?: (number | null),
        afterSeq?: (number | null),
        limit: number = 50,
    ): CancelablePromise<ChannelMessagesResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/channels/{channel_id}/messages',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            query: {
                'before_seq': beforeSeq,
                'after_seq': afterSeq,
                'limit': limit,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Post Message
     * Write in the channel. A reply goes where its thread is; otherwise to
     * the place named, or the one the channel last heard from -- unless it is a
     * note to members. Naming somebody who cannot see the channel is refused.
     *
     * Needs `channel.post` on the channel, which a member holds with
     * `channel.write`. An agent or function may be granted it on one group
     * channel (`resource_type` `channel`, `resource_name` the channel's id); its
     * line is said by the agent (a function's by the pod's agent) for the person
     * it runs as, who must be able to see the channel, and it counts against the
     * same per-minute limit as a notice (429).
     * @param podId
     * @param channelId
     * @param requestBody
     * @param idempotencyKey
     * @returns ChannelMessageResponse Successful Response
     * @throws ApiError
     */
    public static channelMessagePost(
        podId: string,
        channelId: string,
        requestBody: ChannelPostRequest,
        idempotencyKey?: (string | null),
    ): CancelablePromise<ChannelMessageResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/{channel_id}/messages',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            headers: {
                'Idempotency-Key': idempotencyKey,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Delete Message
     * Delete a line: it keeps its place, saying nothing. One's own, an
     * agent's answer made for you -- or, for who may change the channel,
     * anybody's, shown as removed by them. A copy sent outside Lemma is deleted
     * there too on Slack, Teams and Telegram; elsewhere it stays, and the line's
     * sends say so.
     * @param podId
     * @param channelId
     * @param messageId
     * @returns void
     * @throws ApiError
     */
    public static channelMessageDelete(
        podId: string,
        channelId: string,
        messageId: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Edit Message
     * Change what one's own line says: absent is unchanged, `null` parts
     * clears them. A copy already sent outside stays as sent.
     * @param podId
     * @param channelId
     * @param messageId
     * @param requestBody
     * @returns ChannelMessageResponse Successful Response
     * @throws ApiError
     */
    public static channelMessageUpdate(
        podId: string,
        channelId: string,
        messageId: string,
        requestBody: ChannelEditRequest,
    ): CancelablePromise<ChannelMessageResponse> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Answer Question
     * Answer what this line asks the reader: a question, an approval (which
     * needs a `decision`), a form. Only the person it waits on may -- and an
     * approval, or an agent's paused question, only by their own hand: an agent
     * calling with a token delegated by them is refused, as its tool is.
     *
     * No session is held across the answer: what asked takes it in its own -- a
     * run resumed, a form submitted -- and may call out to do so.
     * @param podId
     * @param channelId
     * @param messageId
     * @param requestBody
     * @returns ChannelMessageResponse Successful Response
     * @throws ApiError
     */
    public static channelMessageAnswer(
        podId: string,
        channelId: string,
        messageId: string,
        requestBody: ChannelAnswerRequest,
    ): CancelablePromise<ChannelMessageResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/answer',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * List Deliveries
     * Where a line went outside Lemma, and what became of each send. A push
     * to a member is shown only to that member.
     * @param podId
     * @param channelId
     * @param messageId
     * @returns DeliveriesResponse Successful Response
     * @throws ApiError
     */
    public static channelDeliveryList(
        podId: string,
        channelId: string,
        messageId: string,
    ): CancelablePromise<DeliveriesResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/deliveries',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Retry Delivery
     * Try a failed or given-up send again, now. A send to a place: for who
     * wrote the line, or may change the channel -- anybody else who reads the
     * line is refused. A push to a member: theirs alone, as only they see it.
     * It is one more try: a send that fails again on its last is given up.
     * @param podId
     * @param channelId
     * @param messageId
     * @param deliveryId
     * @returns DeliveryResponse Successful Response
     * @throws ApiError
     */
    public static channelDeliveryRetry(
        podId: string,
        channelId: string,
        messageId: string,
        deliveryId: string,
    ): CancelablePromise<DeliveryResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/deliveries/{delivery_id}/retry',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
                'delivery_id': deliveryId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Line File
     * A file a line shares, for a reader of the line: read as its writer
     * reads it. Gone with the line, or once its writer can no longer read it.
     * @param podId
     * @param channelId
     * @param messageId
     * @param fileId
     * @returns binary The file's bytes
     * @throws ApiError
     */
    public static channelMessageFile(
        podId: string,
        channelId: string,
        messageId: string,
        fileId: string,
    ): CancelablePromise<Blob> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/files/{file_id}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
                'file_id': fileId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Report Line
     * Report a line to the team that runs Lemma: why, and anything to add.
     * Reporting it again replaces the reader's report. The writer is not told.
     * Not a line from somebody the reader blocked, which they are not shown
     * (422): they unblock them first.
     * @param podId
     * @param channelId
     * @param messageId
     * @param requestBody
     * @returns ChannelReportResponse Successful Response
     * @throws ApiError
     */
    public static channelMessageReport(
        podId: string,
        channelId: string,
        messageId: string,
        requestBody: ChannelReportRequest,
    ): CancelablePromise<ChannelReportResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/report',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Share Message
     * Share an agent's answer made with your own access with everybody in the
     * channel. Until then only you read it; the others are shown that it was
     * given. Yours alone to share; sharing it again changes nothing. One that
     * waited for your OK, because people outside the pod read the group, is
     * posted there now -- which an agent acting for you may not do.
     * @param podId
     * @param channelId
     * @param messageId
     * @returns ChannelMessageResponse Successful Response
     * @throws ApiError
     */
    public static channelMessageShare(
        podId: string,
        channelId: string,
        messageId: string,
    ): CancelablePromise<ChannelMessageResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/share',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * List Thread
     * A thread: its first line, and a page of its replies, oldest first
     * within it -- from the start, after `after_seq`, before `before_seq`, or
     * (`newest`) the latest.
     * @param podId
     * @param channelId
     * @param messageId
     * @param afterSeq
     * @param beforeSeq
     * @param newest The newest page of replies, rather than the first.
     * @param limit
     * @returns ThreadResponse Successful Response
     * @throws ApiError
     */
    public static channelMessageThread(
        podId: string,
        channelId: string,
        messageId: string,
        afterSeq?: (number | null),
        beforeSeq?: (number | null),
        newest: boolean = false,
        limit: number = 50,
    ): CancelablePromise<ThreadResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/thread',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'message_id': messageId,
            },
            query: {
                'after_seq': afterSeq,
                'before_seq': beforeSeq,
                'newest': newest,
                'limit': limit,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Mark Read
     * The reader has seen the timeline up to line `seq`: it never goes back,
     * and never past the newest line. Lines of the timeline naming them up to
     * it are read too; replies naming them are not -- with `thread_root_id`,
     * the reader has seen that thread up to `seq`, and what named them there is
     * read, while the timeline's `read_seq` stays where it was.
     * @param podId
     * @param channelId
     * @param requestBody
     * @returns ReadResponse Successful Response
     * @throws ApiError
     */
    public static channelRead(
        podId: string,
        channelId: string,
        requestBody: ReadRequest,
    ): CancelablePromise<ReadResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/channels/{channel_id}/read',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * List Table Grants
     * The tables the group's people outside the pod may read or add to --
     * those the caller may read themselves.
     * @param podId
     * @param channelId
     * @returns TableGrantsResponse Successful Response
     * @throws ApiError
     */
    public static channelTableGrantList(
        podId: string,
        channelId: string,
    ): CancelablePromise<TableGrantsResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/channels/{channel_id}/table-grants',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Remove Table Grant
     * The group no longer reads or adds to the table. Whoever may manage the
     * group may take it back, whether or not they can read the table.
     * @param podId
     * @param channelId
     * @param tableName
     * @returns void
     * @throws ApiError
     */
    public static channelTableGrantRemove(
        podId: string,
        channelId: string,
        tableName: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/channels/{channel_id}/table-grants/{table_name}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'table_name': tableName,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Set Table Grant
     * Give the group these columns of the table to read, and those to fill.
     *
     * Everybody in the group reads what is granted -- the people outside the
     * pod included -- through the granting member's own access. A person's act:
     * an agent or a function, which may be reading what strangers wrote in the
     * group, is refused (403).
     * @param podId
     * @param channelId
     * @param tableName
     * @param requestBody
     * @returns TableGrantResponse Successful Response
     * @throws ApiError
     */
    public static channelTableGrantSet(
        podId: string,
        channelId: string,
        tableName: string,
        requestBody: TableGrantRequest,
    ): CancelablePromise<TableGrantResponse> {
        return __request(OpenAPI, {
            method: 'PUT',
            url: '/pods/{pod_id}/channels/{channel_id}/table-grants/{table_name}',
            path: {
                'pod_id': podId,
                'channel_id': channelId,
                'table_name': tableName,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Get Inbox
     * What is new for the reader across the pod: the badges, the questions
     * waiting on them, the unread lines naming them -- newest first -- and the
     * contacts waiting on a reply.
     * @param podId
     * @returns InboxResponse Successful Response
     * @throws ApiError
     */
    public static channelInboxGet(
        podId: string,
    ): CancelablePromise<InboxResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/inbox',
            path: {
                'pod_id': podId,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
    /**
     * Search
     * Lines matching every word, newest first, in the channels the reader
     * sees -- or in one of them -- each with its rank and the words around the
     * match. An answer withheld from the reader is not found by what it said.
     * @param podId
     * @param q
     * @param channelId
     * @param kind Only channels of this kind.
     * @param senderKind Only lines said by this person: with `sender_id`.
     * @param senderId A member's user id, a contact's id or an agent's id.
     * @param since Said at or after.
     * @param until Said before.
     * @param archived Search archived channels too.
     * @param cursor
     * @param limit
     * @returns SearchResponse Successful Response
     * @throws ApiError
     */
    public static channelSearch(
        podId: string,
        q: string,
        channelId?: (string | null),
        kind?: (ChannelKind | null),
        senderKind?: (SenderKind | null),
        senderId?: (string | null),
        since?: (string | null),
        until?: (string | null),
        archived: boolean = false,
        cursor?: (string | null),
        limit: number = 30,
    ): CancelablePromise<SearchResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/search',
            path: {
                'pod_id': podId,
            },
            query: {
                'q': q,
                'channel_id': channelId,
                'kind': kind,
                'sender_kind': senderKind,
                'sender_id': senderId,
                'since': since,
                'until': until,
                'archived': archived,
                'cursor': cursor,
                'limit': limit,
            },
            errors: {
                400: `A cursor this API did not give.`,
                403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
                404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
                409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
                422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`,
            },
        });
    }
}
