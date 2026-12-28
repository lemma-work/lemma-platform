"""What an open process stream sends once its app may no longer read it."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.workspace.api.controllers.machine_processes_controller import (
    _pump_output,
)


@dataclass
class _Opened:
    allowed: bool = True
    machine: SimpleNamespace = field(
        default_factory=lambda: SimpleNamespace(id=uuid4())
    )

    async def still_allowed(self) -> bool:
        return self.allowed


@dataclass
class _Socket:
    sent: list[dict[str, object]] = field(default_factory=list)

    async def send_json(self, message: dict[str, object]) -> None:
        self.sent.append(message)


@pytest.mark.parametrize("revoked", [True, False])
async def test_output_read_while_access_was_taken_away_is_not_sent(revoked: bool):
    opened, socket = _Opened(), _Socket()

    class _Processes:
        async def output(self, machine_id, process_id, *, after_sequence, wait_seconds):
            opened.allowed = not revoked
            return SimpleNamespace(
                chunks=[SimpleNamespace(sequence=1, channel="stdout", data=b"hello")],
                next_sequence=1,
                state="exited",
                exit_code=0,
            )

    await _pump_output(socket, _Processes(), opened, str(uuid4()), 0)

    assert [message["type"] for message in socket.sent] == (
        [] if revoked else ["output", "exit"]
    )
