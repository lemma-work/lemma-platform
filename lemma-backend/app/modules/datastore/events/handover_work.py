"""A person's work was handed over: their tables and rows go with it.

Subscribed to the pod's ``MemberWorkHandedOver``. Runs with the access of the
person who asked, read afresh: a role lost since moves nothing. A JOB because
it writes the datastore database, and safe to run again: what moved no longer
names the person before (``services/handover``).
"""

from __future__ import annotations

from sqlalchemy.exc import InterfaceError, OperationalError

from app.core.infrastructure.work import (
    JobContext,
    Unavailable,
    UnavailableEvidence,
    WorkClass,
    WorkMode,
    WorkRegistry,
    facts,
    registry as default_registry,
)
from app.modules.pod.contracts.lifecycle import MemberWorkHandedOver

DATASTORE_WORK_HANDED_OVER = "datastore.work_handed_over"


async def run_work_handed_over(ctx: JobContext, payload: MemberWorkHandedOver) -> None:
    from app.core.authorization.factory import create_authorization_data_service
    from app.modules.datastore.services.handover import Handover, hand_over_tables
    from app.modules.datastore.services.wiring import get_schema_manager
    from app.modules.pod.contracts.members import pod_member_id

    async with ctx.checkpoint() as uow:
        if await pod_member_id(uow, payload.pod_id, payload.to_user_id) is None:
            return
        asker = await create_authorization_data_service(uow).build_user_context(
            user_id=payload.by_user_id, pod_id=payload.pod_id
        )
    if not asker.belongs_to_its_pod():
        return
    try:
        await hand_over_tables(
            ctx.checkpoint,
            get_schema_manager(),
            Handover(
                pod_id=payload.pod_id,
                from_user_id=payload.from_user_id,
                to_user_id=payload.to_user_id,
                include_personal=payload.include_personal,
            ),
            asker,
        )
    except (OSError, OperationalError, InterfaceError) as exc:
        raise Unavailable(
            f"datastore database unreachable: {type(exc).__name__}",
            evidence=UnavailableEvidence.CONNECTION_REFUSED,
        ) from exc


def register_datastore_handover_work(registry: WorkRegistry) -> None:
    registry.handler(
        kind=DATASTORE_WORK_HANDED_OVER,
        cls=WorkClass.EVENTS,
        mode=WorkMode.JOB,
        payload=MemberWorkHandedOver,
    )(run_work_handed_over)


register_datastore_handover_work(default_registry)
facts.subscribe(
    MemberWorkHandedOver,
    kind=DATASTORE_WORK_HANDED_OVER,
    cls=WorkClass.EVENTS,
    dedup=lambda fact: (
        f"datastore-handover:{fact.pod_id}:{fact.from_user_id}:{fact.to_user_id}"
        f":{fact.include_personal}"
    ),
)
