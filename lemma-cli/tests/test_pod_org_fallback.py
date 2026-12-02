"""A stale default pod must not end a command that has an organization anyway."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import typer
from lemma_sdk.errors import LemmaNotFoundError

from lemma_cli.cli_core import context

ORG = "99999999-9999-4999-8999-999999999999"


class _Pods:
    """No pod by any name: ``get`` is a 404 and the org's list is empty."""

    def get(self, selector):
        raise LemmaNotFoundError(status_code=404, message="not found")

    def list(self, *, limit=100, page_token=None):
        return {"items": [], "next_page_token": None}


def _client():
    client = SimpleNamespace(pods=_Pods())
    client.for_org = lambda _org: client
    return client


def _state():
    return SimpleNamespace(
        server="test",
        base_url="https://api.test",
        server_source="config",
        config={"defaults": {"pod_id": "old-pod"}},
    )


def test_a_stale_default_pod_falls_back_to_lemma_org_id(monkeypatch, capsys):
    monkeypatch.setenv("LEMMA_ORG_ID", ORG)
    monkeypatch.delenv("LEMMA_POD_ID", raising=False)

    assert context.org_for(_client(), _state()) == ORG
    # Nothing is reported about a pod the command never needed.
    assert "old-pod" not in capsys.readouterr().err


def test_a_stale_pod_with_no_org_to_fall_back_on_still_fails(monkeypatch):
    monkeypatch.delenv("LEMMA_ORG_ID", raising=False)
    monkeypatch.delenv("LEMMA_POD_ID", raising=False)

    with pytest.raises(typer.Exit):
        context.pod_org_id(_client(), _state(), strict=True)
