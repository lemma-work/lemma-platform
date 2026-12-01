from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.installed_bundle_response import InstalledBundleResponse
from ...models.record_install_parts_request import RecordInstallPartsRequest
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    bundle_key: str,
    *,
    body: RecordInstallPartsRequest,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/pods/{pod_id}/bundle/installed/{bundle_key}/parts".format(
            pod_id=quote(str(pod_id), safe=""),
            bundle_key=quote(str(bundle_key), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | InstalledBundleResponse | None:
    if response.status_code == 200:
        response_200 = InstalledBundleResponse.from_dict(response.json())

        return response_200

    if response.status_code == 422:
        response_422 = ErrorResponse.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[ErrorResponse | InstalledBundleResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    pod_id: UUID,
    bundle_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: RecordInstallPartsRequest,
) -> Response[ErrorResponse | InstalledBundleResponse]:
    """Record Installed Bundle Parts

     Record parts a bundle brought into this pod, for an import done outside the server's import job.
    Idempotent and additive: a part already recorded is never removed. origin=created (the import made
    or wrote the part) records it with its fingerprint now; origin=adopted records it only when it is
    not recorded yet. The server resolves each part by name and fingerprints it; 400 names any part the
    pod lacks. `forget` drops the records of parts no longer the bundle's (removed or detached by an
    upgrade); only forgetting on a bundle not installed is 404.

    Args:
        pod_id (UUID):
        bundle_key (str):
        body (RecordInstallPartsRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | InstalledBundleResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        bundle_key=bundle_key,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    pod_id: UUID,
    bundle_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: RecordInstallPartsRequest,
) -> ErrorResponse | InstalledBundleResponse | None:
    """Record Installed Bundle Parts

     Record parts a bundle brought into this pod, for an import done outside the server's import job.
    Idempotent and additive: a part already recorded is never removed. origin=created (the import made
    or wrote the part) records it with its fingerprint now; origin=adopted records it only when it is
    not recorded yet. The server resolves each part by name and fingerprints it; 400 names any part the
    pod lacks. `forget` drops the records of parts no longer the bundle's (removed or detached by an
    upgrade); only forgetting on a bundle not installed is 404.

    Args:
        pod_id (UUID):
        bundle_key (str):
        body (RecordInstallPartsRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | InstalledBundleResponse
    """

    return sync_detailed(
        pod_id=pod_id,
        bundle_key=bundle_key,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    bundle_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: RecordInstallPartsRequest,
) -> Response[ErrorResponse | InstalledBundleResponse]:
    """Record Installed Bundle Parts

     Record parts a bundle brought into this pod, for an import done outside the server's import job.
    Idempotent and additive: a part already recorded is never removed. origin=created (the import made
    or wrote the part) records it with its fingerprint now; origin=adopted records it only when it is
    not recorded yet. The server resolves each part by name and fingerprints it; 400 names any part the
    pod lacks. `forget` drops the records of parts no longer the bundle's (removed or detached by an
    upgrade); only forgetting on a bundle not installed is 404.

    Args:
        pod_id (UUID):
        bundle_key (str):
        body (RecordInstallPartsRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | InstalledBundleResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        bundle_key=bundle_key,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    bundle_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: RecordInstallPartsRequest,
) -> ErrorResponse | InstalledBundleResponse | None:
    """Record Installed Bundle Parts

     Record parts a bundle brought into this pod, for an import done outside the server's import job.
    Idempotent and additive: a part already recorded is never removed. origin=created (the import made
    or wrote the part) records it with its fingerprint now; origin=adopted records it only when it is
    not recorded yet. The server resolves each part by name and fingerprints it; 400 names any part the
    pod lacks. `forget` drops the records of parts no longer the bundle's (removed or detached by an
    upgrade); only forgetting on a bundle not installed is 404.

    Args:
        pod_id (UUID):
        bundle_key (str):
        body (RecordInstallPartsRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | InstalledBundleResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            bundle_key=bundle_key,
            client=client,
            body=body,
        )
    ).parsed
