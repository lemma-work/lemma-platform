from http import HTTPStatus
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.github_installation_holders_schema import GithubInstallationHoldersSchema
from ...types import UNSET, Response


def _get_kwargs(
    organization_id: UUID,
    installation_id: str,
    *,
    account_id: UUID,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_account_id = str(account_id)
    params["account_id"] = json_account_id

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/organizations/{organization_id}/connectors/github/installations/{installation_id}/holders".format(
            organization_id=quote(str(organization_id), safe=""),
            installation_id=quote(str(installation_id), safe=""),
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | GithubInstallationHoldersSchema | None:
    if response.status_code == 200:
        response_200 = GithubInstallationHoldersSchema.from_dict(response.json())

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
) -> Response[ErrorResponse | GithubInstallationHoldersSchema]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    organization_id: UUID,
    installation_id: str,
    *,
    client: AuthenticatedClient | Client,
    account_id: UUID,
) -> Response[ErrorResponse | GithubInstallationHoldersSchema]:
    """Organizations Using A GitHub Installation

     Every Lemma organization holding this GitHub App installation, for an admin of it on GitHub: its
    GitHub user, or an admin of the GitHub organization it is installed on. GitHub is asked with
    `account_id`'s token; anyone else is refused.

    Args:
        organization_id (UUID):
        installation_id (str):
        account_id (UUID): A GitHub account of yours in this organization. GitHub is asked, with
            its token, whether you administer the installation.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | GithubInstallationHoldersSchema]
    """

    kwargs = _get_kwargs(
        organization_id=organization_id,
        installation_id=installation_id,
        account_id=account_id,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    organization_id: UUID,
    installation_id: str,
    *,
    client: AuthenticatedClient | Client,
    account_id: UUID,
) -> ErrorResponse | GithubInstallationHoldersSchema | None:
    """Organizations Using A GitHub Installation

     Every Lemma organization holding this GitHub App installation, for an admin of it on GitHub: its
    GitHub user, or an admin of the GitHub organization it is installed on. GitHub is asked with
    `account_id`'s token; anyone else is refused.

    Args:
        organization_id (UUID):
        installation_id (str):
        account_id (UUID): A GitHub account of yours in this organization. GitHub is asked, with
            its token, whether you administer the installation.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | GithubInstallationHoldersSchema
    """

    return sync_detailed(
        organization_id=organization_id,
        installation_id=installation_id,
        client=client,
        account_id=account_id,
    ).parsed


async def asyncio_detailed(
    organization_id: UUID,
    installation_id: str,
    *,
    client: AuthenticatedClient | Client,
    account_id: UUID,
) -> Response[ErrorResponse | GithubInstallationHoldersSchema]:
    """Organizations Using A GitHub Installation

     Every Lemma organization holding this GitHub App installation, for an admin of it on GitHub: its
    GitHub user, or an admin of the GitHub organization it is installed on. GitHub is asked with
    `account_id`'s token; anyone else is refused.

    Args:
        organization_id (UUID):
        installation_id (str):
        account_id (UUID): A GitHub account of yours in this organization. GitHub is asked, with
            its token, whether you administer the installation.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | GithubInstallationHoldersSchema]
    """

    kwargs = _get_kwargs(
        organization_id=organization_id,
        installation_id=installation_id,
        account_id=account_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    organization_id: UUID,
    installation_id: str,
    *,
    client: AuthenticatedClient | Client,
    account_id: UUID,
) -> ErrorResponse | GithubInstallationHoldersSchema | None:
    """Organizations Using A GitHub Installation

     Every Lemma organization holding this GitHub App installation, for an admin of it on GitHub: its
    GitHub user, or an admin of the GitHub organization it is installed on. GitHub is asked with
    `account_id`'s token; anyone else is refused.

    Args:
        organization_id (UUID):
        installation_id (str):
        account_id (UUID): A GitHub account of yours in this organization. GitHub is asked, with
            its token, whether you administer the installation.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | GithubInstallationHoldersSchema
    """

    return (
        await asyncio_detailed(
            organization_id=organization_id,
            installation_id=installation_id,
            client=client,
            account_id=account_id,
        )
    ).parsed
