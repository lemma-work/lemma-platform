from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.table_access_schema import TableAccessSchema
from ...models.table_detail_response import TableDetailResponse
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    table_name: str,
    *,
    body: TableAccessSchema,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/pods/{pod_id}/datastore/tables/{table_name}/access".format(
            pod_id=quote(str(pod_id), safe=""),
            table_name=quote(str(table_name), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | TableDetailResponse | None:
    if response.status_code == 200:
        response_200 = TableDetailResponse.from_dict(response.json())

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
) -> Response[ErrorResponse | TableDetailResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    pod_id: UUID,
    table_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: TableAccessSchema,
) -> Response[ErrorResponse | TableDetailResponse]:
    """Set Row Rules

     Say which rows each role sees and changes. Needs table.update, and that you see every row of the
    table yourself. Turns row security on for a shared table; existing rows keep their owner or stay
    unowned.

    Args:
        pod_id (UUID):
        table_name (str):
        body (TableAccessSchema): Which rows and columns of a table each role sees and changes.

            Read with `mode=OWN` (the default) a call returns only the caller's own
            and people-column rows, whatever these rules allow; `mode=VISIBLE` returns
            everything they allow.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | TableDetailResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        table_name=table_name,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    pod_id: UUID,
    table_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: TableAccessSchema,
) -> ErrorResponse | TableDetailResponse | None:
    """Set Row Rules

     Say which rows each role sees and changes. Needs table.update, and that you see every row of the
    table yourself. Turns row security on for a shared table; existing rows keep their owner or stay
    unowned.

    Args:
        pod_id (UUID):
        table_name (str):
        body (TableAccessSchema): Which rows and columns of a table each role sees and changes.

            Read with `mode=OWN` (the default) a call returns only the caller's own
            and people-column rows, whatever these rules allow; `mode=VISIBLE` returns
            everything they allow.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | TableDetailResponse
    """

    return sync_detailed(
        pod_id=pod_id,
        table_name=table_name,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    table_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: TableAccessSchema,
) -> Response[ErrorResponse | TableDetailResponse]:
    """Set Row Rules

     Say which rows each role sees and changes. Needs table.update, and that you see every row of the
    table yourself. Turns row security on for a shared table; existing rows keep their owner or stay
    unowned.

    Args:
        pod_id (UUID):
        table_name (str):
        body (TableAccessSchema): Which rows and columns of a table each role sees and changes.

            Read with `mode=OWN` (the default) a call returns only the caller's own
            and people-column rows, whatever these rules allow; `mode=VISIBLE` returns
            everything they allow.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | TableDetailResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        table_name=table_name,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    table_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: TableAccessSchema,
) -> ErrorResponse | TableDetailResponse | None:
    """Set Row Rules

     Say which rows each role sees and changes. Needs table.update, and that you see every row of the
    table yourself. Turns row security on for a shared table; existing rows keep their owner or stay
    unowned.

    Args:
        pod_id (UUID):
        table_name (str):
        body (TableAccessSchema): Which rows and columns of a table each role sees and changes.

            Read with `mode=OWN` (the default) a call returns only the caller's own
            and people-column rows, whatever these rules allow; `mode=VISIBLE` returns
            everything they allow.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | TableDetailResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            table_name=table_name,
            client=client,
            body=body,
        )
    ).parsed
