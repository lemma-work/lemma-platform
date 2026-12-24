"""Whose an automation is, end to end: mine, the team's, or each member's own.

* a schedule the pod can see is the team's unless it says otherwise; one only
  its owner sees is theirs, and only they change what it does;
* a per-member schedule runs once per enrolled member at every fire, each run
  as that member, and only a member turns their own enrolment on;
* the kinds refuse what they cannot mean: a per-member table trigger, a team
  schedule nobody else can see.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text, update

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import WorkClass
from app.core.infrastructure.work.testing import dispatcher_for, make_due
from app.modules.schedule.infrastructure.models.run import ScheduleRun
from app.modules.schedule.infrastructure.models.schedule import Schedule
from app.modules.schedule.repositories.enrolment_repository import (
    EnrolmentRepository,
)
from app.modules.schedule.repositories.schedule_repository import ScheduleRepository
from app.modules.schedule.repositories.schedule_run_repository import (
    ScheduleRunRepository,
)
from app.modules.schedule.services.fire_cap import fires_left_today
from app.modules.schedule.services.target_start import (
    ENROLMENT_OFF,
    RUN_PERSON_NOT_A_MEMBER,
    dead_letter_run,
    start_reserved_run,
)
from app.modules.schedule.tests.e2e.trigger_work_support import (
    EVERY_QUARTER_HOUR,
    create_pod,
)
from app.modules.test_support.e2e_authz import (
    add_pod_member,
    auth_headers,
    invite_org_member,
    signup_user,
)

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio, pytest.mark.drives_work]


async def _member(
    admin: AsyncClient,
    client: AsyncClient,
    *,
    org_id: str,
    pod_id: UUID,
    prefix: str,
    role: str = "POD_EDITOR",
) -> dict[str, str]:
    user = await signup_user(client, prefix)
    org_member = await invite_org_member(admin, client, org_id=org_id, user=user)
    await add_pod_member(
        admin,
        pod_id=str(pod_id),
        organization_member_id=org_member["id"],
        role=role,
    )
    return user


async def _time_schedule(
    client: AsyncClient, pod_id: UUID, *, headers=None, status: int = 201, **fields
) -> dict:
    payload: dict[str, object] = {
        "name": f"schedule-{uuid4().hex[:8]}",
        "schedule_type": "TIME",
        "agent_name": "POD_DEFAULT",
        "instruction": "Say hello.",
        "config": {"cron": EVERY_QUARTER_HOUR},
        **fields,
    }
    response = await client.post(
        f"/pods/{pod_id}/schedules", json=payload, headers=headers
    )
    assert response.status_code == status, response.text
    return response.json()


async def _run_people(schedule_id: str) -> list[str]:
    async with async_session_maker() as session:
        rows = await session.execute(
            text(
                "SELECT user_id::text FROM schedule_runs WHERE schedule_id = :id "
                "ORDER BY user_id"
            ),
            {"id": schedule_id},
        )
    return [row[0] for row in rows.all()]


async def _fire_due(pod_id: UUID) -> None:
    """Every armed fire of the pod's TIME schedules, executed once, now."""
    await make_due(async_session_maker, kind="schedule.fire")
    dispatcher = dispatcher_for(async_session_maker, WorkClass.EVENTS, owner="kinds")
    batch = await dispatcher.claim_once()
    await asyncio.gather(
        *(dispatcher.execute(item) for item in batch if item.kind == "schedule.fire")
    )


async def test_a_schedule_the_pod_sees_is_the_teams_and_a_private_one_is_mine(
    authenticated_client: AsyncClient, fixed_test_org
):
    pod_id = await create_pod(authenticated_client, fixed_test_org["id"])

    team = await _time_schedule(authenticated_client, pod_id, visibility="POD")
    mine = await _time_schedule(authenticated_client, pod_id, visibility="PERSONAL")

    assert team["kind"] == "TEAM"
    assert mine["kind"] == "PERSONAL"
    # A team schedule nobody else can see is a contradiction, refused.
    await _time_schedule(
        authenticated_client,
        pod_id,
        visibility="PERSONAL",
        kind="TEAM",
        status=422,
    )


