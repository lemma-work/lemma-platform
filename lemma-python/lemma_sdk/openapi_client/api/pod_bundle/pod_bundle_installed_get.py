from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.installed_bundle_response import InstalledBundleResponse
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    bundle_key: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/pods/{pod_id}/bundle/installed/{bundle_key}".format(
            pod_id=quote(str(pod_id), safe=""),
            bundle_key=quote(str(bundle_key), safe=""),
        ),
    }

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
) -> Response[ErrorResponse | InstalledBundleResponse]:
    """Get Installed Bundle

     One installed bundle and every part it brought: created by it, or adopted because the pod already
    had it, with each part's fingerprint when it was recorded, whether the pod still has it, and whether
    it was edited since (its fingerprint now differs).

    Args:
        pod_id (UUID):
        bundle_key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | InstalledBundleResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        bundle_key=bundle_key,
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
) -> ErrorResponse | InstalledBundleResponse | None:
    """Get Installed Bundle

     One installed bundle and every part it brought: created by it, or adopted because the pod already
    had it, with each part's fingerprint when it was recorded, whether the pod still has it, and whether
    it was edited since (its fingerprint now differs).

    Args:
        pod_id (UUID):
        bundle_key (str):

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
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    bundle_key: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[ErrorResponse | InstalledBundleResponse]:
    """Get Installed Bundle

     One installed bundle and every part it brought: created by it, or adopted because the pod already
    had it, with each part's fingerprint when it was recorded, whether the pod still has it, and whether
    it was edited since (its fingerprint now differs).

    Args:
        pod_id (UUID):
        bundle_key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | InstalledBundleResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        bundle_key=bundle_key,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    bundle_key: str,
    *,
    client: AuthenticatedClient | Client,
) -> ErrorResponse | InstalledBundleResponse | None:
    """Get Installed Bundle

     One installed bundle and every part it brought: created by it, or adopted because the pod already
    had it, with each part's fingerprint when it was recorded, whether the pod still has it, and whether
    it was edited since (its fingerprint now differs).

    Args:
        pod_id (UUID):
        bundle_key (str):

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
        )
    ).parsed
