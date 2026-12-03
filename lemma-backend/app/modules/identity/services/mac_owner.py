"""The person whose Mac this is, signed in with no email and no password.

A Lemma Desktop installation is one person's computer, and until now the first
thing it asked them for was an email address and a password -- for an account
that exists only on that computer, behind a server that cannot send mail to
reset the password. Then the way in asked their name again.

The owner is signed in by the app instead. Lemma Desktop's background service
(locald) mints a random owner key once, keeps it in the operating system's
credential vault, and hands it to this backend as `LEMMA_LOCAL_OWNER_KEY`. Only
a caller presenting that key may complete a desktop sign-in request for the
owner, and only locald holds it -- asked by the app's own window over the
shell's IPC, which refuses every page but this installation's own workspace on
its loopback origin. A web page, here or across a shared link, has neither the
key nor the IPC. Without the setting (a hosted deployment, a server install)
there is no owner and the route answers 404.

It reuses the desktop hand-off (`desktop_auth_handoff.py`) unchanged:

1. The window opens a request with a PKCE challenge
   (`POST /auth/desktop/requests`).
2. It asks the shell to vouch for the owner. locald calls
   `POST /auth/desktop/owner` with the key and the request id, which completes
   the request for the owner -- making the owner's account first, if there is
   none.
3. The window redeems the request with its verifier
   (`POST /auth/desktop/session`), as it does after a hosted sign-in.

So a request id alone is still worth nothing: the verifier never left the
window that opened it.

**Who the owner is.** The account on the stand-in address, once there is one:
only this route makes it. Before that, the installation's first account. Desktop
onboarding creates the first account before sharing can be turned on, so that
is whoever installed it -- and an installation set up before this existed keeps
the account its owner made with a password; the app now opens it without one.

The first account, never merely the oldest one still active. Once sharing is
on, the accounts after the first are teammates'. If the first is deactivated
or deleted while theirs are active, "the oldest active account" would be one of
them, and the person at this Mac would be opened into a teammate's account with
no password. So that case is refused, and the person signs in with an email
like anyone else.

A new installation has no account yet, so one is made: an ordinary
email-and-password sign-up, through the same recipe and the same signup gate as
any other, with a stand-in address (`app/core/email/undeliverable.py`) and a
random password that is thrown away. Nobody can sign in with that password, and
no mail is ever sent to that address. The way in asks the owner's name next;
an address, only when something needs one. The same goes for an installation
whose accounts are all gone: there is nobody else to be, so a new owner is made.
"""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from supertokens_python.recipe.emailpassword.asyncio import sign_up
from supertokens_python.recipe.emailpassword.interfaces import SignUpOkResult

from app.core.email.undeliverable import MAC_OWNER_EMAIL_DOMAIN
from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.identity.config import IdentitySettings, identity_settings
from app.modules.identity.domain.errors import UserConflictError
from app.modules.identity.domain.user_entities import UserEntity
from app.modules.identity.infrastructure.identity_lease import identity_lease
from app.modules.identity.infrastructure.models.user_models import User
from app.modules.identity.infrastructure.organization_repositories import (
    OrganizationRepository,
)
from app.modules.identity.infrastructure.supertokens_auth.auth_method_conflicts import (
    list_users_by_email,
)
from app.modules.identity.infrastructure.user_repositories import UserRepository
from app.modules.identity.services.signup_gate import get_signup_gate
from app.modules.identity.services.user_service import UserService

logger = get_logger(__name__)

#: The header locald presents the owner key in. Not a cookie or a query
#: parameter: nothing a browser sends on its own.
OWNER_KEY_HEADER = "X-Lemma-Owner-Key"

#: The owner's address until they give a real one.
MAC_OWNER_EMAIL = f"owner@{MAC_OWNER_EMAIL_DOMAIN}"

#: Shorter than this, a configured key is a mistake rather than a secret.
_MIN_KEY_LENGTH = 32


class MacOwnerUnavailable(Exception):
    """There is no owner to sign in, and none may be made."""


def owner_sign_in_enabled(settings: IdentitySettings = identity_settings) -> bool:
    key = settings.lemma_local_owner_key
    return key is not None and len(key.get_secret_value()) >= _MIN_KEY_LENGTH


def owner_key_matches(
    presented: str | None, settings: IdentitySettings = identity_settings
) -> bool:
    """Whether `presented` is this installation's owner key.

    False whenever the sign-in is off, so a deployment without the setting
    cannot be talked into one by a blank header.
    """
    if not presented or not owner_sign_in_enabled(settings):
        return False
    expected = settings.lemma_local_owner_key.get_secret_value()  # type: ignore[union-attr]
    return hmac.compare_digest(presented.encode(), expected.encode())


_ACTIVE = (User.is_active.is_(True), User.is_deleted.is_(False))


async def owner_in(session: AsyncSession) -> UUID | None:
    """The owner's account, or None when one may be made.

    Raises `MacOwnerUnavailable` when the first account is gone but others are
    active: any of those is somebody else's (the module docstring says why).
    A deleted account keeps its row (`UserEntity.erase`), so "first" still
    means the first ever made.

    Takes its session so a test can run it inside a transaction it rolls back.
    """
    stand_in = await session.scalar(
        select(User.id)
        .where(func.lower(User.email) == MAC_OWNER_EMAIL, *_ACTIVE)
        .limit(1)
    )
    if stand_in is not None:
        return stand_in
    first = (
        await session.execute(
            select(User.id, User.is_active, User.is_deleted)
            .order_by(User.created_at, User.id)
            .limit(1)
        )
    ).first()
    if first is None:
        return None
    if first.is_active and not first.is_deleted:
        return first.id
    if await session.scalar(select(User.id).where(*_ACTIVE).limit(1)) is not None:
        logger.warning("identity.mac_owner.first_account_gone")
        raise MacOwnerUnavailable()
    return None


