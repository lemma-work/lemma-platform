from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error_response import ErrorResponse
from ...models.row_request import RowRequest
from ...models.row_response import RowResponse
from ...types import Response


def _get_kwargs(
    public_key: str,
    *,
    body: RowRequest,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/public/web/{public_key}/rows".format(
            public_key=quote(str(public_key), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> ErrorResponse | RowResponse | None:
    if response.status_code == 201:
        response_201 = RowResponse.from_dict(response.json())

        return response_201

    if response.status_code == 422:
        response_422 = ErrorResponse.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[ErrorResponse | RowResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    public_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: RowRequest,
) -> Response[ErrorResponse | RowResponse]:
    """Web Add Row

     Add one row to a table the pod opened to visitors. Nothing is read back.

    Args:
        public_key (str):
        body (RowRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | RowResponse]
    """

    kwargs = _get_kwargs(
        public_key=public_key,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    public_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: RowRequest,
) -> ErrorResponse | RowResponse | None:
    """Web Add Row

     Add one row to a table the pod opened to visitors. Nothing is read back.

    Args:
        public_key (str):
        body (RowRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | RowResponse
    """

    return sync_detailed(
        public_key=public_key,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    public_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: RowRequest,
) -> Response[ErrorResponse | RowResponse]:
    """Web Add Row

     Add one row to a table the pod opened to visitors. Nothing is read back.

    Args:
        public_key (str):
        body (RowRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ErrorResponse | RowResponse]
    """

    kwargs = _get_kwargs(
        public_key=public_key,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    public_key: str,
    *,
    client: AuthenticatedClient | Client,
    body: RowRequest,
) -> ErrorResponse | RowResponse | None:
    """Web Add Row

     Add one row to a table the pod opened to visitors. Nothing is read back.

    Args:
        public_key (str):
        body (RowRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ErrorResponse | RowResponse
    """

    return (
        await asyncio_detailed(
            public_key=public_key,
            client=client,
            body=body,
        )
    ).parsed
