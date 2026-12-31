"""Who a schedule runs as once somebody else has changed it.

A schedule runs with its owner's authority: every fire is reserved as
``schedule.user_id``, and the target is started as that person. Whoever may
``schedule.update`` it -- any editor, for a POD schedule -- used to be able to
rewrite what it does while it kept firing as its author. An editor could point
an admin's schedule's instruction at something only the admin may do and have
the admin's authority do it on the next fire.

So the person who last changed *what* a schedule does owns it: the edit moves
``user_id`` to them, and is held to what creating that schedule would have
required of them. Changes that leave the behaviour alone -- a rename, pausing,
resuming -- leave the owner alone too: they decide nothing about what runs.

One resume is different. A team schedule paused because the person it ran as
left, or because it was handed to somebody who has not agreed yet, waits for a
person to say "as me". Whoever resumes it becomes its steward, held to the same
checks as an edit: resuming it for somebody else would run it as a person who
is gone, or who never said yes.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, MutableMapping

from app.core.authorization.context import Context, ResourceRef, ResourceType
from app.core.authorization.delegation import is_pod_default_agent
from app.core.authorization.permissions import Permissions
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.schedule.domain.errors import (
    ScheduleValidationError,
)
from app.modules.schedule.domain.kinds import PauseReason, ScheduleKind
from app.modules.schedule.services.schedule_kinds import (
    moves_authority,
    refuse_personal_edit_by_others,
    require_shared_kind,
)
from app.modules.schedule.domain.schedule import (
    ScheduleCreateEntity,
    ScheduleEntity,
    authored_config,
    runs_as_row_owner,
)

TargetExecuteCheck = Callable[[ScheduleEntity, Context | None], Awaitable[None]]
ConnectorUseCheck = Callable[
    [ScheduleEntity, Context | None], Awaitable[ScheduleEntity]
]

#: The columns that decide what a fire does: what it starts, what it tells the
#: target, which events reach it and who may see it. ``name`` and
#: ``is_active`` are deliberately absent.
BEHAVIOUR_FIELDS: tuple[str, ...] = (
    "agent_id",
    "workflow_id",
    "instruction",
    "filter_instruction",
    "filter_output_schema",
    "include_outside_rows",
    "visibility",
    "config",
)

#: Paused until somebody agrees to it running as them.
_WAITS_FOR_A_STEWARD = frozenset(
    {PauseReason.STEWARD_LEFT.value, PauseReason.NEEDS_YOUR_SETUP.value}
)


def changes_behaviour(
    existing: ScheduleEntity, update_data: Mapping[str, object]
) -> bool:
    """Whether the update writes a behaviour column to a different value.

    Compared rather than merely present: a client that sends the whole form
    back with only the name changed has not changed what the schedule does.
    A config is compared as authored -- the routing keys provisioning wrote
    into the stored one are not something an editor sent or can change.
    """
    return any(
        field in update_data
        and _comparable(field, update_data[field])
        != _comparable(field, getattr(existing, field))
        for field in BEHAVIOUR_FIELDS
    )


def takes_over_on_resume(
    existing: ScheduleEntity, update_data: Mapping[str, object]
) -> bool:
    """Whether turning this schedule on makes whoever does it its steward."""
    return (
        update_data.get("is_active") is True
        and not existing.is_active
        and existing.kind == ScheduleKind.TEAM.value
        and existing.paused_reason in _WAITS_FOR_A_STEWARD
    )


def _comparable(field: str, value: object) -> object:
    if field == "config" and isinstance(value, Mapping):
        return authored_config(value)
    return value


def _refuse_running_as_somebody_gone(
    existing: ScheduleEntity, update_data: Mapping[str, object], ctx: Context | None
) -> None:
    """A personal schedule stopped because its owner left stays stopped.

    It is theirs alone, so nobody can take it over, and turned on by somebody
    else it would only stop again on its next fire.
    """
    if (
        update_data.get("is_active") is True
        and existing.kind == ScheduleKind.PERSONAL.value
        and existing.paused_reason == PauseReason.OWNER_LEFT_POD.value
        and (ctx is None or ctx.user_id != existing.user_id)
    ):
        raise _ran_as_somebody_gone()


def _ran_as_somebody_gone() -> ScheduleValidationError:
    return ScheduleValidationError(
        "This ran as somebody who has left, so it cannot run any more. Make "
        "your own to carry on what it did"
    )


async def refuse_resuming_for_a_leaver(
    existing: ScheduleEntity,
    update_data: Mapping[str, object],
    *,
    ctx: Context | None,
    uow: SqlAlchemyUnitOfWork,
) -> None:
    """The same, for one its owner had paused themselves before leaving.

    Nothing marks such a schedule when they go, so whether they are still in
    the pod is asked when somebody else turns it on.
    """
    if (
        update_data.get("is_active") is not True
        or existing.is_active
        or existing.kind != ScheduleKind.PERSONAL.value
        or existing.pod_id is None
        or (ctx is not None and ctx.user_id == existing.user_id)
    ):
        return
    from app.modules.pod.contracts.members import pod_members_among

    if not await pod_members_among(uow, existing.pod_id, [existing.user_id]):
        raise _ran_as_somebody_gone()


async def take_ownership_if_behaviour_changes(
    existing: ScheduleEntity,
    update_data: MutableMapping[str, object],
    *,
    ctx: Context | None,
    require_target_execute: TargetExecuteCheck,
    require_connector_use: ConnectorUseCheck,
) -> None:
    """Make the editor the owner of a schedule whose behaviour they change.

    Re-checks, as the editor, what creation checks: ``schedule.create`` in the
    pod and ``execute`` on the target the schedule will have -- the target it
    already had counts, since the edit makes it the editor's. A DATASTORE
    schedule's ``datastore.table.update`` is already asked of the editor on
    every update (`validate_schedule_update_policies`), so it is not asked
    twice here.

    A schedule listening through a pod connector is taken over on the
    editor's own use of that connector, asked as creating it would ask: from
    then on it listens as the editor -- a per-member connector means *their*
    account, and `trigger_resubscription` subscribes again as them. It used to
    stay its author's for good, because it named the author's raw account;
    the account is the connector's decision now, and never the author's to
    keep or the editor's to borrow.
    """
    _refuse_running_as_somebody_gone(existing, update_data, ctx)
    if not changes_behaviour(existing, update_data) and not takes_over_on_resume(
        existing, update_data
    ):
        return
    if ctx is None:
        raise RuntimeError("Context is required to change what a schedule does")
    refuse_personal_edit_by_others(existing, ctx)
    if not moves_authority(existing):
        await require_shared_kind(
            ScheduleKind.PER_MEMBER, pod_id=existing.pod_id, ctx=ctx
        )
    if ctx.user_id is None:
        # Nobody to hand the schedule to: a run with no person behind it
        # cannot take on a schedule's authority.
        raise ScheduleValidationError(
            "Only a person, or software acting for one, can change what a schedule does"
        )
    if existing.pod_id is not None:
        await ctx.require(Permissions.SCHEDULE_CREATE, ResourceRef.pod(existing.pod_id))
    candidate = existing.model_copy(
        # Not the author's pinned account: it is theirs, and the schedule is
        # about to listen as the editor, on the editor's own.
        update={**update_data, "user_id": ctx.user_id, "pod_account_id": None}
    )
    await require_target_execute(candidate, ctx)
    update_data["user_id"] = ctx.user_id
    if not moves_authority(existing):
        # A per-member definition runs as each enrolled member: its editor
        # becomes who last changed it, and borrows nobody's authority.
        return
    candidate = await require_connector_use(candidate, ctx)
    if candidate.pod_connector_slug is not None:
        update_data["pod_account_id"] = candidate.pod_account_id


async def require_target_edit_for_row_owner_runs(
    schedule: ScheduleCreateEntity | ScheduleEntity, ctx: Context
) -> None:
    """A schedule that runs as row owners is authored like the target itself.

    Its instruction runs with the access of whoever owns the changed row, so
    writing it is writing instructions for the target that run with other
    people's access -- what editing the agent or workflow already is. A member
    who could only run the target would otherwise plant an instruction that an
    admin's next row write runs with the admin's access (audit H16). The pod's
    own assistant is edited through the pod's settings.
    """
    if schedule.pod_id is None or not runs_as_row_owner(schedule):
        return
    if schedule.workflow_id is not None:
        await ctx.require(
            Permissions.WORKFLOW_UPDATE,
            ResourceRef(
                resource_type=ResourceType.WORKFLOW,
                resource_id=schedule.workflow_id,
                pod_id=schedule.pod_id,
            ),
        )
        return
    if schedule.agent_id is None:
        return
    if is_pod_default_agent(schedule.agent_id, pod_id=schedule.pod_id):
        await ctx.require(Permissions.POD_UPDATE, ResourceRef.pod(schedule.pod_id))
        return
    await ctx.require(
        Permissions.AGENT_UPDATE,
        ResourceRef(
            resource_type=ResourceType.AGENT,
            resource_id=schedule.agent_id,
            pod_id=schedule.pod_id,
        ),
    )


__all__ = [
    "BEHAVIOUR_FIELDS",
    "changes_behaviour",
    "refuse_resuming_for_a_leaver",
    "require_target_edit_for_row_owner_runs",
    "take_ownership_if_behaviour_changes",
    "takes_over_on_resume",
]