async def test_only_its_owner_changes_what_a_personal_schedule_does(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    editor = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-editor",
    )
    # Visible to the pod, and still the admin's own.
    schedule = await _time_schedule(admin, pod_id, visibility="POD", kind="PERSONAL")

    edited = await async_client.patch(
        f"/pods/{pod_id}/schedules/{schedule['id']}",
        json={"instruction": "Say goodbye."},
        headers=auth_headers(editor),
    )
    assert edited.status_code == 403, edited.text
    assert edited.json()["code"] == "SCHEDULE_PERSONAL_EDIT_REFUSED"

    # Made the team's, the same edit hands it to the editor.
    shared = await admin.patch(
        f"/pods/{pod_id}/schedules/{schedule['id']}", json={"kind": "TEAM"}
    )
    assert shared.status_code == 200, shared.text
    taken = await async_client.patch(
        f"/pods/{pod_id}/schedules/{schedule['id']}",
        json={"instruction": "Say goodbye."},
        headers=auth_headers(editor),
    )
    assert taken.status_code == 200, taken.text
    assert taken.json()["user_id"] == editor["id"]


async def test_a_per_member_schedule_runs_once_for_each_member_who_turned_it_on(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_org,
    fixed_test_user,
):
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    joiner = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-joiner",
        role="POD_USER",
    )
    bystander = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-bystander",
        role="POD_USER",
    )
    schedule = await _time_schedule(admin, pod_id, visibility="POD", kind="PER_MEMBER")
    # Its author has it on; nobody else until they say so.
    assert schedule["kind"] == "PER_MEMBER"
    assert schedule["my_enrolment"]["is_active"] is True
    assert schedule["enrolled_count"] == 1

    joined = await async_client.put(
        f"/pods/{pod_id}/schedules/{schedule['id']}/enrolments/me",
        headers=auth_headers(joiner),
    )
    assert joined.status_code == 200, joined.text
    seen = await async_client.get(
        f"/pods/{pod_id}/schedules/{schedule['id']}",
        headers=auth_headers(bystander),
    )
    assert seen.status_code == 200, seen.text
    assert seen.json()["my_enrolment"] is None
    assert seen.json()["enrolled_count"] == 2
    # A member sees only their own; the author, who may change it, sees all.
    own = await async_client.get(
        f"/pods/{pod_id}/schedules/{schedule['id']}/enrolments",
        headers=auth_headers(joiner),
    )
    assert [item["user_id"] for item in own.json()["items"]] == [joiner["id"]]

    await _fire_due(pod_id)

    assert await _run_people(schedule["id"]) == sorted(
        [fixed_test_user["id"], joiner["id"]]
    )
    # A run is about its member's own work: each sees theirs, the author too.
    runs_path = f"/pods/{pod_id}/schedules/{schedule['id']}/runs"
    authors = await admin.get(runs_path)
    assert [run["user_id"] for run in authors.json()["items"]] == [
        fixed_test_user["id"]
    ]
    theirs = await async_client.get(runs_path, headers=auth_headers(joiner))
    assert [run["user_id"] for run in theirs.json()["items"]] == [joiner["id"]]

    # Off for the joiner: the next fire runs for the author alone.
    left = await async_client.delete(
        f"/pods/{pod_id}/schedules/{schedule['id']}/enrolments/me",
        headers=auth_headers(joiner),
    )
    assert left.status_code == 204, left.text
    after = await admin.get(f"/pods/{pod_id}/schedules/{schedule['id']}")
    assert after.json()["enrolled_count"] == 1


