"""How far a run may use the memory only its person can read.

A run in a shared chat answers in front of other people. What the agent keeps
about one person (``/me/AGENTS.md`` and ``/me/agents/``) stays out of it unless
that person said otherwise (``UserPreferences.memory_in_shared_chats``), and
nothing is written there from one either way: what several people said in a
group is not one person's memory. The rest of ``/me`` -- their files, the run's
own working directory -- is untouched, and so is the Lemma's shared memory.
"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from app.modules.agent.domain.agent_memory_paths import PERSONAL_MEMORY_INDEX

_PERSONAL_AGENTS = "/me/agents"


class PersonalMemory(StrEnum):
    #: Read and written: a chat only this person reads.
    FULL = "FULL"
    #: Read, never written: a shared chat, for somebody who allows it there.
    READ = "READ"
    #: Neither: a shared chat, for everybody else.
    NONE = "NONE"


def personal_memory_for(*, shared: bool, allowed_in_shared: bool) -> PersonalMemory:
    if not shared:
        return PersonalMemory.FULL
    return PersonalMemory.READ if allowed_in_shared else PersonalMemory.NONE


def is_personal_memory(path: str, *, user_id: UUID | None) -> bool:
    """Whether ``path`` is what agents keep about this person, in either form
    a tool meets it: ``/me/...``, or the stored ``/{user id}/...``."""
    own = f"/{user_id}/"
    if user_id is not None and path.startswith(own):
        path = f"/me/{path.removeprefix(own)}"
    return path == PERSONAL_MEMORY_INDEX or (
        path == _PERSONAL_AGENTS or path.startswith(f"{_PERSONAL_AGENTS}/")
    )


def personal_memory_refusal(
    access: PersonalMemory, path: str, *, user_id: UUID | None, write: bool
) -> str | None:
    """Why this run may not touch ``path``; ``None`` when it may."""
    if access is PersonalMemory.FULL or not is_personal_memory(path, user_id=user_id):
        return None
    if write:
        return (
            "This is a shared chat, so nothing is written to one person's own "
            "memory from it. Keep what the team should know under /memory."
        )
    if access is PersonalMemory.READ:
        return None
    return (
        "This is a shared chat, and this person's own memory is not used in "
        "shared chats. They can change that in their settings."
    )


__all__ = [
    "PersonalMemory",
    "is_personal_memory",
    "personal_memory_for",
    "personal_memory_refusal",
]
