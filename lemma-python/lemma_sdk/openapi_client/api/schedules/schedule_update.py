from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.schedule_detail_response import ScheduleDetailResponse
from ...models.update_schedule_request import UpdateScheduleRequest
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    schedule_name: str,
    *,
    body: UpdateScheduleRequest,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "patch",
        "url": "/pods/{pod_id}/schedules/{schedule_name}".format(
            pod_id=quote(str(pod_id), safe=""),
            schedule_name=quote(str(schedule_name), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | ScheduleDetailResponse | None:
    if response.status_code == 200:
        response_200 = ScheduleDetailResponse.from_dict(response.json())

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
) -> Response[ErrorResponse | ScheduleDetailResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    pod_id: UUID,
    schedule_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: UpdateScheduleRequest,
) -> Response[ErrorResponse | ScheduleDetailResponse]:
    """Update Schedule

     Update a schedule.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.
        body (UpdateScheduleRequest): Request to update a schedule.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | ScheduleDetailResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        schedule_name=schedule_name,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    pod_id: UUID,
    schedule_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: UpdateScheduleRequest,
) -> ErrorResponse | ScheduleDetailResponse | None:
    """Update Schedule

     Update a schedule.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.
        body (UpdateScheduleRequest): Request to update a schedule.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | ScheduleDetailResponse
    """

    return sync_detailed(
        pod_id=pod_id,
        schedule_name=schedule_name,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    schedule_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: UpdateScheduleRequest,
) -> Response[ErrorResponse | ScheduleDetailResponse]:
    """Update Schedule

     Update a schedule.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.
        body (UpdateScheduleRequest): Request to update a schedule.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | ScheduleDetailResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        schedule_name=schedule_name,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    schedule_name: str,
    *,
    client: AuthenticatedClient | Client,
    body: UpdateScheduleRequest,
) -> ErrorResponse | ScheduleDetailResponse | None:
    """Update Schedule

     Update a schedule.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.
        body (UpdateScheduleRequest): Request to update a schedule.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | ScheduleDetailResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            schedule_name=schedule_name,
            client=client,
            body=body,
        )
    ).parsed