async def test_a_per_member_table_trigger_is_refused(
    authenticated_client: AsyncClient, fixed_test_org
):
    pod_id = await create_pod(authenticated_client, fixed_test_org["id"])
    response = await authenticated_client.post(
        f"/pods/{pod_id}/schedules",
        json={
            "name": f"schedule-{uuid4().hex[:8]}",
            "schedule_type": "DATASTORE",
            "agent_name": "POD_DEFAULT",
            "instruction": "Say hello.",
            "config": {"table_name": "anything", "operations": ["INSERT"]},
            "visibility": "POD",
            "kind": "PER_MEMBER",
        },
    )
    assert response.status_code in {400, 422}, response.text


async def test_a_member_keeps_their_own_schedules_and_not_the_teams(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    """A per-member instruction runs as whoever turned it on, so writing one
    takes more than being able to make your own schedule."""
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    member = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-plain",
        role="POD_USER",
    )
    headers = auth_headers(member)

    for kind in ("TEAM", "PER_MEMBER"):
        await _time_schedule(
            async_client,
            pod_id,
            headers=headers,
            visibility="POD",
            kind=kind,
            status=403,
        )
    own = await _time_schedule(async_client, pod_id, headers=headers, visibility="POD")
    assert own["kind"] == "PERSONAL"

    shared = await async_client.patch(
        f"/pods/{pod_id}/schedules/{own['id']}", json={"kind": "TEAM"}, headers=headers
    )
    assert shared.status_code == 403, shared.text


async def test_only_whom_it_runs_as_changes_whose_a_schedule_is(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    editor = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-taker",
    )
    mine = await _time_schedule(admin, pod_id, visibility="POD", kind="PERSONAL")
    team = await _time_schedule(admin, pod_id, visibility="POD", kind="TEAM")

    for schedule, kind in ((mine, "TEAM"), (team, "PERSONAL")):
        path = f"/pods/{pod_id}/schedules/{schedule['id']}"
        taken = await async_client.patch(
            path, json={"kind": kind}, headers=auth_headers(editor)
        )
        assert taken.status_code == 403, taken.text
        assert taken.json()["code"] == "SCHEDULE_PERSONAL_EDIT_REFUSED"
        given = await admin.patch(path, json={"kind": kind})
        assert given.status_code == 200, given.text
        assert given.json()["kind"] == kind


async def test_a_personal_schedule_of_somebody_gone_is_not_turned_back_on(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    """It would run as nobody, and stop again on its next fire."""
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    leaver = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-leaver",
    )
    theirs = await _time_schedule(
        async_client,
        pod_id,
        headers=auth_headers(leaver),
        visibility="POD",
        kind="PERSONAL",
    )
    async with async_session_maker() as session:
        await session.execute(
            text(
                "UPDATE schedules SET is_active = false, "
                "paused_reason = 'SCHEDULE_OWNER_LEFT_POD' WHERE id = :id"
            ),
            {"id": theirs["id"]},
        )
        await session.commit()

    on = await admin.patch(
        f"/pods/{pod_id}/schedules/{theirs['id']}", json={"is_active": True}
    )
    assert on.status_code == 422, on.text
    assert "has left" in on.text


async def _per_member_on_for_two(
    admin: AsyncClient, client: AsyncClient, org_id: str, prefix: str
) -> tuple[UUID, str, dict[str, str]]:
    """A per-member schedule its author and one more member have on."""
    pod_id = await create_pod(admin, org_id)
    joiner = await _member(
        admin, client, org_id=org_id, pod_id=pod_id, prefix=prefix, role="POD_USER"
    )
    schedule = await _time_schedule(admin, pod_id, visibility="POD", kind="PER_MEMBER")
    joined = await client.put(
        f"/pods/{pod_id}/schedules/{schedule['id']}/enrolments/me",
        headers=auth_headers(joiner),
    )
    assert joined.status_code == 200, joined.text
    return pod_id, schedule["id"], joiner


async def _run_of(schedule_id: str, user_id: str) -> UUID:
    async with async_session_maker() as session:
        return await session.scalar(
            text(
                "SELECT id FROM schedule_runs WHERE schedule_id = :id "
                "AND user_id = :person"
            ),
            {"id": schedule_id, "person": user_id},
        )


