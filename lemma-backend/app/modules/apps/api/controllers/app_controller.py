"""App API controller."""

import re
from io import BytesIO
from typing import Optional
from uuid import UUID

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
    status,
)
from fastapi.responses import Response, StreamingResponse

from app.core.api.content_encoding import file_if_none_match
from app.core.api.dependencies import CurrentUser
from app.core.api.pagination import parse_uuid_page_token
from app.core.api.streaming_multipart import (
    MultipartFileLimit,
    stream_multipart_form,
    streaming_multipart_openapi,
)
from app.core.authorization.dependencies import PodContextDep, require_pod_membership
from app.core.helpers.slug import normalize_resource_name
from app.core.ports.widget_content import WidgetSourceUnavailable
from app.modules.apps.api.asset_response import app_asset_response
from app.modules.apps.config import apps_settings
from app.modules.apps.api.dependencies import (
    AppServiceDep,
    AppUseCasesDep,
    WidgetContentReaderDep,
)
from app.modules.apps.api.schemas.app_schemas import (
    MAX_RELEASE_PAGE_SIZE,
    CreateAppFromWidgetRequest,
    CreateAppRequest,
    AppBundleUploadResponse,
    AppDetailResponse,
    AppListResponse,
    AppMessageResponse,
    AppReleaseListResponse,
    AppReleaseResponse,
    UpdateAppRequest,
)
from app.modules.apps.domain.entities import (
    AppEntity,
    AppUpdateEntity,
)

router = APIRouter(
    prefix="/pods/{pod_id}/apps",
    tags=["Apps"],
    redirect_slashes=False,
)

ZIP_FILE_RESPONSE: dict[int | str, dict[str, object]] = {
    200: {
        "description": "Zip archive bytes",
        "content": {
            "application/octet-stream": {
                "schema": {"type": "string", "format": "binary"}
            }
        },
    }
}


def _archive_disposition(app_name: str, archive_kind: str) -> str:
    """A `Content-Disposition` for an app archive, built from a sanitized name.

    `app_name` is a path parameter, and the header used to interpolate it raw:
    the app is only looked up later, inside the use case, so the header trusted
    something the request had not yet been shown to name. Names are normalized
    at create time and pod membership gates the route, so nothing hostile should
    reach here -- but a header built out of an unvalidated path segment is the
    pattern, not the reachability, that is worth not having.
    """
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", app_name)[:100] or "app"
    return f'attachment; filename="{safe}-{archive_kind}.zip"'


async def _app_detail_response(ctx: PodContextDep, app: AppEntity) -> AppDetailResponse:
    _ = ctx
    return AppDetailResponse.model_validate(app)


def _release_response(entry, *, app_public_slug: str) -> AppReleaseResponse:
    release = entry.release
    return AppReleaseResponse(
        id=release.id,
        app_id=release.app_id,
        release_number=release.release_number,
        version=release.version,
        label=release.label,
        created_by=release.created_by,
        created_at=release.created_at,
        is_live=entry.is_live,
        has_source=release.source_archive_path is not None,
        pruned_at=release.pruned_at,
        app_public_slug=app_public_slug,
    )


@router.post(
    "",
    response_model=AppDetailResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="app.create",
    summary="Create App",
)
async def create_app(
    pod_id: UUID,
    data: CreateAppRequest,
    app_service: AppServiceDep,
    user: CurrentUser,
    ctx: PodContextDep,
) -> AppDetailResponse:
    entity_data = {
        "pod_id": pod_id,
        "user_id": user.id,
        "name": normalize_resource_name(data.name),
        "public_slug": data.public_slug or data.name,
        "description": data.description,
    }
    if data.visibility is not None:
        entity_data["visibility"] = data.visibility
    entity = AppEntity(**entity_data)
    app = await app_service.create_app_with_context(entity, user.id, ctx=ctx)
    return await _app_detail_response(ctx, app)


@router.post(
    "/from-widget",
    response_model=AppDetailResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="app.create_from_widget",
    summary="Save Widget As App",
)
async def create_app_from_widget(
    pod_id: UUID,
    data: CreateAppFromWidgetRequest,
    app_service: AppServiceDep,
    reader: WidgetContentReaderDep,
    user: CurrentUser,
    ctx: PodContextDep,
) -> AppDetailResponse:
    """Promote a conversation widget into a persisted app.

    The widget and the app share one source artifact at two lifecycle stages. This
    fetches the stored fragment, preserves it, and deploys it in the standalone
    document wrapper (without conversation-only padding or height messaging).
    """
    artifact = await reader.get_widget(data.conversation_id, data.tool_call_id)
    if artifact is None or artifact.pod_id != pod_id:
        raise HTTPException(status_code=404, detail="Widget not found")

    # A widget kept in a pod file is promoted from what that file says now, read
    # as the person promoting it. An app is a copy taken at this moment, not a
    # live view of the file — editing the file afterwards changes the widget and
    # leaves the app where it was, which is what "promote" has always meant here.
    try:
        artifact = await reader.resolve(artifact, ctx)
    except WidgetSourceUnavailable as missing:
        raise HTTPException(status_code=404, detail=str(missing)) from missing

    app = await app_service.create_app_from_widget(
        pod_id,
        user.id,
        artifact=artifact,
        name=data.name,
        public_slug=data.public_slug,
        description=data.description,
        visibility=data.visibility,
        ctx=ctx,
    )
    return await _app_detail_response(ctx, app)


