from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.notice_response import NoticeResponse
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    member: str,
    message_id: UUID,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/pods/{pod_id}/members/{member}/notices/{message_id}".format(
            pod_id=quote(str(pod_id), safe=""),
            member=quote(str(member), safe=""),
            message_id=quote(str(message_id), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | NoticeResponse | None:
    if response.status_code == 200:
        response_200 = NoticeResponse.from_dict(response.json())

        return response_200

    if response.status_code == 404:
        response_404 = ErrorResponse.from_dict(response.json())

        return response_404

    if response.status_code == 422:
        response_422 = ErrorResponse.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[ErrorResponse | NoticeResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    pod_id: UUID,
    member: str,
    message_id: UUID,
    *,
    client: AuthenticatedClient | Client,
) -> Response[ErrorResponse | NoticeResponse]:
    """Get Notice

     A notice the caller sent a member, and where it has gone outside
    Lemma: each push with its platform and status. Only a notice said for the
    person the request acts for is found; anybody else's is a 404, like one
    that does not exist.

    Args:
        pod_id (UUID):
        member (str): The member to tell: a pod member id, user id, or email address.
        message_id (UUID):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | NoticeResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        member=member,
        message_id=message_id,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    pod_id: UUID,
    member: str,
    message_id: UUID,
    *,
    client: AuthenticatedClient | Client,
) -> ErrorResponse | NoticeResponse | None:
    """Get Notice

     A notice the caller sent a member, and where it has gone outside
    Lemma: each push with its platform and status. Only a notice said for the
    person the request acts for is found; anybody else's is a 404, like one
    that does not exist.

    Args:
        pod_id (UUID):
        member (str): The member to tell: a pod member id, user id, or email address.
        message_id (UUID):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | NoticeResponse
    """

    return sync_detailed(
        pod_id=pod_id,
        member=member,
        message_id=message_id,
        client=client,
    ).parsed


async def asyncio_detailed(
    pod_id: UUID,
    member: str,
    message_id: UUID,
    *,
    client: AuthenticatedClient | Client,
) -> Response[ErrorResponse | NoticeResponse]:
    """Get Notice

     A notice the caller sent a member, and where it has gone outside
    Lemma: each push with its platform and status. Only a notice said for the
    person the request acts for is found; anybody else's is a 404, like one
    that does not exist.

    Args:
        pod_id (UUID):
        member (str): The member to tell: a pod member id, user id, or email address.
        message_id (UUID):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | NoticeResponse]
    """

    kwargs = _get_kwargs(
        pod_id=pod_id,
        member=member,
        message_id=message_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    pod_id: UUID,
    member: str,
    message_id: UUID,
    *,
    client: AuthenticatedClient | Client,
) -> ErrorResponse | NoticeResponse | None:
    """Get Notice

     A notice the caller sent a member, and where it has gone outside
    Lemma: each push with its platform and status. Only a notice said for the
    person the request acts for is found; anybody else's is a 404, like one
    that does not exist.

    Args:
        pod_id (UUID):
        member (str): The member to tell: a pod member id, user id, or email address.
        message_id (UUID):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | NoticeResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            member=member,
            message_id=message_id,
            client=client,
        )
    ).parsed
