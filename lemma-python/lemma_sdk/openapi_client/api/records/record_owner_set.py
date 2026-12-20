from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.record_owner_request import RecordOwnerRequest
from ...models.record_owner_set_response_record_owner_set import (
    RecordOwnerSetResponseRecordOwnerSet,
)
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    table_name: str,
    record_id: str,
    *,
    body: RecordOwnerRequest,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}/owner".format(
            pod_id=quote(str(pod_id), safe=""),
            table_name=quote(str(table_name), safe=""),
            record_id=quote(str(record_id), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | RecordOwnerSetResponseRecordOwnerSet | None:
    if response.status_code == 200:
        response_200 = RecordOwnerSetResponseRecordOwnerSet.from_dict(response.json())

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
) -> Response[ErrorResponse | RecordOwnerSetResponseRecordOwnerSet]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    pod_id: UUID,
    table_name: str,
    record_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: RecordOwnerRequest,
) -> Response[ErrorResponse | RecordOwnerSetResponseRecordOwnerSet]:
    """Hand On or Claim a Record

     Make a row another member's, or claim one nobody owns. The table's row rules decide who may: a role
    with `reassign` hands on rows it may change, one with `unassigned` claims unowned rows. A row you
    may not hand on reads as not found.

    Args:
        pod_id (UUID):
        table_name (str):
        record_id (str):
        body (RecordOwnerRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | RecordOwnerSetResponseRecordOwnerSet]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        table_name=table_name,
        record_id=record_id,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    pod_id: UUID,
    table_name: str,
    record_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: RecordOwnerRequest,
) -> ErrorResponse | RecordOwnerSetResponseRecordOwnerSet | None:
    """Hand On or Claim a Record

     Make a row another member's, or claim one nobody owns. The table's row rules decide who may: a role
    with `reassign` hands on rows it may change, one with `unassigned` claims unowned rows. A row you
    may not hand on reads as not found.

    Args:
        pod_id (UUID):
        table_name (str):
        record_id (str):
        body (RecordOwnerRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | RecordOwnerSetResponseRecordOwnerSet
    """

    return sync_detailed(
        pod_id=pod_id,
        table_name=table_name,
        record_id=record_id,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    table_name: str,
    record_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: RecordOwnerRequest,
) -> Response[ErrorResponse | RecordOwnerSetResponseRecordOwnerSet]:
    """Hand On or Claim a Record

     Make a row another member's, or claim one nobody owns. The table's row rules decide who may: a role
    with `reassign` hands on rows it may change, one with `unassigned` claims unowned rows. A row you
    may not hand on reads as not found.

    Args:
        pod_id (UUID):
        table_name (str):
        record_id (str):
        body (RecordOwnerRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | RecordOwnerSetResponseRecordOwnerSet]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        table_name=table_name,
        record_id=record_id,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    table_name: str,
    record_id: str,
    *,
    client: AuthenticatedClient | Client,
    body: RecordOwnerRequest,
) -> ErrorResponse | RecordOwnerSetResponseRecordOwnerSet | None:
    """Hand On or Claim a Record

     Make a row another member's, or claim one nobody owns. The table's row rules decide who may: a role
    with `reassign` hands on rows it may change, one with `unassigned` claims unowned rows. A row you
    may not hand on reads as not found.

    Args:
        pod_id (UUID):
        table_name (str):
        record_id (str):
        body (RecordOwnerRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | RecordOwnerSetResponseRecordOwnerSet
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            table_name=table_name,
            record_id=record_id,
            client=client,
            body=body,
        )
    ).parsed
