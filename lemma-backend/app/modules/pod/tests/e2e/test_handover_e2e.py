"""One person's work handed to another member, end to end.

What moves: the resources they own, the rows that are theirs, their team
automations (paused until the new person says yes). What does not: what only
they could see while they are still here, their personal automations, and
anything the person asking could not already control.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.work import WorkClass
from app.core.infrastructure.work.testing import run_until_idle
from app.modules.schedule.tests.e2e.trigger_work_support import create_pod
from app.modules.test_support.e2e_authz import (
    add_pod_member,
    auth_headers,
    invite_org_member,
    signup_user,
)

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio, pytest.mark.drives_work]


class _Pod:
    """A pod with its admin, an editor whose work moves, and who takes it on."""

    def __init__(self, admin: AsyncClient, anon: AsyncClient, pod_id: str) -> None:
        self.admin = admin
        self.anon = anon
        self.id = pod_id
        self.leaver: dict = {}
        self.leaver_member: dict = {}
        self.taker: dict = {}

    async def call(self, method: str, path: str, *, by=None, ok: int = 200, **kwargs):
        client = self.anon if by else self.admin
        headers = auth_headers(by) if by else None
        response = await client.request(
            method, f"/pods/{self.id}{path}", headers=headers, **kwargs
        )
        assert response.status_code == ok, response.text
        return response.json() if response.content else None

    async def hand_over(self, *, ok: int = 202, by=None, **fields):
        body = {
            "from_user_id": self.leaver["id"],
            "to_user_id": self.taker["id"],
            **fields,
        }
        answer = await self.call("POST", "/handover", by=by, ok=ok, json=body)
        if ok == 202:
            await run_until_idle(async_session_maker, classes=[WorkClass.EVENTS])
        return answer

    async def remove_leaver(self) -> None:
        await self.call(
            "DELETE", f"/members/{self.leaver_member['pod_member_id']}", ok=204
        )


@pytest.fixture
async def pod(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
) -> _Pod:
    org_id = fixed_test_org["id"]
    made = _Pod(
        authenticated_client,
        async_client,
        str(await create_pod(authenticated_client, org_id)),
    )
    for name in ("leaver", "taker"):
        user = await signup_user(async_client, f"handover-{name}")
        org_member = await invite_org_member(
            authenticated_client, async_client, org_id=org_id, user=user
        )
        member = await add_pod_member(
            authenticated_client,
            pod_id=made.id,
            organization_member_id=org_member["id"],
            role="POD_EDITOR",
        )
        setattr(made, name, user)
        if name == "leaver":
            made.leaver_member = member
    return made


async def _table(pod: _Pod, *, by=None, **fields) -> str:
    name = f"deals_{uuid4().hex[:8]}"
    await pod.call(
        "POST",
        "/datastore/tables",
        by=by,
        ok=201,
        json={"name": name, "columns": [{"name": "title", "type": "TEXT"}], **fields},
    )
    return name


async def _titles(pod: _Pod, table: str, *, by) -> list[str]:
    page = await pod.call("GET", f"/datastore/tables/{table}/records", by=by)
    return sorted(row["title"] for row in page["items"])


async def _write(pod: _Pod, table: str, title: str, *, by=None) -> None:
    await pod.call(
        "POST",
        f"/datastore/tables/{table}/records",
        by=by,
        ok=201,
        json={"data": {"title": title}},
    )


async def test_rows_on_a_per_user_table_follow_the_work(pod: _Pod):
    table = await _table(pod, enable_rls=True)
    await _write(pod, table, "Acme", by=pod.leaver)
    await _write(pod, table, "Globex", by=pod.taker)

    await pod.hand_over()

    assert await _titles(pod, table, by=pod.taker) == ["Acme", "Globex"]
    assert await _titles(pod, table, by=pod.leaver) == []


async def test_a_table_its_owner_sees_all_of_goes_to_the_new_owner(pod: _Pod):
    """Its row policies name the owner, so they are written again."""
    table = await _table(pod, by=pod.leaver, enable_rls=True)
    await pod.call(
        "PUT",
        f"/datastore/tables/{table}/access",
        by=pod.leaver,
        json={
            "roles": {"POD_ADMIN": {"see": "ALL", "change": "ALL", "reassign": True}},
            "everyone": {"see": "OWN", "change": "OWN"},
        },
    )
    await _write(pod, table, "Initech")

    await pod.hand_over()

    seen = await pod.call(
        "GET", f"/datastore/tables/{table}/records?mode=VISIBLE", by=pod.taker
    )
    assert [row["title"] for row in seen["items"]] == ["Initech"]


async def test_rows_the_asker_may_not_see_stay_where_they_are(pod: _Pod):
    """The rules keep every row but their own from admins, so an admin cannot
    use a handover to move -- to themselves, say -- what they may not read."""
    table = await _table(pod, by=pod.leaver, enable_rls=True)
    await pod.call(
        "PUT",
        f"/datastore/tables/{table}/access",
        by=pod.leaver,
        json={"everyone": {"see": "OWN", "change": "OWN"}},
    )
    await _write(pod, table, "Private", by=pod.leaver)

    await pod.hand_over()

    assert await _titles(pod, table, by=pod.leaver) == ["Private"]
    assert await _titles(pod, table, by=pod.taker) == []


async def _schedule(pod: _Pod, kind: str) -> dict:
    return await pod.call(
        "POST",
        "/schedules",
        by=pod.leaver,
        ok=201,
        json={
            "name": f"schedule-{uuid4().hex[:8]}",
            "schedule_type": "TIME",
            "agent_name": "POD_DEFAULT",
            "instruction": "Say hello.",
            "config": {"cron": "*/15 * * * *"},
            "visibility": "POD",
            "kind": kind,
        },
    )


async def test_a_team_automation_waits_for_its_new_person_to_say_yes(pod: _Pod):
    team = await _schedule(pod, "TEAM")
    personal = await _schedule(pod, "PERSONAL")
    before = await pod.call("GET", f"/handover/{pod.leaver['id']}")
    [automations] = [
        kind for kind in before["resources"] if kind["resource_type"] == "schedule"
    ]
    # The one that would move; the personal one is not part of the job.
    assert (automations["count"], automations["personal_count"]) == (1, 0)

    await pod.hand_over()

    waiting = await pod.call("GET", f"/schedules/{team['id']}")
    assert waiting["is_active"] is False
    assert waiting["paused_reason"] == "NEEDS_YOUR_SETUP"
    assert waiting["user_id"] == pod.taker["id"]
    untouched = await pod.call("GET", f"/schedules/{personal['id']}")
    assert untouched["is_active"] is True
    assert untouched["user_id"] == pod.leaver["id"]

    # The admin turns it on: it runs as them, not as somebody who never agreed.
    on = await pod.call("PATCH", f"/schedules/{team['id']}", json={"is_active": True})
    assert on["is_active"] is True
    assert on["user_id"] not in {pod.taker["id"], pod.leaver["id"]}


async def test_what_only_they_could_see_moves_only_once_they_have_left(pod: _Pod):
    await _table(pod, by=pod.leaver, visibility="PERSONAL")

    work = await pod.call("GET", f"/handover/{pod.leaver['id']}")
    assert work["is_member"] is True
    assert work["resources"] == [
        {
            "resource_type": "datastore_table",
            "count": 1,
            "personal_count": 1,
            "can_hand_over": True,
        }
    ]
    await pod.hand_over(ok=400, include_personal=True)

    await pod.remove_leaver()
    await pod.hand_over()
    left = await pod.call("GET", f"/handover/{pod.leaver['id']}")
    assert left["is_member"] is False
    assert left["resources"][0]["personal_count"] == 1

    await pod.hand_over(include_personal=True)
    gone = await pod.call("GET", f"/handover/{pod.leaver['id']}")
    assert gone["resources"] == []


async def test_only_whoever_manages_members_hands_work_over(pod: _Pod):
    await pod.hand_over(ok=403, by=pod.taker)
    await pod.hand_over(ok=404, to_user_id=str(uuid4()))
