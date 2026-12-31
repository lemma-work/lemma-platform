/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { AccountDeletionRequest } from '../models/AccountDeletionRequest.js';
import type { AccountDeletionResponse } from '../models/AccountDeletionResponse.js';
import type { EmailDeliveryStatusResponse } from '../models/EmailDeliveryStatusResponse.js';
import type { EmailDeliveryTestResponse } from '../models/EmailDeliveryTestResponse.js';
import type { FirstWorkspaceRequest } from '../models/FirstWorkspaceRequest.js';
import type { FirstWorkspaceResponse } from '../models/FirstWorkspaceResponse.js';
import type { SharedChatMemoryRequest } from '../models/SharedChatMemoryRequest.js';
import type { UserProfileRequest } from '../models/UserProfileRequest.js';
import type { UserResponse } from '../models/UserResponse.js';
import type { WorkAnswerRequest } from '../models/WorkAnswerRequest.js';
import type { CancelablePromise } from '../core/CancelablePromise.js';
import { OpenAPI } from '../core/OpenAPI.js';
import { request as __request } from '../core/request.js';
export class UsersService {
    /**
     * Delete Current User
     * Delete the signed-in person's account, for good. Their profile is erased, they leave every organization, and organizations nobody else is in are deleted with their pods. Work shared with others stays, shown as by "Deleted user". From the answer on, no token the person holds opens anything, this request's included; their sessions and login are removed within moments, after which the address can sign up again. A client should discard its tokens on success. A request for an account already deleted is refused 403 ACCOUNT_INACTIVE before it reaches here. Refused with 409 ACCOUNT_DELETION_SOLE_OWNER while the person is the only owner of an organization others are still in, and with 409 and the billing provider's code while something they pay for stands in the way.
     * @param requestBody
     * @returns AccountDeletionResponse Successful Response
     * @throws ApiError
     */
    public static userCurrentDelete(
        requestBody: AccountDeletionRequest,
    ): CancelablePromise<AccountDeletionResponse> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/users/me',
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                400: `ACCOUNT_DELETION_CONFIRMATION_MISMATCH: the typed address is not this account's. Nothing changed.`,
                403: `ACCOUNT_INACTIVE: the account was already deleted, or switched off.`,
                409: `ACCOUNT_DELETION_SOLE_OWNER (details.organizations names them), or the billing provider's code. Nothing changed.`,
                422: `Validation Error`,
                503: `ACCOUNT_DELETION_UNAVAILABLE: this deployment bills and has no billing guard. Nothing changed.`,
            },
        });
    }
    /**
     * Get Current User
     * Get the current authenticated user's information
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    public static userCurrentGet(): CancelablePromise<UserResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/users/me',
        });
    }
    /**
     * Get Email Delivery Status
     * Whether this local installation can send email. Local installations only; 404 elsewhere.
     * @returns EmailDeliveryStatusResponse Successful Response
     * @throws ApiError
     */
    public static userEmailDeliveryGet(): CancelablePromise<EmailDeliveryStatusResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/users/me/email-delivery',
        });
    }
    /**
     * Send A Test Email
     * Send a short test email to the signed-in user's own address with this installation's email settings. Local installations only; 404 elsewhere.
     * @returns EmailDeliveryTestResponse Successful Response
     * @throws ApiError
     */
    public static userEmailDeliveryTest(): CancelablePromise<EmailDeliveryTestResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/users/me/email-delivery/test',
            errors: {
                429: `Too many test emails; see Retry-After`,
            },
        });
    }
    /**
     * Ensure The Current User Has A Workspace
     * Put the current user in an organization, making one if they belong to none, and say which Lemma they land in. Pending invitations are accepted first, then an organization they already belong to is used, then their company's organization open to their verified work domain is joined; otherwise one is made, with a Lemma everyone in it shares. Safe to repeat: a second call makes nothing new.
     * @param requestBody
     * @returns FirstWorkspaceResponse Successful Response
     * @throws ApiError
     */
    public static usersEnsureFirstWorkspace(
        requestBody?: (FirstWorkspaceRequest | null),
    ): CancelablePromise<FirstWorkspaceResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/users/me/first-workspace',
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get User Profile
     * Get the current user's profile
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    public static userProfileGet(): CancelablePromise<UserResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/users/me/profile',
        });
    }
    /**
     * Create or Update Profile
     * Create or update the current user's profile
     * @param requestBody
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    public static userProfileUpsert(
        requestBody: UserProfileRequest,
    ): CancelablePromise<UserResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/users/me/profile',
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Set Whether Shared Chats Use Your Memory
     * Whether agents answering the current user in a group or channel other people read may use what they remember about them. Off until turned on. Their own chats always use it. Returns the user.
     * @param requestBody
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    public static usersSharedChatMemorySet(
        requestBody: SharedChatMemoryRequest,
    ): CancelablePromise<UserResponse> {
        return __request(OpenAPI, {
            method: 'PUT',
            url: '/users/me/shared-chat-memory',
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Say What The Current User Does
     * Keep what the current user said they do, replacing any earlier answer, and return the user with it. Asked once, at their first start: an answer with no jobs and no `other` records that they skipped, so they are not asked again. Leaves every other preference as it was.
     * @param requestBody
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    public static usersWorkSet(
        requestBody: WorkAnswerRequest,
    ): CancelablePromise<UserResponse> {
        return __request(OpenAPI, {
            method: 'PUT',
            url: '/users/me/work',
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
}
