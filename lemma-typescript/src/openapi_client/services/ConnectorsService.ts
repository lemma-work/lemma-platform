/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { AccountCreateSchema } from '../models/AccountCreateSchema.js';
import type { AccountCredentialsUpdateSchema } from '../models/AccountCredentialsUpdateSchema.js';
import type { AccountInstallationsSchema } from '../models/AccountInstallationsSchema.js';
import type { AccountListResponseSchema } from '../models/AccountListResponseSchema.js';
import type { AccountPodUsageResponse } from '../models/AccountPodUsageResponse.js';
import type { AccountResponseSchema } from '../models/AccountResponseSchema.js';
import type { AppTriggerListResponseSchema } from '../models/AppTriggerListResponseSchema.js';
import type { AppTriggerResponseSchema } from '../models/AppTriggerResponseSchema.js';
import type { AskMembersRequest } from '../models/AskMembersRequest.js';
import type { AskMembersResponse } from '../models/AskMembersResponse.js';
import type { AuthConfigCreateSchema } from '../models/AuthConfigCreateSchema.js';
import type { AuthConfigListResponseSchema } from '../models/AuthConfigListResponseSchema.js';
import type { AuthConfigOperationsRefreshResponseSchema } from '../models/AuthConfigOperationsRefreshResponseSchema.js';
import type { AuthConfigResponseSchema } from '../models/AuthConfigResponseSchema.js';
import type { AuthConfigUpdateResponseSchema } from '../models/AuthConfigUpdateResponseSchema.js';
import type { AuthConfigUpdateSchema } from '../models/AuthConfigUpdateSchema.js';
import type { ConnectorDetailResponseSchema } from '../models/ConnectorDetailResponseSchema.js';
import type { ConnectorListResponseSchema } from '../models/ConnectorListResponseSchema.js';
import type { ConnectorSkillResponse } from '../models/ConnectorSkillResponse.js';
import type { ConnectorStatusResponse } from '../models/ConnectorStatusResponse.js';
import type { ConnectRequestInitiateSchema } from '../models/ConnectRequestInitiateSchema.js';
import type { ConnectRequestResponseSchema } from '../models/ConnectRequestResponseSchema.js';
import type { GitCredentialCreateRequest } from '../models/GitCredentialCreateRequest.js';
import type { GitCredentialResponse } from '../models/GitCredentialResponse.js';
import type { GithubInstallationHoldersSchema } from '../models/GithubInstallationHoldersSchema.js';
import type { InstallationBindSchema } from '../models/InstallationBindSchema.js';
import type { InstallationImpactResponse } from '../models/InstallationImpactResponse.js';
import type { InstallationOperationExecutionRequest } from '../models/InstallationOperationExecutionRequest.js';
import type { InstallRequestInitiateSchema } from '../models/InstallRequestInitiateSchema.js';
import type { InstallRequestResponseSchema } from '../models/InstallRequestResponseSchema.js';
import type { MessageResponseSchema } from '../models/MessageResponseSchema.js';
import type { OperationDetail } from '../models/OperationDetail.js';
import type { OperationDetailsBatchRequest } from '../models/OperationDetailsBatchRequest.js';
import type { OperationDetailsBatchResponse } from '../models/OperationDetailsBatchResponse.js';
import type { OperationDiscoverResponse } from '../models/OperationDiscoverResponse.js';
import type { OperationExecutionResponse } from '../models/OperationExecutionResponse.js';
import type { PodAccountCreateRequest } from '../models/PodAccountCreateRequest.js';
import type { PodAccountListResponse } from '../models/PodAccountListResponse.js';
import type { PodAccountResponse } from '../models/PodAccountResponse.js';
import type { PodAccountShareAsRequest } from '../models/PodAccountShareAsRequest.js';
import type { PodAccountUpdateRequest } from '../models/PodAccountUpdateRequest.js';
import type { PodConnectionsResponse } from '../models/PodConnectionsResponse.js';
import type { PodConnectorCoverage } from '../models/PodConnectorCoverage.js';
import type { PodConnectorCreateRequest } from '../models/PodConnectorCreateRequest.js';
import type { PodConnectorListResponse } from '../models/PodConnectorListResponse.js';
import type { PodConnectorResponse } from '../models/PodConnectorResponse.js';
import type { PodConnectorUpdateRequest } from '../models/PodConnectorUpdateRequest.js';
import type { PodOperationExecutionRequest } from '../models/PodOperationExecutionRequest.js';
import type { CancelablePromise } from '../core/CancelablePromise.js';
import { OpenAPI } from '../core/OpenAPI.js';
import { request as __request } from '../core/request.js';
export class ConnectorsService {
    /**
     * List Connectors
     * Get all active connectors available for connector
     * @param limit
     * @param pageToken
     * @returns ConnectorListResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorList(
        limit: number = 100,
        pageToken?: (string | null),
    ): CancelablePromise<ConnectorListResponseSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/connectors',
            query: {
                'limit': limit,
                'page_token': pageToken,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * OAuth Callback
     * Handle OAuth callback and complete account connection. This endpoint is public and uses the state parameter for security.
     *
     * A browser is redirected back into the app (303) carrying the outcome as query parameters: `connect` is one of `connected`, `install_required`, `pending_approval`, `install_received` or `error`. Pass `format=json` (or an `Accept` header of `application/json` without `text/html`) to receive the account as JSON instead.
     * @param error
     * @param format Set to `json` to receive the account instead of a redirect.
     * @returns any The connected account, when JSON was requested.
     * @throws ApiError
     */
    public static connectorOauthCallback(
        error?: (string | null),
        format?: (string | null),
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/connectors/connect-requests/oauth/callback',
            query: {
                'error': error,
                'format': format,
            },
            errors: {
                303: `Redirect back into the app with the outcome.`,
                307: `Successful Response`,
                400: `The provider rejected the authorization, or the callback carried no usable state.`,
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Connector
     * Get a specific connector by ID along with its operation catalog
     * @param connectorId
     * @returns ConnectorDetailResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorGet(
        connectorId: string,
    ): CancelablePromise<ConnectorDetailResponseSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/connectors/{connector_id}',
            path: {
                'connector_id': connectorId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Connector Skill
     * Get the skill guide markdown for a connector. Pass `kind=http` or `kind=composio` to get kind-specific instructions when the app supports both. Falls back to the generic doc if no kind-specific file exists. Returns 404 if no skill doc has been generated yet.
     * @param connectorId
     * @param kind Kind override, e.g. http or composio
     * @returns ConnectorSkillResponse Successful Response
     * @throws ApiError
     */
    public static connectorSkillGet(
        connectorId: string,
        kind?: (string | null),
    ): CancelablePromise<ConnectorSkillResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/connectors/{connector_id}/skill',
            path: {
                'connector_id': connectorId,
            },
            query: {
                'kind': kind,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Where One Of My Accounts Is Used
     * @param accountId
     * @returns AccountPodUsageResponse Successful Response
     * @throws ApiError
     */
    public static connectorAccountPods(
        accountId: string,
    ): CancelablePromise<AccountPodUsageResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/me/connectors/accounts/{account_id}/pods',
            path: {
                'account_id': accountId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Search Connector Operations Across Installs
     * Search operations across every connector installed in the org. Each hit carries the `auth_config` to execute it against, so a caller that knows what it wants to do — but not which connector provides it — needs one request instead of one per install.
     * @param organizationId
     * @param query
     * @param limit
     * @returns OperationDiscoverResponse Successful Response
     * @throws ApiError
     */
    public static connectorOperationSearch(
        organizationId: string,
        query?: (string | null),
        limit: number = 100,
    ): CancelablePromise<OperationDiscoverResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connector-operations',
            path: {
                'organization_id': organizationId,
            },
            query: {
                'query': query,
                'limit': limit,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Accounts
     * Get all connected accounts for the current user. Optionally filter by connector_id or connector_name
     * @param organizationId
     * @param connectorId
     * @param limit
     * @param pageToken
     * @returns AccountListResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAccountList(
        organizationId: string,
        connectorId?: (string | null),
        limit: number = 100,
        pageToken?: (string | null),
    ): CancelablePromise<AccountListResponseSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/accounts',
            path: {
                'organization_id': organizationId,
            },
            query: {
                'connector_id': connectorId,
                'limit': limit,
                'page_token': pageToken,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Create Account
     * Directly connect a credential-managed native account for an org auth config.
     * @param organizationId
     * @param requestBody
     * @returns AccountResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAccountCreate(
        organizationId: string,
        requestBody: AccountCreateSchema,
    ): CancelablePromise<AccountResponseSchema> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{organization_id}/connectors/accounts',
            path: {
                'organization_id': organizationId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Delete Account
     * Delete a connected account and revoke the connection
     * @param organizationId
     * @param accountId
     * @returns MessageResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAccountDelete(
        organizationId: string,
        accountId: string,
    ): CancelablePromise<MessageResponseSchema> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/organizations/{organization_id}/connectors/accounts/{account_id}',
            path: {
                'organization_id': organizationId,
                'account_id': accountId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Account
     * Get a specific account by ID
     * @param organizationId
     * @param accountId
     * @returns AccountResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAccountGet(
        organizationId: string,
        accountId: string,
    ): CancelablePromise<AccountResponseSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/accounts/{account_id}',
            path: {
                'organization_id': organizationId,
                'account_id': accountId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Update Account
     * Replace a credential-managed account's credential, keeping the account and its id. Rotating by deleting and reconnecting issues a new id and strands every schedule, surface and grant that referenced the old one.
     * @param organizationId
     * @param accountId
     * @param requestBody
     * @returns AccountResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAccountUpdate(
        organizationId: string,
        accountId: string,
        requestBody: AccountCredentialsUpdateSchema,
    ): CancelablePromise<AccountResponseSchema> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/organizations/{organization_id}/connectors/accounts/{account_id}',
            path: {
                'organization_id': organizationId,
                'account_id': accountId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Account Installations
     * Which GitHub App installations this account can reach, resolving and recording one when it is unambiguous.
     * @param organizationId
     * @param accountId
     * @param refresh Ask the provider again rather than trusting what is recorded. Editing an installation's repositories sends no callback and no reliable event, so this is how a change made on GitHub is seen.
     * @returns AccountInstallationsSchema Successful Response
     * @throws ApiError
     */
    public static connectorAccountInstallations(
        organizationId: string,
        accountId: string,
        refresh: boolean = false,
    ): CancelablePromise<AccountInstallationsSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/accounts/{account_id}/github/installations',
            path: {
                'organization_id': organizationId,
                'account_id': accountId,
            },
            query: {
                'refresh': refresh,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Bind Account Installation
     * Bind an account to one of the installations it can reach. An installation no organization holds yet needs GitHub's proof that the caller controls it: refused with `GITHUB_INSTALLATION_NOT_ADMINISTERED` (`details.reason`, `details.owner`) when GitHub says otherwise, and `GITHUB_INSTALLATION_MISSING_PERMISSION` (`details.permission`) when the installation has not granted the App `members: read`, so GitHub cannot say.
     * @param organizationId
     * @param accountId
     * @param requestBody
     * @returns AccountResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAccountBindInstallation(
        organizationId: string,
        accountId: string,
        requestBody: InstallationBindSchema,
    ): CancelablePromise<AccountResponseSchema> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{organization_id}/connectors/accounts/{account_id}/github/installations',
            path: {
                'organization_id': organizationId,
                'account_id': accountId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Auth Configs
     * @param organizationId
     * @param limit
     * @param pageToken
     * @returns AuthConfigListResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAuthConfigList(
        organizationId: string,
        limit: number = 100,
        pageToken?: (string | null),
    ): CancelablePromise<AuthConfigListResponseSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/auth-configs',
            path: {
                'organization_id': organizationId,
            },
            query: {
                'limit': limit,
                'page_token': pageToken,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Create Auth Config
     * @param organizationId
     * @param requestBody
     * @returns AuthConfigResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAuthConfigCreate(
        organizationId: string,
        requestBody: AuthConfigCreateSchema,
    ): CancelablePromise<AuthConfigResponseSchema> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{organization_id}/connectors/auth-configs',
            path: {
                'organization_id': organizationId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Delete Auth Config
     * @param organizationId
     * @param authConfigName
     * @returns boolean Successful Response
     * @throws ApiError
     */
    public static connectorAuthConfigDelete(
        organizationId: string,
        authConfigName: string,
    ): CancelablePromise<Record<string, boolean>> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Auth Config
     * @param organizationId
     * @param authConfigName
     * @returns AuthConfigResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAuthConfigGet(
        organizationId: string,
        authConfigName: string,
    ): CancelablePromise<AuthConfigResponseSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Update Auth Config
     * Update an install in place. Rotating an MCP server URL or an OAuth app no longer requires deleting the install, which cascades away every account connected to it. Accounts are never deleted here: if the change invalidates their credentials they are marked REAUTH_REQUIRED, and reconnecting updates them in place. `kind`, `connector_id` and `config_source` are immutable -- changing any of them reinterprets every stored operation and credential, so that is a new install rather than an update.
     * @param organizationId
     * @param authConfigName
     * @param requestBody
     * @returns AuthConfigUpdateResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAuthConfigUpdate(
        organizationId: string,
        authConfigName: string,
        requestBody: AuthConfigUpdateSchema,
    ): CancelablePromise<AuthConfigUpdateResponseSchema> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Refresh Auth Config Operations
     * Re-discover the operations exposed by a discovery-based install (MCP server, OpenAPI URL). Use after the upstream server changes its tools, or to retry a discovery that failed when the install was created. Answers 200 whether or not the server responded -- the install is deliberately kept either way -- so read `status`: `failed` means the server refused and the retry is still outstanding.
     * @param organizationId
     * @param authConfigName
     * @returns AuthConfigOperationsRefreshResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorAuthConfigRefreshOperations(
        organizationId: string,
        authConfigName: string,
    ): CancelablePromise<AuthConfigOperationsRefreshResponseSchema> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}/operations/refresh',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Initiate Connect Request
     * Initiate an OAuth connection request for a connector
     * @param organizationId
     * @param requestBody
     * @returns ConnectRequestResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorConnectRequestCreate(
        organizationId: string,
        requestBody: ConnectRequestInitiateSchema,
    ): CancelablePromise<ConnectRequestResponseSchema> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{organization_id}/connectors/connect-requests',
            path: {
                'organization_id': organizationId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Start Install Step
     * Start the installation leg for an account that is authorized but not yet installed, returning the URL to send the person to.
     * @param organizationId
     * @param requestBody
     * @returns InstallRequestResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorConnectRequestInstall(
        organizationId: string,
        requestBody: InstallRequestInitiateSchema,
    ): CancelablePromise<InstallRequestResponseSchema> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{organization_id}/connectors/connect-requests/install',
            path: {
                'organization_id': organizationId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Stop Using A GitHub Installation
     * This organization lets go of a GitHub App installation it holds. Other organizations holding the same installation keep theirs. Its accounts naming the installation forget it, and its schedules on it are switched off, with the reason. Only connecting through it again, or picking it on an account, takes it back, and that switches those schedules on again. Needs `org.installation.manage`.
     * @param organizationId
     * @param installationId
     * @returns MessageResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorGithubInstallationRelease(
        organizationId: string,
        installationId: string,
    ): CancelablePromise<MessageResponseSchema> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/organizations/{organization_id}/connectors/github/installations/{installation_id}',
            path: {
                'organization_id': organizationId,
                'installation_id': installationId,
            },
            errors: {
                404: `That organization does not hold that installation`,
                422: `Validation Error`,
            },
        });
    }
    /**
     * Organizations Using A GitHub Installation
     * Every Lemma organization holding this GitHub App installation, for an admin of it on GitHub: its GitHub user, or an admin of the GitHub organization it is installed on. GitHub is asked with `account_id`'s token; anyone else is refused.
     * @param organizationId
     * @param installationId
     * @param accountId A GitHub account of yours in this organization. GitHub is asked, with its token, whether you administer the installation.
     * @returns GithubInstallationHoldersSchema Successful Response
     * @throws ApiError
     */
    public static connectorGithubInstallationHolders(
        organizationId: string,
        installationId: string,
        accountId: string,
    ): CancelablePromise<GithubInstallationHoldersSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/github/installations/{installation_id}/holders',
            path: {
                'organization_id': organizationId,
                'installation_id': installationId,
            },
            query: {
                'account_id': accountId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * End An Organization's Use Of A GitHub Installation
     * An admin of this GitHub App installation on GitHub ends one Lemma organization's use of it, without uninstalling the App: that organization's accounts forget it and its schedules on it are switched off; every other organization keeps its own. GitHub is asked with `account_id`'s token. The organization can connect it again only on fresh proof.
     * @param organizationId
     * @param installationId
     * @param holderOrganizationId
     * @param accountId A GitHub account of yours in this organization. GitHub is asked, with its token, whether you administer the installation.
     * @returns MessageResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorGithubInstallationRevokeHolder(
        organizationId: string,
        installationId: string,
        holderOrganizationId: string,
        accountId: string,
    ): CancelablePromise<MessageResponseSchema> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/organizations/{organization_id}/connectors/github/installations/{installation_id}/holders/{holder_organization_id}',
            path: {
                'organization_id': organizationId,
                'installation_id': installationId,
                'holder_organization_id': holderOrganizationId,
            },
            query: {
                'account_id': accountId,
            },
            errors: {
                404: `That organization does not hold that installation`,
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Connector Status
     * @param organizationId
     * @returns ConnectorStatusResponse Successful Response
     * @throws ApiError
     */
    public static connectorStatusGet(
        organizationId: string,
    ): CancelablePromise<ConnectorStatusResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/status',
            path: {
                'organization_id': organizationId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Discover Connector Operations
     * @param organizationId
     * @param authConfigName
     * @param query
     * @param limit
     * @returns OperationDiscoverResponse Successful Response
     * @throws ApiError
     */
    public static connectorOperationDiscover(
        organizationId: string,
        authConfigName: string,
        query?: (string | null),
        limit: number = 100,
    ): CancelablePromise<OperationDiscoverResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/{auth_config_name}/operations',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
            },
            query: {
                'query': query,
                'limit': limit,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Connector Operation Details In Batch
     * @param organizationId
     * @param authConfigName
     * @param requestBody
     * @returns OperationDetailsBatchResponse Successful Response
     * @throws ApiError
     */
    public static connectorOperationDetailsBatch(
        organizationId: string,
        authConfigName: string,
        requestBody: OperationDetailsBatchRequest,
    ): CancelablePromise<OperationDetailsBatchResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{organization_id}/connectors/{auth_config_name}/operations/details',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Connector Operation Details
     * @param organizationId
     * @param authConfigName
     * @param operationName
     * @returns OperationDetail Successful Response
     * @throws ApiError
     */
    public static connectorOperationDetail(
        organizationId: string,
        authConfigName: string,
        operationName: string,
    ): CancelablePromise<OperationDetail> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/{auth_config_name}/operations/{operation_name}',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
                'operation_name': operationName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * @deprecated
     * Execute Connector Operation (deprecated)
     * Deprecated: use `pod.connector.operation.execute`. Still served, through the connectors the caller's pod declares for this installation; a person outside any pod uses their own account.
     * @param organizationId
     * @param authConfigName
     * @param operationName
     * @param requestBody
     * @returns OperationExecutionResponse Successful Response
     * @throws ApiError
     */
    public static connectorOperationExecute(
        organizationId: string,
        authConfigName: string,
        operationName: string,
        requestBody: InstallationOperationExecutionRequest,
    ): CancelablePromise<OperationExecutionResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/organizations/{organization_id}/connectors/{auth_config_name}/operations/{operation_name}/execute',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
                'operation_name': operationName,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Connector Triggers
     * @param organizationId
     * @param authConfigName
     * @param search
     * @param limit
     * @returns AppTriggerListResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorTriggerList(
        organizationId: string,
        authConfigName: string,
        search?: (string | null),
        limit: number = 100,
    ): CancelablePromise<AppTriggerListResponseSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/{auth_config_name}/triggers',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
            },
            query: {
                'search': search,
                'limit': limit,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Connector Trigger
     * @param organizationId
     * @param authConfigName
     * @param triggerName
     * @returns AppTriggerResponseSchema Successful Response
     * @throws ApiError
     */
    public static connectorTriggerGet(
        organizationId: string,
        authConfigName: string,
        triggerName: string,
    ): CancelablePromise<AppTriggerResponseSchema> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/connectors/{auth_config_name}/triggers/{trigger_name}',
            path: {
                'organization_id': organizationId,
                'auth_config_name': authConfigName,
                'trigger_name': triggerName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * What Removing An Installation Would Stop
     * Accounts, pod accounts and pod connectors on the installation, and the surfaces, schedules and MCP event subscriptions that run through them: organization-wide counts, and per pod for the pods the caller can open. If the second half cannot be read just now the first is still returned, with `complete: false`.
     * @param organizationId
     * @param authConfigId
     * @returns InstallationImpactResponse Successful Response
     * @throws ApiError
     */
    public static connectorInstallationImpact(
        organizationId: string,
        authConfigId: string,
    ): CancelablePromise<InstallationImpactResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/organizations/{organization_id}/installations/{auth_config_id}/impact',
            path: {
                'organization_id': organizationId,
                'auth_config_id': authConfigId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * My Connections Here
     * One row per pod connector, judged for the caller: whose account a call by them runs as (`runs_as`), and what they can do about it (`me.standing`: ready, install, connect, use_existing, reconnect, waiting or not_allowed). `install` is GitHub's: the account in use reaches no GitHub App installation this organization holds, and `me.github` says why and who can fix it. `coverage` is filled for PER_MEMBER connectors when the caller may manage the pod's connectors; `github_bot` names the organization's GitHub App installations an APP connector can use. It declares no connector and adds no account. For a GitHub account the caller owns it asks GitHub where the account stands, as the account page does, and may bind the installation it reaches to the organization when GitHub says the caller administers it and they may install apps here. For anyone else's account it binds no new installation; it may record on the account one the organization already holds and the account's token reaches.
     * @param podId
     * @returns PodConnectionsResponse Successful Response
     * @throws ApiError
     */
    public static podConnectionList(
        podId: string,
    ): CancelablePromise<PodConnectionsResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/connections',
            path: {
                'pod_id': podId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Accounts In Use In The Pod
     * @param podId
     * @returns PodAccountListResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorAccountList(
        podId: string,
    ): CancelablePromise<PodAccountListResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/connector-accounts',
            path: {
                'pod_id': podId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Add One Of Your Accounts To The Pod
     * Use one of your organization accounts in this pod. The pod's per-member connector for its installation is reused or declared, and the account becomes your default here when you have none. A pod app's page may add one only as PERSONAL, for your own calls: sharing it is yours to do in Lemma.
     * @param podId
     * @param requestBody
     * @returns PodAccountResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorAccountAdd(
        podId: string,
        requestBody: PodAccountCreateRequest,
    ): CancelablePromise<PodAccountResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/connector-accounts',
            path: {
                'pod_id': podId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Remove An Account From The Pod
     * @param podId
     * @param podAccountId
     * @returns void
     * @throws ApiError
     */
    public static podConnectorAccountRemove(
        podId: string,
        podAccountId: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/connector-accounts/{pod_account_id}',
            path: {
                'pod_id': podId,
                'pod_account_id': podAccountId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Share Or Withdraw Your Account In The Pod
     * @param podId
     * @param podAccountId
     * @param requestBody
     * @returns PodAccountResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorAccountUpdate(
        podId: string,
        podAccountId: string,
        requestBody: PodAccountUpdateRequest,
    ): CancelablePromise<PodAccountResponse> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/pods/{pod_id}/connector-accounts/{pod_account_id}',
            path: {
                'pod_id': podId,
                'pod_account_id': podAccountId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Share Your Account As A Pod Connector
     * Owner only, and the caller must also manage the pod's connectors: share this pod account with the pod (if it is still yours alone) and run the SHARED connector `slug` as it -- pointing the existing one, switching the pod's PER_MEMBER or APP connector of that slug on the same installation to SHARED, or declaring it. Checked in full before anything changes, and done in one transaction: a refusal leaves the account and the connector as they were.
     * @param podId
     * @param podAccountId
     * @param requestBody
     * @returns PodConnectorResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorAccountShareAs(
        podId: string,
        podAccountId: string,
        requestBody: PodAccountShareAsRequest,
    ): CancelablePromise<PodConnectorResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/connector-accounts/{pod_account_id}/share-as',
            path: {
                'pod_id': podId,
                'pod_account_id': podAccountId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Pod Connectors
     * @param podId
     * @returns PodConnectorListResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorList(
        podId: string,
    ): CancelablePromise<PodConnectorListResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/connectors',
            path: {
                'pod_id': podId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Declare A Pod Connector
     * Declare a connector by an organization installation (`auth_config_id`) or by a catalog connector (`connector_id`): its organization default, or Lemma's own app for it installed now when the organization has none and the caller may install connectors. `slug` defaults to the installation's name; `mode` to PER_MEMBER. `mode: APP` (GitHub only, no shared account, POD visibility) acts as the organization's GitHub App, nobody's account: it needs only `pod.connector.manage`, from an app's page too, and its slug defaults to `github`, else `github-bot`.
     * @param podId
     * @param requestBody
     * @returns PodConnectorResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorCreate(
        podId: string,
        requestBody: PodConnectorCreateRequest,
    ): CancelablePromise<PodConnectorResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/connectors',
            path: {
                'pod_id': podId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Remove Pod Connector
     * @param podId
     * @param slug
     * @returns void
     * @throws ApiError
     */
    public static podConnectorDelete(
        podId: string,
        slug: string,
    ): CancelablePromise<void> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/connectors/{slug}',
            path: {
                'pod_id': podId,
                'slug': slug,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Pod Connector
     * @param podId
     * @param slug
     * @returns PodConnectorResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorGet(
        podId: string,
        slug: string,
    ): CancelablePromise<PodConnectorResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/connectors/{slug}',
            path: {
                'pod_id': podId,
                'slug': slug,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Update Pod Connector
     * @param podId
     * @param slug
     * @param requestBody
     * @returns PodConnectorResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorUpdate(
        podId: string,
        slug: string,
        requestBody: PodConnectorUpdateRequest,
    ): CancelablePromise<PodConnectorResponse> {
        return __request(OpenAPI, {
            method: 'PATCH',
            url: '/pods/{pod_id}/connectors/{slug}',
            path: {
                'pod_id': podId,
                'slug': slug,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Ask Members To Connect
     * Post one line, "This pod uses <connector> — connect yours: <connect_url>", in the own channel of each member a PER_MEMBER connector is waiting on (as `coverage` counts them). A member is asked about one connector at most once a day; those asked already are returned as `asked_recently`, and those whose line could not be posted, or whose last ask could not be checked, as `not_asked`.
     * @param podId
     * @param slug
     * @param requestBody
     * @returns AskMembersResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorAskMembers(
        podId: string,
        slug: string,
        requestBody?: (AskMembersRequest | null),
    ): CancelablePromise<AskMembersResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/connectors/{slug}/ask-members',
            path: {
                'pod_id': podId,
                'slug': slug,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Who A Per-Member Connector Is Waiting On
     * For someone who may manage the pod's connectors: of the members who may use this PER_MEMBER connector, how many have connected a working account, and who has not. Viewers, and anyone a RESTRICTED connector leaves out, are not counted. Asked for one connector at a time, because it weighs each member's own access; listings leave it out.
     * @param podId
     * @param slug
     * @returns PodConnectorCoverage Successful Response
     * @throws ApiError
     */
    public static podConnectorCoverage(
        podId: string,
        slug: string,
    ): CancelablePromise<PodConnectorCoverage> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/connectors/{slug}/coverage',
            path: {
                'pod_id': podId,
                'slug': slug,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get An App Git Token For One Repository
     * For a connector that acts as the organization's GitHub App: an installation token on one repository, to read code or (with `write`) to push and open pull requests, lasting at most an hour. The installation is the one the organization holds on the repository's owner. A sandbox's git asks for it on every fetch and push. Typed refusals: `GIT_CREDENTIAL_APP_ONLY` (the connector runs as a person's account), `GIT_CREDENTIALS_REPOSITORY_INVALID`, `APP_NOT_INSTALLED`, `GITHUB_APP_UNAVAILABLE`.
     * @param podId
     * @param slug
     * @param requestBody
     * @returns GitCredentialResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorGitCredentialCreate(
        podId: string,
        slug: string,
        requestBody: GitCredentialCreateRequest,
    ): CancelablePromise<GitCredentialResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/connectors/{slug}/git-credential',
            path: {
                'pod_id': podId,
                'slug': slug,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Discover Pod Connector Operations
     * @param podId
     * @param slug
     * @param query
     * @param limit
     * @returns OperationDiscoverResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorOperationList(
        podId: string,
        slug: string,
        query?: (string | null),
        limit: number = 100,
    ): CancelablePromise<OperationDiscoverResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/connectors/{slug}/operations',
            path: {
                'pod_id': podId,
                'slug': slug,
            },
            query: {
                'query': query,
                'limit': limit,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Pod Connector Operation
     * @param podId
     * @param slug
     * @param operationName
     * @returns OperationDetail Successful Response
     * @throws ApiError
     */
    public static podConnectorOperationGet(
        podId: string,
        slug: string,
        operationName: string,
    ): CancelablePromise<OperationDetail> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/connectors/{slug}/operations/{operation_name}',
            path: {
                'pod_id': podId,
                'slug': slug,
                'operation_name': operationName,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Execute Pod Connector Operation
     * Run an operation through a pod connector. The account it runs as is decided by the connector: the caller's own for a PER_MEMBER connector, the shared one for a SHARED connector, the organization's GitHub App for an APP connector (whatever `act_as` says; the installation is picked by the payload's `owner`, `org`, or the owner half of `repository`). Typed refusals: `CONNECTION_REQUIRED` and `REAUTH_REQUIRED` (with `connect_url`), `CONNECTOR_NEEDS_ACCOUNT`, `CONNECTOR_UNAVAILABLE`; with `act_as: app`, `APP_IDENTITY_FUNCTIONS_ONLY` and `APP_IDENTITY_UNAVAILABLE`; on APP, `APP_NOT_INSTALLED`, `APP_INSTALLATION_UNPROVEN` (installed on that owner, but an admin of it has to bind the installation), `APP_INSTALLATION_AMBIGUOUS` and `APP_IDENTITY_UNAVAILABLE` with `details.reason: user_only_operation`.
     * @param podId
     * @param slug
     * @param operationName
     * @param requestBody
     * @returns OperationExecutionResponse Successful Response
     * @throws ApiError
     */
    public static podConnectorOperationExecute(
        podId: string,
        slug: string,
        operationName: string,
        requestBody: PodOperationExecutionRequest,
    ): CancelablePromise<OperationExecutionResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/connectors/{slug}/operations/{operation_name}/execute',
            path: {
                'pod_id': podId,
                'slug': slug,
                'operation_name': operationName,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
}
