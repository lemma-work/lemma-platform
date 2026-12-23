from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.schedule_run_response import ScheduleRunResponse
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    schedule_name: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/pods/{pod_id}/schedules/{schedule_name}/runs".format(
            pod_id=quote(str(pod_id), safe=""),
            schedule_name=quote(str(schedule_name), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | ScheduleRunResponse | None:
    if response.status_code == 202:
        response_202 = ScheduleRunResponse.from_dict(response.json())

        return response_202

    if response.status_code == 404:
        response_404 = ErrorResponse.from_dict(response.json())

        return response_404

    if response.status_code == 409:
        response_409 = ErrorResponse.from_dict(response.json())

        return response_409

    if response.status_code == 422:
        response_422 = ErrorResponse.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[ErrorResponse | ScheduleRunResponse]:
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
) -> Response[ErrorResponse | ScheduleRunResponse]:
    """Create Schedule Run

     Start one run of a TIME schedule now, outside its timing.

    Takes no body. The run carries what the schedule's own firing would, is
    held to the same daily ceiling and `max_concurrent_runs`, and its target
    is started by the same job, so the run answers `PROCESSING` until it is
    handed over. It runs as the person asking, who must be able to change the
    schedule and run its target; its metadata says `manual: true` and who
    started it. Refused with 422 for a WEBHOOK or DATASTORE schedule, which
    has no event to carry, and with 409 while the schedule is paused, has no
    target, is full, or has reached its daily ceiling.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | ScheduleRunResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        schedule_name=schedule_name,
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
) -> ErrorResponse | ScheduleRunResponse | None:
    """Create Schedule Run

     Start one run of a TIME schedule now, outside its timing.

    Takes no body. The run carries what the schedule's own firing would, is
    held to the same daily ceiling and `max_concurrent_runs`, and its target
    is started by the same job, so the run answers `PROCESSING` until it is
    handed over. It runs as the person asking, who must be able to change the
    schedule and run its target; its metadata says `manual: true` and who
    started it. Refused with 422 for a WEBHOOK or DATASTORE schedule, which
    has no event to carry, and with 409 while the schedule is paused, has no
    target, is full, or has reached its daily ceiling.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | ScheduleRunResponse
    """

    return sync_detailed(
        pod_id=pod_id,
        schedule_name=schedule_name,
        client=client,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    schedule_name: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[ErrorResponse | ScheduleRunResponse]:
    """Create Schedule Run

     Start one run of a TIME schedule now, outside its timing.

    Takes no body. The run carries what the schedule's own firing would, is
    held to the same daily ceiling and `max_concurrent_runs`, and its target
    is started by the same job, so the run answers `PROCESSING` until it is
    handed over. It runs as the person asking, who must be able to change the
    schedule and run its target; its metadata says `manual: true` and who
    started it. Refused with 422 for a WEBHOOK or DATASTORE schedule, which
    has no event to carry, and with 409 while the schedule is paused, has no
    target, is full, or has reached its daily ceiling.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | ScheduleRunResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        schedule_name=schedule_name,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    schedule_name: str,
    *,
    client: AuthenticatedClient | Client,
) -> ErrorResponse | ScheduleRunResponse | None:
    """Create Schedule Run

     Start one run of a TIME schedule now, outside its timing.

    Takes no body. The run carries what the schedule's own firing would, is
    held to the same daily ceiling and `max_concurrent_runs`, and its target
    is started by the same job, so the run answers `PROCESSING` until it is
    handed over. It runs as the person asking, who must be able to change the
    schedule and run its target; its metadata says `manual: true` and who
    started it. Refused with 422 for a WEBHOOK or DATASTORE schedule, which
    has no event to carry, and with 409 while the schedule is paused, has no
    target, is full, or has reached its daily ceiling.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | ScheduleRunResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            schedule_name=schedule_name,
            client=client,
        )
    ).parsed
