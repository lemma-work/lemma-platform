"""Where the access page asks for its ticket."""

from __future__ import annotations

import json
import re

import pytest

from app.core.config import settings
from app.modules.apps.api.app_access_page import render_app_access_page


def _config(page: str) -> dict[str, str]:
    match = re.search(r"startAppAccess\((\{[^{}]*\})\);</script>", page)
    assert match is not None, page
    return json.loads(match.group(1))


def test_the_ticket_is_asked_for_on_the_app_origin_where_apps_call_the_api_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Desktop the API host is another site to WebKit, so asking it carried
    no session: every private app answered "sign in", and signing in from the
    app's window was refused. Through `/_lemma` the request is the app's own,
    and the session cookie rides along."""
    monkeypatch.setattr(settings, "app_api_via_app_origin", True)

    assert _config(render_app_access_page())["apiUrl"] == "/_lemma"


def test_elsewhere_the_ticket_is_asked_for_at_the_api_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "app_api_via_app_origin", False)

    assert _config(render_app_access_page())["apiUrl"] == settings.api_url


def test_the_page_carries_its_own_script_and_loads_no_sdk() -> None:
    """The page loaded all of `lemma-client.js` -- about a megabyte, fetched
    again on every visit -- to call one function: most of the second a first
    visit to any private app spent before it opened."""
    page = render_app_access_page()

    assert "lemma-client.js" not in page
    assert "<script src=" not in page
    assert "window.LemmaAppAccess.startAppAccess(" in page
    assert len(page.encode()) < 32 * 1024
    # One closing tag per script element: nothing inside ends it early.
    assert page.lower().count("</script") == page.lower().count("<script")


def test_without_the_gate_bundle_the_page_loads_the_sdk_instead(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "app_access_script_path", None)
    monkeypatch.setattr(
        type(settings), "resolve_app_access_script_path", lambda self: None
    )

    page = render_app_access_page()

    assert "/public/sdk/lemma-client.js" in page
    assert "window.LemmaClient.startAppAccess(" in page
    assert _config(page)["homeUrl"] == settings.frontend_url
