"""Where the access page asks for its ticket."""

from __future__ import annotations

import json
import re

import pytest

from app.core.config import settings
from app.modules.apps.api.app_access_page import render_app_access_page


def _config(page: str) -> dict[str, str]:
    match = re.search(r"startAppAccess\((\{.*?\})\);", page)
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
