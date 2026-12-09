from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.git_credential_create_request import GitCredentialCreateRequest
from ...models.git_credential_response import GitCredentialResponse
from ...types import Response


def _get_kwargs(
    pod_id: UUID,
    slug: str,
    *,
    body: GitCredentialCreateRequest,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/pods/{pod_id}/connectors/{slug}/git-credential".format(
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
) -> ErrorResponse | GitCredentialResponse | None:
    if response.status_code == 200:
        response_200 = GitCredentialResponse.from_dict(response.json())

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
) -> Response[ErrorResponse | GitCredentialResponse]:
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
    body: GitCredentialCreateRequest,
) -> Response[ErrorResponse | GitCredentialResponse]:
    """Get An App Git Token For One Repository

     For a connector that acts as the organization's GitHub App: an installation token on one repository,
    to read code or (with `write`) to push and open pull requests, lasting at most an hour. The
    installation is the one the organization holds on the repository's owner. A sandbox's git asks for
    it on every fetch and push. Typed refusals: `GIT_CREDENTIAL_APP_ONLY` (the connector runs as a
    person's account), `GIT_CREDENTIALS_REPOSITORY_INVALID`, `APP_NOT_INSTALLED`,
    `GITHUB_APP_UNAVAILABLE`.

    Args:
        pod_id (UUID):
        slug (str):
        body (GitCredentialCreateRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | GitCredentialResponse]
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
    body: GitCredentialCreateRequest,
) -> ErrorResponse | GitCredentialResponse | None:
    """Get An App Git Token For One Repository

     For a connector that acts as the organization's GitHub App: an installation token on one repository,
    to read code or (with `write`) to push and open pull requests, lasting at most an hour. The
    installation is the one the organization holds on the repository's owner. A sandbox's git asks for
    it on every fetch and push. Typed refusals: `GIT_CREDENTIAL_APP_ONLY` (the connector runs as a
    person's account), `GIT_CREDENTIALS_REPOSITORY_INVALID`, `APP_NOT_INSTALLED`,
    `GITHUB_APP_UNAVAILABLE`.

    Args:
        pod_id (UUID):
        slug (str):
        body (GitCredentialCreateRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | GitCredentialResponse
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
    body: GitCredentialCreateRequest,
) -> Response[ErrorResponse | GitCredentialResponse]:
    """Get An App Git Token For One Repository

     For a connector that acts as the organization's GitHub App: an installation token on one repository,
    to read code or (with `write`) to push and open pull requests, lasting at most an hour. The
    installation is the one the organization holds on the repository's owner. A sandbox's git asks for
    it on every fetch and push. Typed refusals: `GIT_CREDENTIAL_APP_ONLY` (the connector runs as a
    person's account), `GIT_CREDENTIALS_REPOSITORY_INVALID`, `APP_NOT_INSTALLED`,
    `GITHUB_APP_UNAVAILABLE`.

    Args:
        pod_id (UUID):
        slug (str):
        body (GitCredentialCreateRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | GitCredentialResponse]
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
    body: GitCredentialCreateRequest,
) -> ErrorResponse | GitCredentialResponse | None:
    """Get An App Git Token For One Repository

     For a connector that acts as the organization's GitHub App: an installation token on one repository,
    to read code or (with `write`) to push and open pull requests, lasting at most an hour. The
    installation is the one the organization holds on the repository's owner. A sandbox's git asks for
    it on every fetch and push. Typed refusals: `GIT_CREDENTIAL_APP_ONLY` (the connector runs as a
    person's account), `GIT_CREDENTIALS_REPOSITORY_INVALID`, `APP_NOT_INSTALLED`,
    `GITHUB_APP_UNAVAILABLE`.

    Args:
        pod_id (UUID):
        slug (str):
        body (GitCredentialCreateRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | GitCredentialResponse
    """

    return (
        await asyncio_detailed(
            pod_id=pod_id,
            slug=slug,
            client=client,
            body=body,
        )
    ).parsed