async def test_turning_it_off_stops_a_run_already_reserved_for_the_member(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    pod_id, schedule_id, joiner = await _per_member_on_for_two(
        authenticated_client, async_client, fixed_test_org["id"], "kinds-optout"
    )
    await _fire_due(pod_id)
    run_id = await _run_of(schedule_id, joiner["id"])
    left = await async_client.delete(
        f"/pods/{pod_id}/schedules/{schedule_id}/enrolments/me",
        headers=auth_headers(joiner),
    )
    assert left.status_code == 204, left.text

    async with async_session_maker() as session:
        await start_reserved_run(SqlAlchemyUnitOfWork(session), run_id)
        await session.commit()

    async with async_session_maker() as session:
        run = await session.get(ScheduleRun, run_id)
    assert run.status == "FILTERED"
    assert run.fire_metadata["skipped_because"] == ENROLMENT_OFF


async def test_starts_that_fail_for_one_member_pause_only_theirs(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    pod_id, schedule_id, joiner = await _per_member_on_for_two(
        authenticated_client, async_client, fixed_test_org["id"], "kinds-dead"
    )
    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        runs = ScheduleRunRepository(uow)
        for occurrence in range(5):
            run = await runs.claim(
                schedule_id=UUID(schedule_id),
                user_id=UUID(joiner["id"]),
                source_event_id=f"cron:{schedule_id}:{occurrence}:{joiner['id']}",
                target_kind="AGENT",
                payload={},
                metadata=None,
                llm_output=None,
            )
            await dead_letter_run(uow, run.id, error_type="ScheduleTargetMissing")
        await uow.commit()

    schedule = await async_client.get(
        f"/pods/{pod_id}/schedules/{schedule_id}", headers=auth_headers(joiner)
    )
    assert schedule.json()["is_active"] is True
    assert schedule.json()["enrolled_count"] == 1
    assert schedule.json()["my_enrolment"]["paused_reason"] == "consecutive_failures"

    # Turned off by them now, so it no longer says the platform did it.
    path = f"/pods/{pod_id}/schedules/{schedule_id}/enrolments/me"
    off = await async_client.delete(path, headers=auth_headers(joiner))
    assert off.status_code == 204, off.text
    schedule = await async_client.get(
        f"/pods/{pod_id}/schedules/{schedule_id}", headers=auth_headers(joiner)
    )
    assert schedule.json()["my_enrolment"]["paused_reason"] is None

    # Gone and back: a new enrolment owes nothing for the runs before it.
    async with async_session_maker() as session:
        await EnrolmentRepository(SqlAlchemyUnitOfWork(session)).end(
            UUID(schedule_id), UUID(joiner["id"])
        )
        await session.commit()
    back = await async_client.put(path, headers=auth_headers(joiner))
    assert back.status_code == 200, back.text
    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        run = await ScheduleRunRepository(uow).claim(
            schedule_id=UUID(schedule_id),
            user_id=UUID(joiner["id"]),
            source_event_id=f"cron:{schedule_id}:back:{joiner['id']}",
            target_kind="AGENT",
            payload={},
            metadata=None,
            llm_output=None,
        )
        await dead_letter_run(uow, run.id, error_type="ScheduleTargetMissing")
        await uow.commit()
    schedule = await async_client.get(
        f"/pods/{pod_id}/schedules/{schedule_id}", headers=auth_headers(joiner)
    )
    assert schedule.json()["my_enrolment"]["is_active"] is True


async def test_the_daily_ceiling_counts_an_occurrence_once_however_many_have_it_on(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    pod_id, schedule_id, _ = await _per_member_on_for_two(
        authenticated_client, async_client, fixed_test_org["id"], "kinds-ceiling"
    )
    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        schedule = await ScheduleRepository(uow=uow).get(UUID(schedule_id))
        before = await fires_left_today(uow, schedule)
    await _fire_due(pod_id)
    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        after = await fires_left_today(uow, schedule)
    assert len(await _run_people(schedule_id)) == 2
    assert before is not None
    assert after == before - 1

    # Written today for an occurrence of the day before, as a late retry is.
    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        await ScheduleRunRepository(uow).claim(
            schedule_id=UUID(schedule_id),
            user_id=schedule.user_id,
            source_event_id=f"cron:{schedule_id}:day-before",
            target_kind="AGENT",
            payload={},
            metadata={},
            llm_output=None,
            source_occurred_at=datetime.now(timezone.utc) - timedelta(hours=25),
        )
        assert await fires_left_today(uow, schedule) == after


async def test_a_leavers_schedule_they_had_paused_themselves_stays_paused(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    owner = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-paused-leaver",
    )
    theirs = await _time_schedule(
        async_client,
        pod_id,
        headers=auth_headers(owner),
        visibility="POD",
        kind="PERSONAL",
    )
    path = f"/pods/{pod_id}/schedules/{theirs['id']}"
    for active in (False, True, False):
        # While they are here, somebody else may pause it and turn it back on.
        flipped = await admin.patch(path, json={"is_active": active})
        assert flipped.status_code == 200, flipped.text
    found = await admin.get(f"/pods/{pod_id}/members/lookup/by-user-id/{owner['id']}")
    removed = await admin.delete(
        f"/pods/{pod_id}/members/{found.json()['pod_member_id']}"
    )
    assert removed.status_code == 204, removed.text

    on = await admin.patch(path, json={"is_active": True})

    assert on.status_code == 422, on.text
    assert "has left" in on.text


async def test_making_a_team_schedule_private_makes_it_its_owners(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    """What "Make private" sends: a visibility, and no kind."""
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    editor = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-private",
    )
    team = await _time_schedule(admin, pod_id, visibility="POD", kind="TEAM")
    path = f"/pods/{pod_id}/schedules/{team['id']}"

    taken = await async_client.patch(
        path, json={"visibility": "PERSONAL"}, headers=auth_headers(editor)
    )
    assert taken.status_code == 422, taken.text
    private = await admin.patch(path, json={"visibility": "PERSONAL"})
    assert private.status_code == 200, private.text
    assert private.json()["kind"] == "PERSONAL"
    assert private.json()["user_id"] == team["user_id"]


async def test_turning_it_off_stops_the_automatic_retry_of_a_run_by_hand(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    """The retry copies the run's metadata, and is still nobody's request."""
    pod_id, schedule_id, joiner = await _per_member_on_for_two(
        authenticated_client, async_client, fixed_test_org["id"], "kinds-by-hand"
    )
    left = await async_client.delete(
        f"/pods/{pod_id}/schedules/{schedule_id}/enrolments/me",
        headers=auth_headers(joiner),
    )
    assert left.status_code == 204, left.text
    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        runs = ScheduleRunRepository(uow)
        by_hand = await runs.claim(
            schedule_id=UUID(schedule_id),
            user_id=UUID(joiner["id"]),
            source_event_id=f"manual:{schedule_id}",
            target_kind="AGENT",
            payload={},
            metadata={"manual": True},
            llm_output=None,
        )
        await runs.dead_letter(by_hand.id, error_type="NoCapacity")
        retry, created = await runs.create_redrive(
            schedule_id=UUID(schedule_id),
            run_id=by_hand.id,
            redriven_by_user_id=None,
        )
        assert created
        # As when the run it retried has been deleted since.
        await session.execute(
            update(ScheduleRun)
            .where(ScheduleRun.id == retry.id)
            .values(redrive_of_run_id=None)
            .execution_options(synchronize_session="fetch")
        )
        await start_reserved_run(uow, retry.id)
        await uow.commit()

    async with async_session_maker() as session:
        run = await session.get(ScheduleRun, retry.id)
    assert run.status == "FILTERED"
    assert run.fire_metadata["skipped_because"] == ENROLMENT_OFF


async def test_the_run_of_a_deleted_account_ends_and_is_nobody_elses(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    """Deleting an account empties its runs' person. One still waiting ends,
    and one that failed is not retried as the schedule's owner."""
    pod_id, schedule_id, joiner = await _per_member_on_for_two(
        authenticated_client, async_client, fixed_test_org["id"], "kinds-deleted"
    )
    await _fire_due(pod_id)
    waiting = await _run_of(schedule_id, joiner["id"])
    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        runs = ScheduleRunRepository(uow)
        failed = await runs.claim(
            schedule_id=UUID(schedule_id),
            user_id=UUID(joiner["id"]),
            source_event_id=f"cron:{schedule_id}:earlier",
            target_kind="AGENT",
            payload={},
            metadata={},
            llm_output=None,
        )
        await runs.dead_letter(failed.id, error_type="NoCapacity")
        # What the foreign key does when the account is deleted.
        await session.execute(
            update(ScheduleRun)
            .where(ScheduleRun.id.in_([waiting, failed.id]))
            .values(user_id=None)
        )
        await uow.commit()

    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        retry = await ScheduleRunRepository(uow).create_redrive(
            schedule_id=UUID(schedule_id), run_id=failed.id, redriven_by_user_id=None
        )
        await start_reserved_run(uow, waiting)
        await uow.commit()

    assert retry is None
    async with async_session_maker() as session:
        run = await session.get(ScheduleRun, waiting)
        schedule = await session.get(Schedule, UUID(schedule_id))
    assert (run.status, run.attempts) == ("FILTERED", 0)
    assert run.fire_metadata["skipped_because"] == RUN_PERSON_NOT_A_MEMBER
    assert schedule.is_active


async def _run_member_left() -> None:
    dispatcher = dispatcher_for(async_session_maker, WorkClass.EVENTS, owner="kinds")
    batch = await dispatcher.claim_once()
    await asyncio.gather(
        *(
            dispatcher.execute(item)
            for item in batch
            if item.kind == "schedule.member_left"
        )
    )


async def test_somebody_who_leaves_and_comes_back_is_asked_again(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    admin = authenticated_client
    pod_id, schedule_id, joiner = await _per_member_on_for_two(
        admin, async_client, fixed_test_org["id"], "kinds-return"
    )
    found = await admin.get(f"/pods/{pod_id}/members/lookup/by-user-id/{joiner['id']}")
    removed = await admin.delete(
        f"/pods/{pod_id}/members/{found.json()['pod_member_id']}"
    )
    assert removed.status_code == 204, removed.text
    async with async_session_maker() as session:
        left_at = await session.scalar(
            text(
                "SELECT created_at FROM work_items WHERE kind = 'schedule.member_left'"
            )
        )
    assert left_at is not None
    await _run_member_left()

    async with async_session_maker() as session:
        enrolments = EnrolmentRepository(SqlAlchemyUnitOfWork(session))
        assert await enrolments.get(UUID(schedule_id), UUID(joiner["id"])) is None
        assert len(await enrolments.active_members(UUID(schedule_id))) == 1
        # Turned on again since: the removal, handled late, leaves it alone.
        await enrolments.turn_on(
            schedule_id=UUID(schedule_id), user_id=UUID(joiner["id"]), pod_id=pod_id
        )
        await enrolments.end_all_in_pod(
            pod_id, UUID(joiner["id"]), turned_on_before=left_at
        )
        assert await enrolments.get(UUID(schedule_id), UUID(joiner["id"])) is not None


async def test_a_blank_filter_still_runs_as_each_member(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    pod_id, schedule_id, joiner = await _per_member_on_for_two(
        authenticated_client, async_client, fixed_test_org["id"], "kinds-blank"
    )
    async with async_session_maker() as session:
        await session.execute(
            update(Schedule)
            .where(Schedule.id == UUID(schedule_id))
            .values(filter_instruction="  ")
        )
        await session.commit()

    await _fire_due(pod_id)

    people = await _run_people(schedule_id)
    assert len(people) == 2
    assert joiner["id"] in people