@router.get(
    "",
    response_model=AppListResponse,
    status_code=status.HTTP_200_OK,
    operation_id="app.list",
    summary="List Apps",
    dependencies=[require_pod_membership("list apps", enumerates=True)],
)
async def list_apps(
    pod_id: UUID,
    app_service: AppServiceDep,
    user: CurrentUser,
    ctx: PodContextDep,
    limit: int = Query(default=100, ge=1, le=1000),
    page_token: Optional[str] = Query(default=None),
) -> AppListResponse:
    parse_uuid_page_token(page_token)

    apps, next_cursor = await app_service.list_apps(
        pod_id,
        user.id,
        limit,
        page_token,
        ctx=ctx,
    )
    return AppListResponse(
        items=[AppDetailResponse.model_validate(app) for app in apps],
        limit=limit,
        next_page_token=next_cursor,
    )


@router.get(
    "/{app_name}",
    response_model=AppDetailResponse,
    status_code=status.HTTP_200_OK,
    operation_id="app.get",
    dependencies=[require_pod_membership("read an app")],
    summary="Get App",
)
async def get_app(
    pod_id: UUID,
    app_name: str,
    app_service: AppServiceDep,
    user: CurrentUser,
    ctx: PodContextDep,
) -> AppDetailResponse:
    app = await app_service.get_app_by_name(
        pod_id,
        app_name,
        user.id,
        raise_not_found=True,
        ctx=ctx,
    )
    return await _app_detail_response(ctx, app)


@router.patch(
    "/{app_name}",
    response_model=AppDetailResponse,
    status_code=status.HTTP_200_OK,
    operation_id="app.update",
    summary="Update App",
)
async def update_app(
    pod_id: UUID,
    app_name: str,
    data: UpdateAppRequest,
    app_service: AppServiceDep,
    user: CurrentUser,
    ctx: PodContextDep,
) -> AppDetailResponse:
    app = await app_service.update_app(
        pod_id,
        app_name,
        AppUpdateEntity(
            description=data.description,
            public_slug=data.public_slug,
            visibility=data.visibility,
        ),
        user.id,
        ctx=ctx,
    )
    return await _app_detail_response(ctx, app)


@router.delete(
    "/{app_name}",
    response_model=AppMessageResponse,
    status_code=status.HTTP_200_OK,
    operation_id="app.delete",
    summary="Delete App",
)
async def delete_app(
    pod_id: UUID,
    app_name: str,
    user: CurrentUser,
    request: Request,
    use_cases: AppUseCasesDep,
) -> AppMessageResponse:
    await use_cases.delete_app(
        pod_id=pod_id, app_name=app_name, request=request, user_id=user.id
    )
    return AppMessageResponse(message=f"App {app_name} deleted successfully")


@router.post(
    "/{app_name}/bundle",
    response_model=AppBundleUploadResponse,
    status_code=status.HTTP_200_OK,
    operation_id="app.bundle.upload",
    summary="Upload App Bundle",
    openapi_extra=streaming_multipart_openapi(
        "AppBundleUploadRequest",
        properties={
            "source_archive": {
                "anyOf": [
                    {
                        "type": "string",
                        "format": "binary",
                        "contentMediaType": "application/octet-stream",
                    },
                    {"type": "null"},
                ],
                "title": "Source Archive",
            },
            "dist_archive": {
                "anyOf": [
                    {
                        "type": "string",
                        "format": "binary",
                        "contentMediaType": "application/octet-stream",
                    },
                    {"type": "null"},
                ],
                "title": "Dist Archive",
            },
        },
    ),
)
async def upload_app_bundle(
    request: Request,
    pod_id: UUID,
    app_name: str,
    user: CurrentUser,
    use_cases: AppUseCasesDep,
) -> AppBundleUploadResponse:
    async with stream_multipart_form(
        request,
        file_limits={
            "source_archive": MultipartFileLimit(
                max_bytes=apps_settings.app_source_archive_max_bytes,
                label="source archive",
            ),
            "dist_archive": MultipartFileLimit(
                max_bytes=apps_settings.app_dist_archive_max_bytes,
                label="dist archive",
            ),
        },
        combined_max_bytes=apps_settings.app_bundle_upload_max_bytes,
    ) as form:
        source_staged = form.file("source_archive")
        dist_staged = form.file("dist_archive")
        app = await use_cases.upload_bundle(
            pod_id=pod_id,
            app_name=app_name,
            request=request,
            user_id=user.id,
            source_archive_bytes=source_staged.path if source_staged else None,
            dist_archive_bytes=dist_staged.path if dist_staged else None,
        )
    return AppBundleUploadResponse(
        message="Bundle uploaded successfully",
        app=AppDetailResponse.model_validate(app),
    )


