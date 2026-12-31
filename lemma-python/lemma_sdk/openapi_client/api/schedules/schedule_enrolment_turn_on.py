from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.enrolment_response import EnrolmentResponse
from ...models.error_response import ErrorResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    pod_id: UUID,
    schedule_name: str,
    *,
    pod_account_id: None | Unset | UUID = UNSET,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_pod_account_id: None | str | Unset
    if isinstance(pod_account_id, Unset):
        json_pod_account_id = UNSET
    elif isinstance(pod_account_id, UUID):
        json_pod_account_id = str(pod_account_id)
    else:
        json_pod_account_id = pod_account_id
    params["pod_account_id"] = json_pod_account_id

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/pods/{pod_id}/schedules/{schedule_name}/enrolments/me".format(
            pod_id=quote(str(pod_id), safe=""),
            schedule_name=quote(str(schedule_name), safe=""),
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> EnrolmentResponse | ErrorResponse | None:
    if response.status_code == 200:
        response_200 = EnrolmentResponse.from_dict(response.json())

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
) -> Response[EnrolmentResponse | ErrorResponse]:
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
    pod_account_id: None | Unset | UUID = UNSET,
) -> Response[EnrolmentResponse | ErrorResponse]:
    """Turn On For Me

     Turn a per-member schedule on for yourself: it runs as you, with your
    accounts, at every fire from now on. One that listens for an event listens
    on your own account, and is refused until you have connected one.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.
        pod_account_id (None | Unset | UUID): For one that listens for an event: which of your own
            accounts in the pod it listens through. Omitted: the one it used before, else your default
            for its connector. Never somebody else's, nor one shared with the pod.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[EnrolmentResponse | ErrorResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        schedule_name=schedule_name,
        pod_account_id=pod_account_id,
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
    pod_account_id: None | Unset | UUID = UNSET,
) -> EnrolmentResponse | ErrorResponse | None:
    """Turn On For Me

     Turn a per-member schedule on for yourself: it runs as you, with your
    accounts, at every fire from now on. One that listens for an event listens
    on your own account, and is refused until you have connected one.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.
        pod_account_id (None | Unset | UUID): For one that listens for an event: which of your own
            accounts in the pod it listens through. Omitted: the one it used before, else your default
            for its connector. Never somebody else's, nor one shared with the pod.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        EnrolmentResponse | ErrorResponse
    """

    return sync_detailed(
        pod_id=pod_id,
        schedule_name=schedule_name,
        client=client,
        pod_account_id=pod_account_id,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    schedule_name: str,
    *,
    client: AuthenticatedClient | Client,
    pod_account_id: None | Unset | UUID = UNSET,
) -> Response[EnrolmentResponse | ErrorResponse]:
    """Turn On For Me

     Turn a per-member schedule on for yourself: it runs as you, with your
    accounts, at every fire from now on. One that listens for an event listens
    on your own account, and is refused until you have connected one.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.
        pod_account_id (None | Unset | UUID): For one that listens for an event: which of your own
            accounts in the pod it listens through. Omitted: the one it used before, else your default
            for its connector. Never somebody else's, nor one shared with the pod.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[EnrolmentResponse | ErrorResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        schedule_name=schedule_name,
        pod_account_id=pod_account_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    schedule_name: str,
    *,
    client: AuthenticatedClient | Client,
    pod_account_id: None | Unset | UUID = UNSET,
) -> EnrolmentResponse | ErrorResponse | None:
    """Turn On For Me

     Turn a per-member schedule on for yourself: it runs as you, with your
    accounts, at every fire from now on. One that listens for an event listens
    on your own account, and is refused until you have connected one.

    Args:
        pod_id (UUID):
        schedule_name (str): The schedule's name. Its id is accepted too, and is the only way to
            address one the platform made for itself.
        pod_account_id (None | Unset | UUID): For one that listens for an event: which of your own
            accounts in the pod it listens through. Omitted: the one it used before, else your default
            for its connector. Never somebody else's, nor one shared with the pod.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        EnrolmentResponse | ErrorResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            schedule_name=schedule_name,
            client=client,
            pod_account_id=pod_account_id,
        )
    ).parsed
