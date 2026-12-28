"""An error the app never handled is still an answer a browser may read.

The 500 for an unhandled exception, and the 503 for a database that could not
take the request, are written by Starlette's outermost layer. The CORS policy
sits inside that, so its headers never reached them: the page was told of a
CORS failure, with the status, the body and ``Retry-After`` withheld, and a
busy database looked like a misconfigured origin.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

import app.app as appmod
from app.core.api.exception_handlers import register_exception_handlers
from app.core.config import settings
from app.modules.agent_surfaces.api.public_cors import PublicWebCORSMiddleware

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

APP_PAGE = "https://orders.apps.cors.test"


@pytest.fixture
async def browser(monkeypatch) -> AsyncIterator[AsyncClient]:
    """The app's own policy, installed as ``create_app`` installs it."""
    monkeypatch.setattr(settings, "app_base_domain", "apps.cors.test")
    served = FastAPI()
    register_exception_handlers(served)
    served.add_middleware(PublicWebCORSMiddleware, everything_else=appmod._app_cors)

    @served.get("/fine")
    async def fine() -> dict[str, bool]:
        return {"ok": True}

    @served.get("/crash")
    async def crash() -> None:
        raise RuntimeError("nobody handled this")

    @served.get("/no-connection")
    async def no_connection() -> None:
        raise PoolTimeoutError("QueuePool limit of size 10 reached")

    @served.get("/refused")
    async def refused() -> None:
        raise HTTPException(status_code=403, detail="No.")

    async with AsyncClient(
        transport=ASGITransport(app=served, raise_app_exceptions=False),
        base_url="https://api.cors.test",
    ) as client:
        yield client


def _readable_by(response: Response, origin: str) -> bool:
    headers = response.headers
    return (
        headers.get_list("access-control-allow-origin") == [origin]
        and headers.get("access-control-allow-credentials") == "true"
        and "Origin" in headers.get("vary", "")
    )


@pytest.mark.parametrize(
    ("path", "status_code", "code"),
    [
        ("/crash", 500, "INTERNAL_ERROR"),
        ("/no-connection", 503, "DATABASE_UNAVAILABLE"),
    ],
)
async def test_a_page_reads_an_error_nothing_handled(browser, path, status_code, code):
    response = await browser.get(path, headers={"Origin": APP_PAGE})

    assert response.status_code == status_code
    assert response.json()["code"] == code
    assert _readable_by(response, APP_PAGE), response.headers


async def test_a_page_may_read_when_to_retry(browser):
    response = await browser.get("/no-connection", headers={"Origin": APP_PAGE})

    assert response.headers["retry-after"] == "2"
    exposed = response.headers.get("access-control-expose-headers", "")
    assert "Retry-After" in exposed


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://elsewhere.test"}])
async def test_an_origin_the_policy_refuses_is_not_let_in_by_an_error(browser, headers):
    """The CLI, a webhook and a server send no Origin at all: served as ever."""
    assert (await browser.get("/fine", headers=headers)).status_code == 200

    response = await browser.get("/no-connection", headers=headers)

    assert response.status_code == 503
    assert response.json()["code"] == "DATABASE_UNAVAILABLE"
    assert "access-control-allow-origin" not in response.headers
    assert "access-control-allow-credentials" not in response.headers


async def test_an_error_the_app_answered_names_the_origin_once(browser):
    response = await browser.get("/refused", headers={"Origin": APP_PAGE})

    assert response.status_code == 403
    assert _readable_by(response, APP_PAGE), response.headers
