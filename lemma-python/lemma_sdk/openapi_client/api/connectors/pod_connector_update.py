from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.pod_connector_response import PodConnectorResponse
from ...models.pod_connector_update_request import PodConnectorUpdateRequest
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    slug: str,
    *,
    body: PodConnectorUpdateRequest,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "patch",
        "url": "/pods/{pod_id}/connectors/{slug}".format(
            pod_id=quote(str(pod_id), safe=""),
            slug=quote(str(slug), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | PodConnectorResponse | None:
    if response.status_code == 200:
        response_200 = PodConnectorResponse.from_dict(response.json())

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
) -> Response[ErrorResponse | PodConnectorResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    pod_id: UUID,
    slug: str,
    *,
    client: AuthenticatedClient | Client,
    body: PodConnectorUpdateRequest,
) -> Response[ErrorResponse | PodConnectorResponse]:
    """Update Pod Connector

    Args:
        pod_id (UUID):
        slug (str):
        body (PodConnectorUpdateRequest): Fields left out are unchanged; `shared_pod_account_id:
            null` clears it.

            Its slug and connector are fixed: a different one is a different
            connector, which apps, agents and bundles already address. Its
            installation can move to another installation of the same connector in
            the pod's organization (`auth_config_id`), keeping every grant on it; a
            shared account from the old installation is let go, and the move is
            refused while a schedule listens for events through the connector.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | PodConnectorResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        slug=slug,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    pod_id: UUID,
    slug: str,
    *,
    client: AuthenticatedClient | Client,
    body: PodConnectorUpdateRequest,
) -> ErrorResponse | PodConnectorResponse | None:
    """Update Pod Connector

    Args:
        pod_id (UUID):
        slug (str):
        body (PodConnectorUpdateRequest): Fields left out are unchanged; `shared_pod_account_id:
            null` clears it.

            Its slug and connector are fixed: a different one is a different
            connector, which apps, agents and bundles already address. Its
            installation can move to another installation of the same connector in
            the pod's organization (`auth_config_id`), keeping every grant on it; a
            shared account from the old installation is let go, and the move is
            refused while a schedule listens for events through the connector.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | PodConnectorResponse
    """

    return sync_detailed(
        pod_id=pod_id,
        slug=slug,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    slug: str,
    *,
    client: AuthenticatedClient | Client,
    body: PodConnectorUpdateRequest,
) -> Response[ErrorResponse | PodConnectorResponse]:
    """Update Pod Connector

    Args:
        pod_id (UUID):
        slug (str):
        body (PodConnectorUpdateRequest): Fields left out are unchanged; `shared_pod_account_id:
            null` clears it.

            Its slug and connector are fixed: a different one is a different
            connector, which apps, agents and bundles already address. Its
            installation can move to another installation of the same connector in
            the pod's organization (`auth_config_id`), keeping every grant on it; a
            shared account from the old installation is let go, and the move is
            refused while a schedule listens for events through the connector.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | PodConnectorResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        slug=slug,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    slug: str,
    *,
    client: AuthenticatedClient | Client,
    body: PodConnectorUpdateRequest,
) -> ErrorResponse | PodConnectorResponse | None:
    """Update Pod Connector

    Args:
        pod_id (UUID):
        slug (str):
        body (PodConnectorUpdateRequest): Fields left out are unchanged; `shared_pod_account_id:
            null` clears it.

            Its slug and connector are fixed: a different one is a different
            connector, which apps, agents and bundles already address. Its
            installation can move to another installation of the same connector in
            the pod's organization (`auth_config_id`), keeping every grant on it; a
            shared account from the old installation is let go, and the move is
            refused while a schedule listens for events through the connector.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | PodConnectorResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            slug=slug,
            client=client,
            body=body,
        )
    ).parsed
