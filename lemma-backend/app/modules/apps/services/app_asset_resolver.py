"""Resolve app asset requests before the storage phase.

This service owns release lookup, entrypoint presentation policy, and ETag
calculation. Keeping those concerns outside ``AppService`` prevents the main
application service from growing with each new hosted-app presentation feature.
"""

from __future__ import annotations

import asyncio
from pathlib import PurePosixPath
from urllib.parse import urlparse

from uuid import UUID

import structlog

from app.core import runtime_config
from app.core.authorization.context import (
    ResourceVisibility,
    normalize_resource_visibility,
)
from app.core.config import settings
from app.modules.apps.domain.branding import AppBrandingEntitlementPort
from app.modules.apps.domain.entities import (
    AppAssetDocument,
    AppEntity,
    AppReleaseEntity,
    public_app_url,
)
from app.modules.apps.domain.errors import AppNotFoundError
from app.modules.apps.domain.ports import AppRepositoryPort
from app.modules.apps.services import app_cover, app_install_assets
from app.modules.apps.services.app_cover import AppCoverSpec
from app.modules.apps.services.app_storage_phase import (
    _AssetReadInputs,
    guess_media_type,
    name_has_hash,
)
from app.modules.apps.config import apps_settings

logger = structlog.get_logger()


class AppAssetResolver:
    def __init__(
        self,
        repository: AppRepositoryPort,
        branding_entitlement: AppBrandingEntitlementPort | None = None,
    ) -> None:
        self.repository = repository
        self.branding_entitlement = branding_entitlement

    async def resolve_by_public_slug(
        self,
        public_slug: str,
        *,
        asset_path: str | None,
        request_etag: str | None,
        release_ref: str | None,
        viewer_app_id: UUID | None,
    ) -> _AssetReadInputs | AppAssetDocument | None:
        """Resolve an app host's asset, or None when this caller may not see it.

        An app published to everyone is served to anyone. Any other app is
        served only when ``viewer_app_id`` names it -- the caller has already
        proved, with an app access cookie, that this person may read it. A
        missing slug and a private one both answer None, so the host can refuse
        them identically instead of confirming the slug to a guesser.

        ``release_ref`` serves a specific release instead of the live one, for
        the preview host ``<slug>--r7.<app_base_domain>``. See ``preview_url``
        for why it is a host and not a prefix.
        """
        app = await self.repository.get_by_public_slug(public_slug)
        if app is None or (not _is_public(app) and app.id != viewer_app_id):
            return None
        release = None
        public_url = self.public_url(app)
        if release_ref is not None:
            from app.modules.apps.services.app_release_service import resolve_preview

            release, public_url = await resolve_preview(
                self.repository, self, app, release_ref
            )
        return await self.resolve(
            app,
            raise_not_found_name=public_slug,
            asset_path=asset_path,
            request_etag=request_etag,
            public_url=public_url,
            release=release,
        )

    @staticmethod
    def public_url(app: AppEntity) -> str:
        scheme = urlparse(settings.api_url).scheme or "https"
        return f"{scheme}://{app.public_slug}.{settings.app_base_domain}"

    @staticmethod
    def preview_url(app: AppEntity, release: AppReleaseEntity) -> str:
        """The canonical host a specific release is previewed at.

        ``--`` is the separator because ``normalize_public_slug`` collapses runs
        of ``-``, so no real slug can contain one: the label always splits back
        into exactly the slug and the release, however many hyphens the slug has.
        The release number is used even when the caller addressed the release by
        digest, so one release has one preview URL.
        """
        return public_app_url(f"{app.public_slug}--r{release.release_number}")

    @staticmethod
    def _quote_etag(etag: str | None) -> str | None:
        if not etag:
            return None
        return f'"{etag}"'

    @staticmethod
    def _etag_matches(candidate: str | None, request_header: str | None) -> bool:
        if not candidate or not request_header:
            return False

        normalized_candidate = candidate.strip().strip('"')
        for raw_value in request_header.split(","):
            value = raw_value.strip()
            if value == "*":
                return True
            if value.startswith("W/"):
                value = value[2:]
            if value.strip().strip('"') == normalized_candidate:
                return True
        return False

    @staticmethod
    def _normalize_asset_path(asset_path: str | None) -> str:
        normalized = (asset_path or "").replace("\\", "/").strip("/")
        if not normalized:
            return ""

        path = PurePosixPath(normalized)
        if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
            raise AppNotFoundError("App asset not found")
        return path.as_posix()

    async def current_release(
        self,
        app: AppEntity,
        *,
        raise_not_found_name: str,
    ) -> AppReleaseEntity:
        if not app.current_release_id:
            raise AppNotFoundError(f"Build not found for app '{raise_not_found_name}'")

        release = await self.repository.get_release(app.current_release_id)
        if not release:
            raise AppNotFoundError(
                f"Current release not found for app '{raise_not_found_name}'"
            )
        return release

    async def _branding(
        self,
        app: AppEntity,
        *,
        public_url: str | None,
        is_entrypoint: bool,
    ) -> dict[str, str] | None:
        if (
            not is_entrypoint
            or not public_url
            or not apps_settings.app_branding_enabled
        ):
            return None
        if self.branding_entitlement is None:
            return runtime_config.build_app_branding(public_url)

        entitlement_result = (
            await asyncio.gather(
                self.branding_entitlement.can_remove_app_branding(pod_id=app.pod_id),
                return_exceptions=True,
            )
        )[0]
        if isinstance(entitlement_result, asyncio.CancelledError):
            raise entitlement_result
        if isinstance(entitlement_result, BaseException):
            logger.warning(
                "apps.app_asset_resolver.branding_entitlement.diagnostic",
                pod_id=str(app.pod_id),
                error_type=type(entitlement_result).__name__,
            )
            return runtime_config.build_app_branding(public_url)
        if entitlement_result:
            return None
        return runtime_config.build_app_branding(public_url)

    def _reserved(
        self,
        app: AppEntity,
        normalized_asset_path: str,
        request_etag: str | None,
        private: bool,
    ) -> AppAssetDocument | None:
        """Answer a ``/.lemma/`` request -- what makes this app installable.

        Ahead of the release lookup because none of it describes the build: the
        manifest names the app, and the icon is drawn from that name. They are
        marked as entrypoints only to borrow the entrypoint cache policy
        (revalidate, 304 on match); nothing is injected into them.
        """
        name = app_install_assets.reserved_asset_name(normalized_asset_path)
        if name is None:
            return None

        etag = app_install_assets.reserved_asset_etag(app, name)
        quoted_etag = self._quote_etag(etag)
        if self._etag_matches(etag, request_etag):
            return AppAssetDocument(
                etag=quoted_etag,
                not_modified=True,
                is_entrypoint=True,
                private=private,
            )

        asset = app_install_assets.render_reserved_asset(app, name)
        return AppAssetDocument(
            content=asset.content,
            media_type=asset.media_type,
            etag=quoted_etag,
            is_entrypoint=True,
            headers=asset.headers,
            private=private,
        )

    async def resolve(
        self,
        app: AppEntity,
        *,
        raise_not_found_name: str,
        asset_path: str | None,
        request_etag: str | None = None,
        public_url: str | None = None,
        release: AppReleaseEntity | None = None,
    ) -> _AssetReadInputs | AppAssetDocument:
        normalized_asset_path = self._normalize_asset_path(asset_path)
        private = not _is_public(app)
        reserved = self._reserved(app, normalized_asset_path, request_etag, private)
        if reserved is not None:
            return reserved

        # `release` lets a preview host serve a build that is not live through
        # exactly this path -- one ETag rule, one branding rule, one runtime
        # config injection -- instead of a parallel serving implementation that
        # would drift from the live one.
        if release is None:
            release = await self.current_release(
                app,
                raise_not_found_name=raise_not_found_name,
            )
        app_identity = runtime_config.build_runtime_app_identity(
            app.name,
            app.description,
            public_url,
        )
        is_entrypoint = runtime_config.is_runtime_config_entrypoint(
            normalized_asset_path
        )
        branding = await self._branding(
            app,
            public_url=public_url,
            is_entrypoint=is_entrypoint,
        )
        web_widgets = await self._web_widgets(app, public_url) if is_entrypoint else ()
        cover = (
            self._cover_spec(app, public_url)
            if normalized_asset_path == app_cover.COVER_ASSET_PATH
            else None
        )
        if cover is not None:
            # The build's cover or the drawn one, decided only when storage is
            # read -- so the tag covers both, and a rename redraws.
            etag = f"{release.version}.{app_cover.cover_etag(cover)}"
        elif is_entrypoint:
            config_token = runtime_config.runtime_config_token(
                app.pod_id,
                app=app_identity,
                branding=branding,
                # Must match what the storage phase injects, or a cached page
                # keeps an apiUrl the served config no longer agrees with.
                api_url=runtime_config.app_api_url(),
                # And a widget switched on, off or re-keyed reaches pages
                # already cached.
                web_widgets=web_widgets,
            )
            etag = f"{release.version}.{config_token}"
        else:
            etag = release.version
        quoted_etag = self._quote_etag(etag)
        if self._etag_matches(etag, request_etag):
            return AppAssetDocument(
                # A 304's headers replace the cached copy's, so it needs the
                # page's type to keep an HTML page revalidating.
                media_type=guess_media_type(normalized_asset_path),
                etag=quoted_etag,
                not_modified=True,
                # A cover's address never changes while its picture does, so it
                # takes the entrypoint's revalidating cache policy.
                is_entrypoint=is_entrypoint or cover is not None,
                private=private,
                name_has_hash=name_has_hash(normalized_asset_path),
            )

        return _AssetReadInputs(
            app_id=app.id,
            pod_id=app.pod_id,
            dist_root_path=release.dist_root_path,
            normalized_asset_path=normalized_asset_path,
            quoted_etag=quoted_etag,
            app=app_identity,
            branding=branding,
            private=private,
            cover=cover,
            web_widgets=web_widgets,
        )

    async def _web_widgets(
        self, app: AppEntity, public_url: str | None
    ) -> tuple[runtime_config.PageWebWidget, ...]:
        """The pod's web widgets this app's pages may embed.

        Only on the app's own origin, the one a widget allows or refuses; an
        app read through the API has no page of its own to embed one on. Any
        visibility: a widget's key is publishable, and an app made public
        later must find what it was built against.
        """
        if not public_url:
            return ()
        parts = urlparse(public_url)
        origin = f"{parts.scheme}://{parts.netloc}"
        return tuple(await self.repository.page_web_widgets(app.pod_id, origin))

    def _cover_spec(self, app: AppEntity, public_url: str | None) -> AppCoverSpec:
        return AppCoverSpec(
            name=app.name or "",
            description=app.description,
            slug=app.public_slug or "",
            label=urlparse(public_url or self.public_url(app)).netloc,
        )


def _is_public(app: AppEntity) -> bool:
    # Apps default to PUBLIC (see the note on ``AppModel.visibility``); an empty
    # or unrecognized stored value is not PUBLIC, so it is refused, not guessed.
    return normalize_resource_visibility(app.visibility) is ResourceVisibility.PUBLIC
