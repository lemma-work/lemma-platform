"""Who hears that a schedule was paused: its owner, or once they have left, the
pod's administrators -- never only the one person who can no longer act."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from app.modules.schedule.work.notify import recipients, withheld_from

OWNER = uuid4()
POD = uuid4()
ADMINS = [uuid4(), uuid4()]


def _pod(*members, closed=()):
    async def is_member(_uow, _pod_id, user_id):
        return user_id in members

    async def administrators(_uow, _pod_id):
        return ADMINS

    async def active_accounts(_uow, user_ids):
        return [user_id for user_id in user_ids if user_id not in closed]

    return {
        "is_member": is_member,
        "administrators": administrators,
        "active_accounts": active_accounts,
    }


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


async def test_a_member_whose_account_is_closed_is_replaced_too():
    pod = _pod(OWNER, closed=[OWNER])
    assert await recipients(None, owner_id=OWNER, pod_id=POD, **pod) == (ADMINS, True)


async def test_a_closed_account_with_no_pod_tells_nobody():
    pod = _pod(closed=[OWNER])
    assert await recipients(None, owner_id=OWNER, pod_id=None, **pod) == ([], False)


async def test_a_schedule_with_no_pod_tells_its_owner():
    assert await recipients(None, owner_id=OWNER, pod_id=None, **_pod()) == (
        [OWNER],
        False,
    )


def _schedule(visibility):
    return SimpleNamespace(visibility=visibility)


def test_administrators_never_hear_the_name_of_a_personal_schedule():
    assert withheld_from(_schedule("PERSONAL"), as_administrator=True) is True


def test_administrators_hear_the_name_of_a_schedule_every_member_can_open():
    assert withheld_from(_schedule("POD"), as_administrator=True) is False
    assert withheld_from(_schedule("PUBLIC"), as_administrator=True) is False


def test_administrators_never_hear_the_name_of_a_restricted_schedule():
    """Opening a RESTRICTED schedule takes a grant on it, which administering
    the pod does not imply."""
    assert withheld_from(_schedule("RESTRICTED"), as_administrator=True) is True


def test_an_owner_always_hears_the_name_of_their_own_schedule():
    assert withheld_from(_schedule("PERSONAL"), as_administrator=False) is False
