/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { ApplyImportRequest } from '../models/ApplyImportRequest.js';
import type { ClaimInstallPartsRequest } from '../models/ClaimInstallPartsRequest.js';
import type { ExportStartRequest } from '../models/ExportStartRequest.js';
import type { ExportStatusResponse } from '../models/ExportStatusResponse.js';
import type { fastapi___compat__v2__Body_pod__bundle__upload } from '../models/fastapi___compat__v2__Body_pod__bundle__upload.js';
import type { ImportStartRequest } from '../models/ImportStartRequest.js';
import type { ImportStatusResponse } from '../models/ImportStatusResponse.js';
import type { InstalledBundleListResponse } from '../models/InstalledBundleListResponse.js';
import type { InstalledBundleResponse } from '../models/InstalledBundleResponse.js';
import type { OutcomeTemplateCard } from '../models/OutcomeTemplateCard.js';
import type { PluginInstallRequest } from '../models/PluginInstallRequest.js';
import type { PluginInstallResponse } from '../models/PluginInstallResponse.js';
import type { PublishStartRequest } from '../models/PublishStartRequest.js';
import type { PublishStatusResponse } from '../models/PublishStatusResponse.js';
import type { RecordInstallPartsRequest } from '../models/RecordInstallPartsRequest.js';
import type { StartLemmaRequest } from '../models/StartLemmaRequest.js';
import type { StartLemmaResponse } from '../models/StartLemmaResponse.js';
import type { UninstallBundleRequest } from '../models/UninstallBundleRequest.js';
import type { UninstallBundleResponse } from '../models/UninstallBundleResponse.js';
import type { UploadResponse } from '../models/UploadResponse.js';
import type { CancelablePromise } from '../core/CancelablePromise.js';
import { OpenAPI } from '../core/OpenAPI.js';
import { request as __request } from '../core/request.js';
export class PodBundleService {
    /**
     * Download A Bundle Archive
     * Stream a bundle archive (application/zip) by signed token. Requires an authenticated lemma user AND a valid token; not pod-scoped, so a share link works for any signed-in user. 410 if the token is invalid/expired or the archive was swept.
     * @param token Signed download token.
     * @returns any Successful Response
     * @throws ApiError
     */
    public static podBundleDownload(
        token: string,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/bundle/download',
            query: {
                'token': token,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Templates to start a Lemma from
     * The templates that ship with this server, one card each: what a Lemma made from it owns and how that is counted, its face, where its work happens, what it brings and the first lines of its plan. Start one with POST /pods/start.
     * @returns OutcomeTemplateCard Successful Response
     * @throws ApiError
     */
    public static podBundleTemplates(): CancelablePromise<Array<OutcomeTemplateCard>> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/bundle/templates',
        });
    }
    /**
     * Start a Lemma
     * Make a pod that owns something, in one transaction: the pod, what it owns, a template's own rules in its shared memory, and the chat where its agent sets itself up, opened with the caller's first message. From a template (`template`, with `due` for a finish line) it also brings the template's tables, skill and schedules, applied by a worker, and its agent starts once they are in; from the caller's own words (`outcome` and `name`) its agent starts at once. A failure leaves nothing behind. 404 for a template that is not here; 403 outside the organization; 409 when its name collides with one made at the same moment.
     * @param requestBody
     * @returns StartLemmaResponse Successful Response
     * @throws ApiError
     */
    public static podStart(
        requestBody: StartLemmaRequest,
    ): CancelablePromise<StartLemmaResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/start',
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Start Pod Export
     * Enqueue a pod export. Returns 202 with an export_id; poll the status endpoint until READY, then fetch the signed download_url.
     * @param podId
     * @param requestBody
     * @returns ExportStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundleExportStart(
        podId: string,
        requestBody: ExportStartRequest,
    ): CancelablePromise<ExportStatusResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/exports',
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
     * Get Pod Export Status
     * Poll the status of a pod export (Redis-only; 410 when expired). When READY, includes the signed download_url, its expires_at, and any data-cap warnings.
     * @param podId
     * @param exportId
     * @returns ExportStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundleExportGet(
        podId: string,
        exportId: string,
    ): CancelablePromise<ExportStatusResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/bundle/exports/{export_id}',
            path: {
                'pod_id': podId,
                'export_id': exportId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Start Pod Import
     * Import a pod bundle from a URL. kind=URL takes a lemma signed download URL (from an export, or from POST …/bundle/uploads); kind=GITHUB takes a repo (repo_url or owner+repo), fetched through the pod's `github` connector as the importer, or anonymously for a public repo, and an optional `path` to a folder inside it that holds the bundle; kind=TEMPLATE takes the name of a template that ships with Lemma (404 when there is none by that name). Returns 202 with an import_id; poll status until AWAITING_CONFIRMATION, review the plan, then apply.
     * @param podId
     * @param requestBody
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundleImportStart(
        podId: string,
        requestBody: ImportStartRequest,
    ): CancelablePromise<ImportStatusResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/imports',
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
     * Cancel Pod Import
     * Abort a running import and delete its state + staged archive.
     * @param podId
     * @param importId
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundleImportCancel(
        podId: string,
        importId: string,
    ): CancelablePromise<ImportStatusResponse> {
        return __request(OpenAPI, {
            method: 'DELETE',
            url: '/pods/{pod_id}/bundle/imports/{import_id}',
            path: {
                'pod_id': podId,
                'import_id': importId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Pod Import Status
     * Poll the status + plan of a pod import (Redis-only; 410 when expired).
     * @param podId
     * @param importId
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundleImportGet(
        podId: string,
        importId: string,
    ): CancelablePromise<ImportStatusResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/bundle/imports/{import_id}',
            path: {
                'pod_id': podId,
                'import_id': importId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Apply Pod Import
     * Apply a planned import. Requires confirm_destructive when the plan drops or alters columns, and resolved values for any required variables. Returns 202; poll the status endpoint for per-step progress.
     * @param podId
     * @param importId
     * @param requestBody
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundleImportApply(
        podId: string,
        importId: string,
        requestBody: ApplyImportRequest,
    ): CancelablePromise<ImportStatusResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/imports/{import_id}/apply',
            path: {
                'pod_id': podId,
                'import_id': importId,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Stream Pod Import Progress
     * Server-Sent Events for an import. The first frame is a full state snapshot; subsequent frames are live status/step/progress updates. The stream closes when the import reaches a terminal state or expires.
     * @param podId
     * @param importId
     * @returns any Successful Response
     * @throws ApiError
     */
    public static podBundleImportEvents(
        podId: string,
        importId: string,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/bundle/imports/{import_id}/events',
            path: {
                'pod_id': podId,
                'import_id': importId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Re-plan Pod Import
     * Re-run planning against the still-staged bundle (410 if swept).
     * @param podId
     * @param importId
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundleImportReplan(
        podId: string,
        importId: string,
    ): CancelablePromise<ImportStatusResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/imports/{import_id}/replan',
            path: {
                'pod_id': podId,
                'import_id': importId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * List Installed Bundles
     * The bundles installed in this pod, each with how many parts it brought.
     * @param podId
     * @returns InstalledBundleListResponse Successful Response
     * @throws ApiError
     */
    public static podBundleInstalledList(
        podId: string,
    ): CancelablePromise<InstalledBundleListResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/bundle/installed',
            path: {
                'pod_id': podId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Get Installed Bundle
     * One installed bundle and every part it brought: created by it, or adopted because the pod already had it, with each part's fingerprint when it was recorded, whether the pod still has it, and whether it was edited since (its fingerprint now differs).
     * @param podId
     * @param bundleKey
     * @returns InstalledBundleResponse Successful Response
     * @throws ApiError
     */
    public static podBundleInstalledGet(
        podId: string,
        bundleKey: string,
    ): CancelablePromise<InstalledBundleResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/bundle/installed/{bundle_key}',
            path: {
                'pod_id': podId,
                'bundle_key': bundleKey,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Claim Installed Bundle Parts
     * Record parts as made by this bundle (origin=created), fingerprinted now, whatever they were recorded as. The repair for a part an import kept as the pod's own when it was the bundle's -- one a failed import made, found already there by the next import of the bundle. Once claimed, an upgrade rewrites the part and sets its access, and an uninstall removes it. Name the parts, or set all_adopted to claim every part the install records as adopted. 400 names any part the pod lacks; 409 any another installed bundle made; all_adopted on a bundle not installed is 404. Writes nothing when it refuses.
     * @param podId
     * @param bundleKey
     * @param requestBody
     * @returns InstalledBundleResponse Successful Response
     * @throws ApiError
     */
    public static podBundleInstalledPartsClaim(
        podId: string,
        bundleKey: string,
        requestBody: ClaimInstallPartsRequest,
    ): CancelablePromise<InstalledBundleResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/installed/{bundle_key}/claim',
            path: {
                'pod_id': podId,
                'bundle_key': bundleKey,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Record Installed Bundle Parts
     * Record parts a bundle brought into this pod, for an import done outside the server's import job. Idempotent and additive: a part already recorded is never removed. origin=created (the import made or wrote the part) records it with its fingerprint now; origin=adopted records it only when it is not recorded yet. The server resolves each part by name and fingerprints it; 400 names any part the pod lacks. `forget` drops the records of parts no longer the bundle's (removed or detached by an upgrade); only forgetting on a bundle not installed is 404.
     * @param podId
     * @param bundleKey
     * @param requestBody
     * @returns InstalledBundleResponse Successful Response
     * @throws ApiError
     */
    public static podBundleInstalledPartsRecord(
        podId: string,
        bundleKey: string,
        requestBody: RecordInstallPartsRequest,
    ): CancelablePromise<InstalledBundleResponse> {
        return __request(OpenAPI, {
            method: 'PUT',
            url: '/pods/{pod_id}/bundle/installed/{bundle_key}/parts',
            path: {
                'pod_id': podId,
                'bundle_key': bundleKey,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Uninstall Bundle
     * Remove what this bundle made and nobody has changed since: workflows, agents, functions, and tables (with drop_data; otherwise a table is kept with its rows and detached). Kept, with the reason: parts the pod already had, parts changed since, parts another installed bundle also holds, and schedules, apps and surfaces. dry_run=true only plans. Stops at the first failure; asking again continues.
     * @param podId
     * @param bundleKey
     * @param requestBody
     * @returns UninstallBundleResponse Successful Response
     * @throws ApiError
     */
    public static podBundleInstalledUninstall(
        podId: string,
        bundleKey: string,
        requestBody: UninstallBundleRequest,
    ): CancelablePromise<UninstallBundleResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/installed/{bundle_key}/uninstall',
            path: {
                'pod_id': podId,
                'bundle_key': bundleKey,
            },
            body: requestBody,
            mediaType: 'application/json',
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Install Plugins
     * Install several plugins -- bundles in folders of GitHub repositories -- into this pod, in the order named. Returns 202 with an install_id at once; the server fetches, plans and applies each with its install page's defaults, and keeps going when nobody polls. A plugin whose page would ask a question stops before anything is applied (NEEDS_ANSWER) and the next one goes ahead. Each plugin counts as one import against the daily import limit.
     * @param podId
     * @param requestBody
     * @returns PluginInstallResponse Successful Response
     * @throws ApiError
     */
    public static podBundleInstallStart(
        podId: string,
        requestBody: PluginInstallRequest,
    ): CancelablePromise<PluginInstallResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/installs',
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
     * Get Plugin Install Status
     * Where each plugin of an install is: its state, steps done of its plan, the step running, and why it stopped. Only its starter's: anyone else gets 404.
     * @param podId
     * @param installId
     * @returns PluginInstallResponse Successful Response
     * @throws ApiError
     */
    public static podBundleInstallGet(
        podId: string,
        installId: string,
    ): CancelablePromise<PluginInstallResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/bundle/installs/{install_id}',
            path: {
                'pod_id': podId,
                'install_id': installId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Retry Failed Plugins
     * Put every FAILED plugin of the install back in the queue. One with a plan carries on from the step that failed; the steps already applied stay. One that failed before its plan was made starts over. The others are left as they are.
     * @param podId
     * @param installId
     * @returns PluginInstallResponse Successful Response
     * @throws ApiError
     */
    public static podBundleInstallRetry(
        podId: string,
        installId: string,
    ): CancelablePromise<PluginInstallResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/installs/{install_id}/retry',
            path: {
                'pod_id': podId,
                'install_id': installId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Publish Pod To GitHub
     * Publish the pod as a bundle to a GitHub repository, as the account the pod's `github` connector resolves to for the caller. Refused up front with `CONNECTION_REQUIRED` / `REAUTH_REQUIRED` (with `connect_url`) or `POD_CONNECTOR_NOT_FOUND` when there is none. Returns 202 with a publish_id; poll the status endpoint for the repo URL.
     * @param podId
     * @param requestBody
     * @returns PublishStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundlePublishStart(
        podId: string,
        requestBody: PublishStartRequest,
    ): CancelablePromise<PublishStatusResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/publishes',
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
     * Get Pod Publish Status
     * Poll the status of a pod publish (Redis-only; 410 when expired).
     * @param podId
     * @param publishId
     * @returns PublishStatusResponse Successful Response
     * @throws ApiError
     */
    public static podBundlePublishGet(
        podId: string,
        publishId: string,
    ): CancelablePromise<PublishStatusResponse> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/bundle/publishes/{publish_id}',
            path: {
                'pod_id': podId,
                'publish_id': publishId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Stream Pod Publish Progress
     * Server-Sent Events for a publish (snapshot then live frames).
     * @param podId
     * @param publishId
     * @returns any Successful Response
     * @throws ApiError
     */
    public static podBundlePublishEvents(
        podId: string,
        publishId: string,
    ): CancelablePromise<any> {
        return __request(OpenAPI, {
            method: 'GET',
            url: '/pods/{pod_id}/bundle/publishes/{publish_id}/events',
            path: {
                'pod_id': podId,
                'publish_id': publishId,
            },
            errors: {
                422: `Validation Error`,
            },
        });
    }
    /**
     * Stage A Local Bundle Upload
     * Upload a local .zip bundle and receive a signed lemma download URL to pass to POST …/bundle/imports as kind=URL. The only multipart endpoint; it stages bytes and mints a URL, nothing more.
     * @param podId
     * @param formData
     * @returns UploadResponse Successful Response
     * @throws ApiError
     */
    public static podBundleUpload(
        podId: string,
        formData: fastapi___compat__v2__Body_pod__bundle__upload,
    ): CancelablePromise<UploadResponse> {
        return __request(OpenAPI, {
            method: 'POST',
            url: '/pods/{pod_id}/bundle/uploads',
            path: {
                'pod_id': podId,
            },
            formData: formData,
            mediaType: 'multipart/form-data',
            errors: {
                422: `Validation Error`,
            },
        });
    }
}
