"""Which Mac's browser the seam names: only this machine's own Agent Host's.

The backend reaches Chrome on its own loopback, so another of the person's
Macs -- however recently seen -- is never the answer here.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.modules.workspace.services.host_browser import placement

_THIS_MAC = UUID(int=1)


def _yes() -> bool:
    return True


@pytest.fixture(autouse=True)
def _desktop(monkeypatch):
    monkeypatch.setattr(placement.workspace_settings, "browser_in_linux_sandbox", False)


def _reporting(host_id: UUID):
    asked: list[frozenset[UUID]] = []

    async def reported(_user_id, *, among):
        asked.append(among)
        if host_id not in among:
            return None
        return host_id, SimpleNamespace(cdp_port=4242, profile=None, installed=True)

    return reported, asked


async def test_this_macs_browser_is_the_one_on_its_loopback():
    reported, asked = _reporting(_THIS_MAC)
    browser = await placement.host_browser_for(
        uuid4(),
        local_host_ids=lambda: frozenset({_THIS_MAC}),
        reported=reported,
        is_desktop=_yes,
    )
    assert browser is not None and browser.host_id == _THIS_MAC
    assert browser.cdp_port == 4242
    assert asked == [frozenset({_THIS_MAC})]


async def test_another_mac_seen_more_recently_is_never_asked_for():
    reported, asked = _reporting(UUID(int=2))
    browser = await placement.host_browser_for(
        uuid4(),
        local_host_ids=lambda: frozenset({_THIS_MAC}),
        reported=reported,
        is_desktop=_yes,
    )
    assert browser is None
    assert asked == [frozenset({_THIS_MAC})]


async def test_with_no_agent_host_here_the_browser_is_the_vms():
    async def reported(_user_id, *, among):
        raise AssertionError("asked")

    browser = await placement.host_browser_for(
        uuid4(), local_host_ids=frozenset, reported=reported, is_desktop=_yes
    )
    assert browser is None
