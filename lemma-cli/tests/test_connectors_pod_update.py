"""`lemma connectors pod-update`: change a pod connector in place.

`--installation` moves it to another installation of the same connector, named
or by id, looked up in the pod's organization -- not the client's stored one,
where the same name may mean nothing or something else.
"""

from __future__ import annotations

from types import SimpleNamespace

from typer.testing import CliRunner

from lemma_cli.cli_core.app import app
from lemma_cli.cli_core.commands import connectors

runner = CliRunner()

_ORG_DEFAULT = "33333333-3333-3333-3333-333333333333"
_ORG_POD = "44444444-4444-4444-4444-444444444444"
_POD = "22222222-2222-2222-2222-222222222222"


class _Client:
    """The pod lives in ``_ORG_POD``; the client was built for ``_ORG_DEFAULT``,
    and each organization lists only its own installations."""

    def __init__(self, org_id: str, captured: dict):
        self.org_id = org_id
        self._captured = captured
        installs = {
            _ORG_DEFAULT: [
                {"id": "ac-wrong", "name": "gh-ops", "connector_id": "github"}
            ],
            _ORG_POD: [
                {"id": "ac-old", "name": "gh-personal", "connector_id": "github"},
                {"id": "ac-new", "name": "gh-ops", "connector_id": "github"},
            ],
        }[org_id]
        self.connectors = SimpleNamespace(
            auth_configs=SimpleNamespace(
                list=lambda *, limit=100: {"items": list(installs)}
            )
        )
        self.pods = SimpleNamespace(
            get=lambda pod_id: {"id": pod_id, "organization_id": _ORG_POD}
        )

    def for_org(self, org_id: str) -> _Client:
        self._captured.setdefault("scoped_to", []).append(org_id)
        return _Client(org_id, self._captured)

    def pod(self, pod_id: str) -> SimpleNamespace:
        captured = self._captured

        class PodConnectors:
            def update_pod_connector(self, slug, changes):
                captured["update"] = {"pod": pod_id, "slug": slug, **changes}
                return {"slug": slug, **changes}

        return SimpleNamespace(connectors=PodConnectors(), pod_id=pod_id)


def _patch(patch_run, captured: dict) -> None:
    patch_run(
        connectors,
        client=_Client(_ORG_DEFAULT, captured),
        state=SimpleNamespace(
            config={"_runtime": {"org": None, "pod": None}}, output="json"
        ),
    )


def test_pod_update_moves_a_connector_to_an_installation_in_the_pods_org(
    patch_run,
):
    captured: dict = {}
    _patch(patch_run, captured)

    result = runner.invoke(
        app,
        [
            "connectors",
            "pod-update",
            "--pod",
            _POD,
            "github",
            "--installation",
            "gh-ops",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["scoped_to"] == [_ORG_POD]
    assert captured["update"] == {
        "pod": _POD,
        "slug": "github",
        "auth_config_id": "ac-new",
    }


def test_pod_update_takes_an_installation_id_and_other_changes(patch_run):
    captured: dict = {}
    _patch(patch_run, captured)

    result = runner.invoke(
        app,
        [
            "connectors",
            "pod-update",
            "--pod",
            _POD,
            "github",
            "--installation",
            "ac-new",
            "--mode",
            "shared",
            "--not-required",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["update"]["auth_config_id"] == "ac-new"
    assert captured["update"]["mode"] == "SHARED"
    assert captured["update"]["required"] is False


def test_pod_update_with_nothing_to_change_says_so(patch_run):
    captured: dict = {}
    _patch(patch_run, captured)

    result = runner.invoke(app, ["connectors", "pod-update", "--pod", _POD, "github"])

    assert result.exit_code != 0
    assert "update" not in captured


def _remove_client(captured: dict) -> SimpleNamespace:
    class PodConnectors:
        def remove_pod_connector(self, slug):
            captured["removed"] = slug

    return SimpleNamespace(
        pod=lambda pod_id: SimpleNamespace(connectors=PodConnectors(), pod_id=pod_id)
    )


def test_pod_remove_drops_the_connector_from_the_pod(patch_run):
    captured: dict = {}
    patch_run(
        connectors,
        client=_remove_client(captured),
        state=SimpleNamespace(config={"_runtime": {"pod": _POD}}, output="json"),
    )

    result = runner.invoke(
        app, ["connectors", "pod-remove", "--pod", _POD, "github", "--yes"]
    )

    assert result.exit_code == 0, result.output
    assert captured["removed"] == "github"


def test_pod_remove_refuses_without_yes_when_nobody_can_answer(patch_run):
    captured: dict = {}
    patch_run(
        connectors,
        client=_remove_client(captured),
        state=SimpleNamespace(config={"_runtime": {"pod": _POD}}, output="json"),
    )

    result = runner.invoke(app, ["connectors", "pod-remove", "--pod", _POD, "github"])

    assert result.exit_code == 1
    assert "removed" not in captured
