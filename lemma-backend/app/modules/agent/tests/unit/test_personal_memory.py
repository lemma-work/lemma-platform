"""One person's memory stays out of a chat other people read."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.agent.domain.agent_memory_paths import agent_memory_paths_for_name
from app.modules.agent.domain.personal_memory import (
    PersonalMemory,
    is_personal_memory,
    personal_memory_for,
    personal_memory_refusal,
)
from app.modules.agent.infrastructure.tools.pod.memory_pass_tools import MemoryScope

pytestmark = pytest.mark.unit

_ME = uuid4()


@pytest.mark.parametrize(
    ("shared", "allowed", "access"),
    [
        (False, False, PersonalMemory.FULL),
        (False, True, PersonalMemory.FULL),
        (True, False, PersonalMemory.NONE),
        (True, True, PersonalMemory.READ),
    ],
)
def test_only_a_shared_chat_limits_it(shared, allowed, access):
    assert personal_memory_for(shared=shared, allowed_in_shared=allowed) is access


def test_only_what_agents_keep_about_a_person_counts():
    for path in ("/me/AGENTS.md", "/me/agents/lem/x.md", f"/{_ME}/agents/lem/x.md"):
        assert is_personal_memory(path, user_id=_ME), path
    # Their files, and the run's own working directory, are not memory.
    for path in ("/me/c/2026-12-23/plan.md", "/me/taxes.pdf", "/memory/AGENTS.md"):
        assert not is_personal_memory(path, user_id=_ME), path


def test_a_shared_chat_never_writes_it_and_reads_it_only_if_allowed():
    def refused(access, *, write):
        return personal_memory_refusal(
            access, "/me/AGENTS.md", user_id=_ME, write=write
        )

    assert refused(PersonalMemory.FULL, write=True) is None
    assert refused(PersonalMemory.READ, write=False) is None
    assert refused(PersonalMemory.READ, write=True)
    assert refused(PersonalMemory.NONE, write=False)
    assert refused(PersonalMemory.NONE, write=True)


def test_the_pass_after_a_shared_chat_keeps_only_shared_memory():
    paths = agent_memory_paths_for_name("lem")
    scope = MemoryScope(paths, personal=PersonalMemory.NONE)
    assert scope.refusal(paths.personal_index, write=True) is not None
    assert scope.refusal(paths.personal_agent_index, write=False) is not None
    assert scope.refusal(paths.pod_index, write=True) is None
