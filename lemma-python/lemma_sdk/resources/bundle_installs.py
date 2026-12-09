from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, TypedDict

from ..openapi_client.api.pod_bundle import (
    pod_bundle_installed_get,
    pod_bundle_installed_list,
    pod_bundle_installed_parts_claim,
    pod_bundle_installed_parts_record,
    pod_bundle_installed_uninstall,
)
from ..openapi_client.models.claim_install_parts_request import (
    ClaimInstallPartsRequest,
)
from ..openapi_client.models.installed_bundle_list_response import (
    InstalledBundleListResponse,
)
from ..openapi_client.models.installed_bundle_response import InstalledBundleResponse
from ..openapi_client.models.record_install_parts_request import (
    RecordInstallPartsRequest,
)
from ..openapi_client.models.uninstall_bundle_request import UninstallBundleRequest
from ..openapi_client.models.uninstall_bundle_response import UninstallBundleResponse
from .base import BoundResource


class InstalledPart(TypedDict):
    """One part a bundle brought: ``created`` when the import made or wrote
    it, ``adopted`` when the pod already had it and it was left as it was."""

    kind: Literal[
        "TABLE", "FUNCTION", "AGENT", "WORKFLOW", "SCHEDULE", "APP", "SURFACE"
    ]
    name: str
    origin: Literal["created", "adopted"]


class PartRef(TypedDict):
    """A recorded part, by kind and name."""

    kind: Literal[
        "TABLE", "FUNCTION", "AGENT", "WORKFLOW", "SCHEDULE", "APP", "SURFACE"
    ]
    name: str


class PodBundleInstalls(BoundResource):
    """The bundles installed in a pod: ``pod.bundle_installs``.

    A bundle is installed under its key, ``lemma_pod_bundle.installs.bundle_key``
    of its ``pod.json``. A server import records what it brought by itself; a
    client-side import records with :meth:`record_parts`. :meth:`claim_parts`
    says a part recorded as the pod's own is the bundle's. :meth:`uninstall`
    removes what the bundle made and nobody has changed since.
    """

    def list(self) -> InstalledBundleListResponse:
        """Every bundle installed here, with its part count."""
        return self._call(pod_bundle_installed_list, self._pod_uuid())

    def get(self, bundle_key: str) -> InstalledBundleResponse:
        """One installed bundle and the parts it brought, each with whether
        the pod still has it (``present``) and was changed since (``edited``)."""
        return self._call(pod_bundle_installed_get, self._pod_uuid(), bundle_key)

    def record_parts(
        self,
        bundle_key: str,
        parts: Sequence[InstalledPart],
        *,
        version: str | None = None,
        digest: str | None = None,
        forget: Sequence[PartRef] = (),
    ) -> InstalledBundleResponse:
        """Record parts a client-side import brought, and forget ``forget``:
        parts an upgrade removed or detached, no longer the bundle's.
        Idempotent; the server fingerprints each recorded part itself."""
        return self._call(
            pod_bundle_installed_parts_record,
            self._pod_uuid(),
            bundle_key,
            body={
                "version": version,
                "digest": digest,
                "parts": [dict(p) for p in parts],
                "forget": [dict(p) for p in forget],
            },
            body_model=RecordInstallPartsRequest,
        )

    def claim_parts(
        self,
        bundle_key: str,
        parts: Sequence[PartRef] = (),
        *,
        all_adopted: bool = False,
    ) -> InstalledBundleResponse:
        """Record ``parts`` -- or, ``all_adopted``, every part the install
        records as adopted -- as made by the bundle, so an upgrade rewrites
        them and sets their access and an uninstall removes them. Refused for
        a part the pod lacks, or one another installed bundle made."""
        return self._call(
            pod_bundle_installed_parts_claim,
            self._pod_uuid(),
            bundle_key,
            body={"parts": [dict(p) for p in parts], "all_adopted": all_adopted},
            body_model=ClaimInstallPartsRequest,
        )

    def uninstall(
        self, bundle_key: str, *, drop_data: bool = False, dry_run: bool = False
    ) -> UninstallBundleResponse:
        """Remove the bundle; ``dry_run`` only says what would happen. A table
        is deleted only with ``drop_data``, and otherwise detached."""
        return self._call(
            pod_bundle_installed_uninstall,
            self._pod_uuid(),
            bundle_key,
            body={"drop_data": drop_data, "dry_run": dry_run},
            body_model=UninstallBundleRequest,
        )