@router.get(
    "/{app_name}/releases",
    response_model=AppReleaseListResponse,
    status_code=status.HTTP_200_OK,
    operation_id="app.release.list",
    summary="List App Releases",
)
async def list_app_releases(
    pod_id: UUID,
    app_name: str,
    user: CurrentUser,
    request: Request,
    use_cases: AppUseCasesDep,
    limit: int = Query(
        default=50,
        ge=1,
        le=MAX_RELEASE_PAGE_SIZE,
        description=(
            "Max releases to return, up to "
            f"{MAX_RELEASE_PAGE_SIZE}. Page beyond that with `page_token`."
        ),
    ),
    page_token: str | None = Query(
        default=None,
        description="`next_page_token` from the previous page.",
    ),
) -> AppReleaseListResponse:
    history = await use_cases.list_releases(
        pod_id=pod_id,
        app_name=app_name,
        request=request,
        user_id=user.id,
        limit=limit,
        cursor=parse_uuid_page_token(page_token),
    )
    return AppReleaseListResponse(
        items=[
            _release_response(entry, app_public_slug=history.app_public_slug)
            for entry in history.items
        ],
        next_page_token=history.next_page_token,
    )


@router.post(
    "/{app_name}/releases/{release_ref}/promote",
    response_model=AppDetailResponse,
    status_code=status.HTTP_200_OK,
    operation_id="app.release.promote",
    summary="Promote App Release",
    description=(
        "Make an existing release the one this app serves. The release keeps its "
        "bytes; only the app's current-release pointer moves."
    ),
)
async def promote_app_release(
    pod_id: UUID,
    app_name: str,
    release_ref: str,
    user: CurrentUser,
    request: Request,
    use_cases: AppUseCasesDep,
    app_service: AppServiceDep,
    ctx: PodContextDep,
) -> AppDetailResponse:
    await use_cases.promote_release(
        pod_id=pod_id,
        app_name=app_name,
        release_ref=release_ref,
        request=request,
        user_id=user.id,
    )
    app = await app_service.get_app_by_name(
        pod_id, app_name, user.id, raise_not_found=True, ctx=ctx
    )
    return await _app_detail_response(ctx, app)


@router.get(
    "/{app_name}/assets",
    status_code=status.HTTP_200_OK,
    operation_id="app.asset.root.get",
    dependencies=[require_pod_membership("read an app")],
    summary="Get App Root Asset",
)
async def get_app_root_asset(
    request: Request,
    pod_id: UUID,
    app_name: str,
    user: CurrentUser,
    use_cases: AppUseCasesDep,
) -> Response:
    asset = await use_cases.serve_asset(
        pod_id=pod_id,
        app_name=app_name,
        request=request,
        user_id=user.id,
        asset_path=None,
        request_etag=file_if_none_match(request),
    )
    return await app_asset_response(request, asset, sandboxed=True)


@router.get(
    "/{app_name}/assets/{asset_path:path}",
    status_code=status.HTTP_200_OK,
    operation_id="app.asset.get",
    dependencies=[require_pod_membership("read an app")],
    summary="Get App Asset",
)
async def get_app_asset(
    request: Request,
    pod_id: UUID,
    app_name: str,
    asset_path: str,
    user: CurrentUser,
    use_cases: AppUseCasesDep,
) -> Response:
    asset = await use_cases.serve_asset(
        pod_id=pod_id,
        app_name=app_name,
        request=request,
        user_id=user.id,
        asset_path=asset_path,
        request_etag=file_if_none_match(request),
    )
    return await app_asset_response(request, asset, sandboxed=True)


@router.get(
    "/{app_name}/source/archive",
    status_code=status.HTTP_200_OK,
    operation_id="app.source.archive.get",
    summary="Download App Source Archive",
    response_class=StreamingResponse,
    responses=ZIP_FILE_RESPONSE,
    dependencies=[require_pod_membership("download an app's source")],
)
async def download_app_source_archive(
    pod_id: UUID,
    app_name: str,
    user: CurrentUser,
    request: Request,
    use_cases: AppUseCasesDep,
):
    archive = await use_cases.download_source_archive(
        pod_id=pod_id, app_name=app_name, request=request, user_id=user.id
    )
    return StreamingResponse(
        BytesIO(archive),
        media_type="application/zip",
        headers={"Content-Disposition": _archive_disposition(app_name, "source")},
    )


@router.get(
    "/{app_name}/dist/archive",
    status_code=status.HTTP_200_OK,
    operation_id="app.dist.archive.get",
    summary="Download App Dist Archive",
    response_class=StreamingResponse,
    responses=ZIP_FILE_RESPONSE,
    dependencies=[require_pod_membership("download an app's build")],
)
async def download_app_dist_archive(
    pod_id: UUID,
    app_name: str,
    user: CurrentUser,
    request: Request,
    use_cases: AppUseCasesDep,
):
    archive = await use_cases.download_dist_archive(
        pod_id=pod_id, app_name=app_name, request=request, user_id=user.id
    )
    return StreamingResponse(
        BytesIO(archive),
        media_type="application/zip",
        headers={"Content-Disposition": _archive_disposition(app_name, "dist")},
    )
