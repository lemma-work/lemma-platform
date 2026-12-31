from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.member_work_response import MemberWorkResponse
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    user_id: UUID,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/pods/{pod_id}/handover/{user_id}".format(
            pod_id=quote(str(pod_id), safe=""),
            user_id=quote(str(user_id), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | MemberWorkResponse | None:
    if response.status_code == 200:
        response_200 = MemberWorkResponse.from_dict(response.json())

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
) -> Response[ErrorResponse | MemberWorkResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    pod_id: UUID,
    user_id: UUID,
    *,
    client: AuthenticatedClient | Client,
) -> Response[ErrorResponse | MemberWorkResponse]:
    """See What A Person Owns In A Pod

     What this person owns here, by kind, before handing it to somebody.

    Works for somebody who has left the pod.

    Args:
        pod_id (UUID):
        user_id (UUID):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | MemberWorkResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        user_id=user_id,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    pod_id: UUID,
    user_id: UUID,
    *,
    client: AuthenticatedClient | Client,
) -> ErrorResponse | MemberWorkResponse | None:
    """See What A Person Owns In A Pod

     What this person owns here, by kind, before handing it to somebody.

    Works for somebody who has left the pod.

    Args:
        pod_id (UUID):
        user_id (UUID):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | MemberWorkResponse
    """

    return sync_detailed(
        pod_id=pod_id,
        user_id=user_id,
        client=client,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    user_id: UUID,
    *,
    client: AuthenticatedClient | Client,
) -> Response[ErrorResponse | MemberWorkResponse]:
    """See What A Person Owns In A Pod

     What this person owns here, by kind, before handing it to somebody.

    Works for somebody who has left the pod.

    Args:
        pod_id (UUID):
        user_id (UUID):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | MemberWorkResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        user_id=user_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    user_id: UUID,
    *,
    client: AuthenticatedClient | Client,
) -> ErrorResponse | MemberWorkResponse | None:
    """See What A Person Owns In A Pod

     What this person owns here, by kind, before handing it to somebody.

    Works for somebody who has left the pod.

    Args:
        pod_id (UUID):
        user_id (UUID):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | MemberWorkResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            user_id=user_id,
            client=client,
        )
    ).parsed
