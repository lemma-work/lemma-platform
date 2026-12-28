"""A route that requires a person refuses a workload's token, and only that.

Member-management / membership-minting endpoints declare ``require_person`` so a
delegated agent cannot confer membership on the invoking user's behalf, while
human admins are unaffected.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TypedDict

import pytest

from app.core.api.actor_policy import WORKLOAD_NOT_ALLOWED, require_person
from app.core.domain.errors import DomainError


def _request(delegation_claims: object | None) -> SimpleNamespace:
    """Just the part of a ``Request`` the gate reads."""
    return SimpleNamespace(state=SimpleNamespace(delegation_claims=delegation_claims))


@pytest.mark.asyncio
async def test_a_workload_token_is_refused():
    dependency = require_person("approve join requests").dependency

    with pytest.raises(DomainError) as exc:
        await dependency(_request({"actor_type": "AGENT"}))

    assert exc.value.status_code == 403
    assert exc.value.code == WORKLOAD_NOT_ALLOWED
    assert "approve join requests" in str(exc.value)


@pytest.mark.asyncio
async def test_a_person_passes():
    dependency = require_person("approve join requests").dependency

    # No raise for a human actor.
    await dependency(_request(None))


@pytest.mark.asyncio
async def test_a_request_that_never_set_claims_passes():
    dependency = require_person("approve join requests").dependency

    await dependency(SimpleNamespace(state=SimpleNamespace()))


def _claims() -> SimpleNamespace:
    return SimpleNamespace(
        session_id="conversation-1",
        invoked_by_user_id="person-1",
        actor_type=SimpleNamespace(value="AGENT"),
        actor_id="agent-1",
    )


class _ApprovalLookup(TypedDict):
    session_id: str | None
    person_user_id: object
    workload_actor_id: str | None
    permission_id: str


def _approving(monkeypatch, approved: bool) -> list[_ApprovalLookup]:
    asked: list[_ApprovalLookup] = []

    async def _has_session_approval(
        *,
        session_id: str | None,
        person_user_id: object,
        workload_actor_id: str | None,
        permission_id: str,
    ) -> bool:
        asked.append(
            _ApprovalLookup(
                session_id=session_id,
                person_user_id=person_user_id,
                workload_actor_id=workload_actor_id,
                permission_id=permission_id,
            )
        )
        return approved

    monkeypatch.setattr(
        "app.core.authorization.session_approvals.has_session_approval",
        _has_session_approval,
    )
    return asked


@pytest.mark.asyncio
async def test_an_agent_is_asked_to_get_its_persons_approval(monkeypatch):
    """Refused with an approvable code naming the permission, so the agent is
    handed ``needs_approval`` and its person a card, not a dead end."""
    from app.core.api.actor_policy import require_person_or_approval
    from app.core.authorization.session_approvals import (
        APPROVABLE_REFUSALS,
        PERSON_APPROVAL_REQUIRED,
    )

    asked = _approving(monkeypatch, approved=False)
    dependency = require_person_or_approval(
        "pod.member.manage", "approve join requests", open_to_apps=False
    ).dependency

    with pytest.raises(DomainError) as exc:
        await dependency(_request(_claims()))

    assert exc.value.code == PERSON_APPROVAL_REQUIRED
    assert exc.value.code in APPROVABLE_REFUSALS
    assert exc.value.details == {"permission_ids": ["pod.member.manage"]}
    assert asked[0]["workload_actor_id"] == "agent:agent-1"
    assert asked[0]["person_user_id"] == "person-1"


@pytest.mark.asyncio
async def test_an_agent_its_person_approved_passes(monkeypatch):
    from app.core.api.actor_policy import require_person_or_approval

    _approving(monkeypatch, approved=True)
    dependency = require_person_or_approval(
        "pod.member.manage", "approve join requests", open_to_apps=False
    ).dependency

    await dependency(_request(_claims()))


@pytest.mark.asyncio
async def test_an_apps_page_is_refused_where_the_act_is_the_viewers_consent():
    from app.core.api.actor_policy import APP_PERSON_ONLY, require_person_or_approval

    dependency = require_person_or_approval(
        "connector.account.share", "share a connected account", open_to_apps=False
    ).dependency
    request = SimpleNamespace(
        state=SimpleNamespace(delegation_claims=None, app_request=object())
    )

    with pytest.raises(DomainError) as exc:
        await dependency(request)

    assert exc.value.code == APP_PERSON_ONLY


@pytest.mark.asyncio
async def test_an_apps_page_passes_where_the_authorizer_bounds_it():
    from app.core.api.actor_policy import require_person_or_approval

    dependency = require_person_or_approval(
        "pod.update", "open a function to contacts", open_to_apps=True
    ).dependency
    request = SimpleNamespace(
        state=SimpleNamespace(delegation_claims=None, app_request=object())
    )

    await dependency(request)


@pytest.mark.asyncio
async def test_an_approval_is_no_say_so_in_another_pod(monkeypatch):
    """A token for one pod, approved there, deciding a join request in another
    pod its person runs: refused before the approval is even asked."""
    from app.core.api.actor_policy import require_person_or_approval

    asked = _approving(monkeypatch, approved=True)
    claims = _claims()
    claims.pod_id = "pod-a"
    dependency = require_person_or_approval(
        "pod.member.manage", "approve join requests", open_to_apps=False
    ).dependency
    request = SimpleNamespace(
        state=SimpleNamespace(delegation_claims=claims),
        path_params={"pod_id": "pod-b"},
    )

    with pytest.raises(DomainError) as exc:
        await dependency(request)

    assert exc.value.code == WORKLOAD_NOT_ALLOWED
    assert asked == []


@pytest.mark.asyncio
async def test_its_own_pod_spelled_in_capitals_is_still_its_own(monkeypatch):
    from uuid import uuid4

    from app.core.api.actor_policy import require_person_or_approval

    _approving(monkeypatch, approved=True)
    pod = uuid4()
    claims = _claims()
    claims.pod_id = pod
    dependency = require_person_or_approval(
        "pod.member.manage", "approve join requests", open_to_apps=False
    ).dependency

    await dependency(
        SimpleNamespace(
            state=SimpleNamespace(delegation_claims=claims),
            path_params={"pod_id": str(pod).upper()},
        )
    )
    with pytest.raises(DomainError):
        await dependency(
            SimpleNamespace(
                state=SimpleNamespace(delegation_claims=claims),
                path_params={"pod_id": "not-a-pod"},
            )
        )
