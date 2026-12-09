"""Which coordinator a call gets, and the agent coordinator's side of a turn."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import uuid4

import pytest

from app.modules.calls.config import calls_settings
from app.modules.calls.domain.board import TaskState
from app.modules.calls.services.agent_coordinator import AgentCoordinator
from app.modules.calls.services.agents import CallAgents
from app.modules.calls.services.caller import Party
from app.modules.calls.services.coordinator import Handled, Turn
from app.modules.calls.services.decision_coordinator import DecisionCoordinator
from app.modules.calls.services.gate import Caller, Route
from app.modules.calls.services.hold import _coordinator, _coordinator_from
from app.modules.calls.services.signals import TaskUpdate

pytestmark = pytest.mark.unit


class Team:
    def __init__(self) -> None:
        self.turns: list[str] = []

    async def send_turn(self, content: str) -> None:
        self.turns.append(content)


def test_a_call_gets_the_coordinator_it_asks_for_else_the_configured_one() -> None:
    assert _coordinator_from("decision") == "decision"
    assert _coordinator_from("agent") == "agent"
    assert _coordinator_from("something else") == calls_settings.call_coordinator
    assert _coordinator_from(None) == calls_settings.call_coordinator

    party = Party(user_id=uuid4(), pod_id=uuid4())
    agents = CallAgents(call_id=uuid4(), party=party)
    caller = Caller(
        user_id=party.user_id,
        organization_id=None,
        pod_id=party.pod_id,
        call_id=agents.call_id,
    )
    assert isinstance(
        _coordinator("decision", agents, party, caller), DecisionCoordinator
    )
    assert isinstance(_coordinator("agent", agents, party, caller), AgentCoordinator)


async def test_the_agent_coordinator_sends_on_only_what_the_gate_calls_work() -> None:
    asked: list[tuple[str, str]] = []

    async def gate(turn: str, recent: Sequence[str], status: str) -> Route:
        asked.append((turn, status))
        return Route.VOICE if turn == "okay" else Route.TEAM

    team = Team()
    coordinator = AgentCoordinator(team=team, gate=gate)

    def turn(text: str) -> Turn:
        return Turn(
            text=text, recent=[], unsent=["Caller: okay"], status="[team] tasks"
        )

    assert await coordinator.take(turn("okay")) is Handled.VOICE
    assert team.turns == []
    assert await coordinator.take(turn("book the hall")) is Handled.PASSED_ON
    [sent] = team.turns
    assert sent.startswith("[caller] book the hall")
    assert "Said on the call since your last turn (not sent to you):\nCaller: okay" in (
        sent
    )
    assert asked == [("okay", "[team] tasks"), ("book the hall", "[team] tasks")]
    # The coordinator agent hears every report itself; nothing is said for it.
    update = TaskUpdate(uuid4(), TaskState.DONE, report="done")
    assert await coordinator.reported(update, label="x", status="", recent=[]) == ()
