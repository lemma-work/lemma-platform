from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.uninstall_bundle_request import UninstallBundleRequest
from ...models.uninstall_bundle_response import UninstallBundleResponse
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    bundle_key: str,
    *,
    body: UninstallBundleRequest,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/pods/{pod_id}/bundle/installed/{bundle_key}/uninstall".format(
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
) -> ErrorResponse | UninstallBundleResponse | None:
    if response.status_code == 200:
        response_200 = UninstallBundleResponse.from_dict(response.json())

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
) -> Response[ErrorResponse | UninstallBundleResponse]:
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
    body: UninstallBundleRequest,
) -> Response[ErrorResponse | UninstallBundleResponse]:
    """Uninstall Bundle

     Remove what this bundle made and nobody has changed since: workflows, agents, functions, and tables
    (with drop_data; otherwise a table is kept with its rows and detached). Kept, with the reason: parts
    the pod already had, parts changed since, parts another installed bundle also holds, and schedules,
    apps and surfaces. dry_run=true only plans. Stops at the first failure; asking again continues.

    Args:
        pod_id (UUID):
        bundle_key (str):
        body (UninstallBundleRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | UninstallBundleResponse]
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
    body: UninstallBundleRequest,
) -> ErrorResponse | UninstallBundleResponse | None:
    """Uninstall Bundle

     Remove what this bundle made and nobody has changed since: workflows, agents, functions, and tables
    (with drop_data; otherwise a table is kept with its rows and detached). Kept, with the reason: parts
    the pod already had, parts changed since, parts another installed bundle also holds, and schedules,
    apps and surfaces. dry_run=true only plans. Stops at the first failure; asking again continues.

    Args:
        pod_id (UUID):
        bundle_key (str):
        body (UninstallBundleRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | UninstallBundleResponse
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
    body: UninstallBundleRequest,
) -> Response[ErrorResponse | UninstallBundleResponse]:
    """Uninstall Bundle

     Remove what this bundle made and nobody has changed since: workflows, agents, functions, and tables
    (with drop_data; otherwise a table is kept with its rows and detached). Kept, with the reason: parts
    the pod already had, parts changed since, parts another installed bundle also holds, and schedules,
    apps and surfaces. dry_run=true only plans. Stops at the first failure; asking again continues.

    Args:
        pod_id (UUID):
        bundle_key (str):
        body (UninstallBundleRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | UninstallBundleResponse]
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
    body: UninstallBundleRequest,
) -> ErrorResponse | UninstallBundleResponse | None:
    """Uninstall Bundle

     Remove what this bundle made and nobody has changed since: workflows, agents, functions, and tables
    (with drop_data; otherwise a table is kept with its rows and detached). Kept, with the reason: parts
    the pod already had, parts changed since, parts another installed bundle also holds, and schedules,
    apps and surfaces. dry_run=true only plans. Stops at the first failure; asking again continues.

    Args:
        pod_id (UUID):
        bundle_key (str):
        body (UninstallBundleRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | UninstallBundleResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            bundle_key=bundle_key,
            client=client,
            body=body,
        )
    ).parsed
