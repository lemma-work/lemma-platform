"""Who hears that a schedule was paused: its owner, or once they have left, the
pod's administrators -- never only the one person who can no longer act."""

from __future__ import annotations

from uuid import uuid4

from app.modules.schedule.work.notify import recipients

OWNER = uuid4()
POD = uuid4()
ADMINS = [uuid4(), uuid4()]


def _pod(*members):
    async def is_member(_uow, _pod_id, user_id):
        return user_id in members

    async def administrators(_uow, _pod_id):
        return ADMINS

    return {"is_member": is_member, "administrators": administrators}


async def test_an_owner_still_in_the_pod_hears_it_themselves():
    assert await recipients(None, owner_id=OWNER, pod_id=POD, **_pod(OWNER)) == (
        [OWNER],
        False,
    )


async def test_an_owner_who_left_is_replaced_by_the_administrators():
    assert await recipients(None, owner_id=OWNER, pod_id=POD, **_pod()) == (
        ADMINS,
        True,
    )


async def test_a_schedule_with_no_pod_tells_its_owner():
    assert await recipients(None, owner_id=OWNER, pod_id=None, **_pod()) == (
        [OWNER],
        False,
    )
