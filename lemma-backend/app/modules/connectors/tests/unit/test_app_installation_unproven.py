"""A call naming an owner whose installation is bound here, unproven.

The bot never acts on an unproven binding. It used to say the App was not
installed there, which sent admins to reinstall an App that was already
installed; the fix is an admin of that GitHub organization binding it.
"""

from __future__ import annotations

import pytest

from app.modules.connectors.domain.app_installation import (
    ORGANIZATION,
    AppInstallation,
    app_is_installed,
    pick_installation,
)
from app.modules.connectors.domain.pod_connector_errors import (
    AppInstallationUnprovenError,
    AppNotInstalledError,
)

pytestmark = pytest.mark.unit

PROVEN = AppInstallation("101", "lemma-platform", ORGANIZATION, "all", True)
UNPROVEN = AppInstallation("202", "acme", ORGANIZATION, "all", True, proven=False)
UNPROVEN_UNCHECKED = AppInstallation("303", proven=False)


def test_an_unproven_installation_never_counts():
    assert not UNPROVEN.counts
    assert not UNPROVEN.may_count
    assert not UNPROVEN_UNCHECKED.may_count
    assert not app_is_installed((UNPROVEN,))


def test_naming_the_owner_of_an_unproven_one_says_it_needs_binding():
    with pytest.raises(AppInstallationUnprovenError) as refused:
        pick_installation(
            (PROVEN, UNPROVEN), owner="ACME", slug="github", install_url="https://x"
        )

    assert refused.value.code == "APP_INSTALLATION_UNPROVEN"
    assert refused.value.status_code == 409
    assert refused.value.details == {"pod_connector": "github", "owners": ["acme"]}
    assert "admin of that GitHub organization" in refused.value.message


def test_the_proven_one_is_still_picked_for_its_owner():
    picked = pick_installation(
        (PROVEN, UNPROVEN), owner="lemma-platform", slug="github", install_url=None
    )

    assert picked is PROVEN


def test_an_owner_on_neither_is_still_not_installed():
    with pytest.raises(AppNotInstalledError):
        pick_installation(
            (PROVEN, UNPROVEN), owner="globex", slug="github", install_url=None
        )


def test_no_owner_and_only_unproven_ones_says_they_need_binding():
    with pytest.raises(AppInstallationUnprovenError) as refused:
        pick_installation(
            (UNPROVEN, UNPROVEN_UNCHECKED), owner=None, slug="github", install_url=None
        )

    assert refused.value.details["owners"] == ["acme"]


def test_an_unchecked_unproven_one_is_not_named():
    with pytest.raises(AppNotInstalledError):
        pick_installation(
            (UNPROVEN_UNCHECKED,), owner=None, slug="github", install_url=None
        )