async def _existing_owner() -> UUID | None:
    async with async_session_maker() as session:
        return await owner_in(session)


_SignUp = Callable[[str, str, str], Awaitable[object]]


async def _sign_up(
    email: str, password: str, *, create: _SignUp = sign_up
) -> UUID | None:
    """An email-and-password account, or None when the address is taken.

    Taken includes losing a race for it: the sign-up override writes the
    account row after making the login, and when an adoption
    (`_adopt_orphaned_login`) wrote that row first, the override's insert is
    refused. That is the address taken, not a failure -- the account it was
    making exists, and the caller finds it.
    """
    try:
        result = await create("public", email, password)
    except (IntegrityError, UserConflictError) as lost:
        logger.info("identity.mac_owner.sign_up_refused", result=type(lost).__name__)
        return None
    if not isinstance(result, SignUpOkResult):
        logger.info("identity.mac_owner.sign_up_refused", result=type(result).__name__)
        return None
    return UUID(result.user.id)


async def _adopt_orphaned_login(email: str) -> UUID | None:
    """The account a login for `email` was made for, when its row never saved.

    A sign-up makes the SuperTokens login first and this installation's account
    row second, and nothing undoes the login when the row fails to save. Anyone
    else could recover by email or use another address; the owner's stand-in
    can do neither, so the owner could never be signed in again.

    The missing row is written now, under the login's own id, rather than the
    login removed. A removal could take the login of a sign-up still committing
    its row and leave an owner nobody can sign in as; two writers of one id
    cannot both commit, so whichever lands, the account and its login agree.
    Only a lone login with no row at all -- by its address or by its id -- is
    adopted: an account that exists but is no longer active is left for the
    person to revive.
    """
    async with async_session_maker() as session:
        if await session.scalar(
            select(User.id).where(func.lower(User.email) == email.lower()).limit(1)
        ):
            return None
    logins = await list_users_by_email(tenant_id="public", email=email, user_context={})
    if len(logins) != 1:
        return None
    login_id = UUID(logins[0].id)
    try:
        async with async_session_maker() as session:
            uow = SqlAlchemyUnitOfWork(session)
            if await session.get(User, login_id) is not None:
                return None
            # As the sign-up override writes it, so nothing downstream can tell
            # an adopted owner from one whose sign-up went through.
            await UserService(
                user_repository=UserRepository(uow),
                organization_repository=OrganizationRepository(uow),
            ).create_user(
                UserEntity(
                    id=login_id,
                    email=email,
                    is_verified=False,
                    is_active=True,
                    is_superuser=False,
                    is_deleted=False,
                ),
                send_welcome=False,
            )
            await uow.commit()
    except IntegrityError, UserConflictError:
        # Its own sign-up committed the row first: that is the account.
        async with async_session_maker() as session:
            row = await session.get(User, login_id)
        if row is None or not row.is_active or row.is_deleted:
            return None
        return login_id
    logger.warning("identity.mac_owner.orphan_login_adopted")
    return login_id


class _Lease(Protocol):
    async def require_ownership(self) -> None: ...


class _Gate(Protocol):
    async def admit(self, email: str) -> object: ...


async def ensure_mac_owner(
    *,
    existing_owner: Callable[[], Awaitable[UUID | None]] = _existing_owner,
    lease: Callable[[str], AbstractAsyncContextManager[_Lease]] = identity_lease,
    signup_gate: Callable[[], _Gate] = get_signup_gate,
    make_account: Callable[[str, str], Awaitable[UUID | None]] = _sign_up,
    adopt_orphaned_login: Callable[
        [str], Awaitable[UUID | None]
    ] = _adopt_orphaned_login,
) -> UUID:
    """The owner's user id, making the owner's account if there is none yet.

    Held under one lease, so two windows opening at once make one account.
    The collaborators are parameters so a test hands in its own rather than
    patching this module's names.
    """
    existing = await existing_owner()
    if existing is not None:
        return existing
    async with lease("mac-owner") as held:
        existing = await existing_owner()
        if existing is not None:
            return existing
        # The same gate every sign-up passes. On an installation with no
        # accounts it always admits; with accounts but none active (all removed)
        # it admits only what the installation's Who can join allows.
        await signup_gate().admit(MAC_OWNER_EMAIL)
        await held.require_ownership()
        made = await make_account(MAC_OWNER_EMAIL, secrets.token_urlsafe(48))
        if made is None:
            # The address is taken. Perhaps by the owner, written a moment ago
            # by an adoption this sign-up lost to; or by a login an earlier
            # attempt left without its account, which is written now.
            made = await existing_owner() or await adopt_orphaned_login(MAC_OWNER_EMAIL)
        if made is None:
            # The stand-in is taken by an account that is no longer active.
            # Reviving it is the person's call, not this route's.
            logger.warning("identity.mac_owner.unavailable")
            raise MacOwnerUnavailable()
        logger.info("identity.mac_owner.created")
        return made


#: How the owner route finds the owner: a FastAPI dependency, so a test hands
#: the route its own lookup instead of patching the controller's import.
MacOwnerLookup = Callable[[], Awaitable[UUID]]


def get_mac_owner_lookup() -> MacOwnerLookup:
    return ensure_mac_owner
