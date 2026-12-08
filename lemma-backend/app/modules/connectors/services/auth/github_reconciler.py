"""Asking GitHub what an account can actually reach, whenever we need to know.

The connect redirect is not a reliable place to learn this, and cannot be made
into one. GitHub sends nothing back when an organization owner approves a
pending request hours later, and nothing at all when somebody edits an
installation's repository list -- the App manifest sets `setup_on_update: false`
and, because `request_oauth_on_install` is on, the Setup URL field is disabled
outright, so there is no URL for an update to fire at even if it were flipped.
There is also no API to change repository access with: the endpoints that add or
remove a repository from an installation take a classic personal access token
and nothing else.

So day-two correctness cannot rest on redirects. It does not need webhooks
either: the account holds a user token with a refresh token good for six months,
and `GET /user/installations` is authoritative whenever we ask it. Webhooks stay
worth having as an accelerant -- they make the common cases instant -- but a
dropped delivery then costs freshness, never correctness.

Asking is not free (it spends the *user's* shared rate limit), so this asks only
when there is something to learn: an account already bound to an installation is
ready, and answers with no call at all.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from typing import Any

from redis.exceptions import RedisError

from app.core.config import settings
from app.core.infrastructure.cache.redis_json_cache import RedisJsonCache
from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.log.log import get_logger
from app.modules.connectors.domain.account import AccountEntity
from app.modules.connectors.domain.github_administration import (
    Administration,
    AdministrationCheck,
)
from app.modules.connectors.services.auth.github_bindings import (
    InstallationBindings,
)
from app.modules.connectors.services.auth.github_installation import (
    InstallationChoice,
    InstallationOutcome,
    InstallState,
    WaitingOn,
    administration,
    resolve_outcome,
)
from app.modules.connectors.services.credential_freshness import fresh_credentials

logger = get_logger(__name__)

GITHUB = "github"

#: Asks GitHub whether a token's user controls an installation. A plain
#: ``bool`` is read as a yes or a no.
Prove = Callable[[str, str], Awaitable[AdministrationCheck | bool]]


def _reason(said: AdministrationCheck | bool | None) -> Administration:
    """What a proof said, as one of GitHub's reasons."""
    if isinstance(said, AdministrationCheck):
        return said.reason
    return Administration.ADMINISTERED if said is True else Administration.NOT_ADMIN


#: Short. This exists to stop a page that renders several unbound accounts, or a
#: person clicking about, from spending one GitHub call each -- not to remember
#: an answer. Anything that actually changed the answer busts the key.
RECONCILE_TTL_SECONDS = 120

_CACHE_PREFIX = "connectors:github:installations"


def _is_github(account: Any) -> bool:
    return (getattr(account, "connector_id", "") or "").strip().lower() == GITHUB


class GithubInstallationReconciler:
    """What an account's installation is, resolved and recorded.

    Holds no state of its own beyond a cache handle: it is built per request
    from whatever `ConnectorService` the caller already has, so it inherits that
    caller's unit of work and authorization context rather than opening its own.
    """

    def __init__(
        self,
        connector_service: Any,
        cache: RedisJsonCache | None = None,
        *,
        bindings: InstallationBindings | None = None,
        prove: Prove = administration,
        budget: float | None = None,
    ):
        self._service = connector_service
        #: Seconds GitHub gets, across every call one `outcome` makes, before
        #: it raises `TimeoutError`. None for no limit: the account page's own
        #: read is the call that may be slow. A page that renders rows it
        #: already has passes one, so a hung GitHub cannot hold it.
        self._budget = budget
        self._deadline: float | None = None
        # Named once so every non-database await below can hand the pooled
        # connection back. Redis is fast, but "fast" is not the rule: a session
        # holds a Postgres connection until it closes, and every await inside
        # one that is not a query shrinks the pool for everybody else.
        self._session = getattr(
            getattr(connector_service, "uow", None), "session", None
        )
        self._cache = cache or RedisJsonCache(
            redis_url=settings.redis_url,
            key_prefix=_CACHE_PREFIX,
            ttl_seconds=RECONCILE_TTL_SECONDS,
        )
        self._bindings = bindings or InstallationBindings(self._session)
        self._prove = prove

    async def outcome(
        self, account: Any, *, force: bool = False, owner: bool = True
    ) -> InstallationOutcome:
        """Where this account stands, asking GitHub only when that can change it.

        A read: it never binds an installation to the organization. Binding is
        an explicit act -- the connect callback, or picking an installation on
        the account (`bind_account_installation`) -- so letting one go is not
        undone by the next page load.

        An account naming an installation its organization holds is ready and
        costs one database read. One naming anything else is worked out again:
        it mints nothing there (`routable_external_ref`). `force` is for the
        two moments where the stored answer is the thing in doubt -- somebody
        pressing Refresh, and a repository lookup that came back empty.

        What GitHub says is then judged for this organization:

        - an installation the organization holds is READY, and recorded as the
          account's routing key -- the one write a read makes, and only while
          the organization still holds it;
        - one it does not hold is offered (CHOOSE_INSTALL) to the account's
          owner when GitHub says they control it and they may install apps
          here: picking it is the claim;
        - anyone else is told whose act it waits on (PENDING_APPROVAL).

        `owner=False` is for somebody other than the account's owner reading
        it -- a shared account on the Connections page. GitHub is not asked
        whether the owner administers anything on their behalf, and nothing
        such a read hears is remembered, so it cannot stand in for the owner's.
        """
        if not _is_github(account):
            return InstallationOutcome(InstallState.READY)
        if (
            account.external_ref
            and not force
            and await self._bindings.holds(
                account.organization_id, str(account.external_ref)
            )
        ):
            return InstallationOutcome(
                InstallState.READY, installation_id=str(account.external_ref)
            )

        key = str(account.id)
        if not force and owner:
            cached = await self._cached(key)
            if cached is not None:
                return cached

        if self._budget is not None:
            self._deadline = asyncio.get_running_loop().time() + self._budget
        # A timeout escapes before anything is remembered or written: a slow
        # GitHub is not an answer.
        answer, token = await self._ask(account)
        outcome = await self._judged(account, answer, token if owner else None)
        if outcome.is_ready and outcome.installation_id:
            if not await self._bindings.record(account, outcome.installation_id):
                # Let go of between the read above and this write: not ready.
                return InstallationOutcome(
                    InstallState.PENDING_APPROVAL,
                    choices=outcome.choices,
                    waiting_on=WaitingOn.GITHUB_ADMIN,
                )
            await self._service.uow.commit()
            account.external_ref = outcome.installation_id
            logger.info(
                "connectors.github_reconciler.installation_recorded.diagnostic",
                account_id=str(account.id),
            )
            # Not remembered: the routing key just written answers the next
            # read, and a READY in the cache would outlive a release.
            return outcome
        if owner:
            await self._remember(key, outcome)
        return outcome

    def _bounded(self) -> contextlib.AbstractAsyncContextManager[object]:
        """The rest of this read's budget, around one GitHub round trip.

        Only ever inside `connection_released`: a timeout cancels the call it
        wraps, and that must never be a query.
        """
        if self._deadline is None:
            return contextlib.nullcontext()
        return asyncio.timeout_at(self._deadline)

    async def invalidate(self, account_id: object) -> None:
        """Forget what we last heard, because something changed it.

        Called by the webhook path: a delivery does not carry the answer in a
        form this trusts, but it does say reliably that the answer moved.
        """
        await self._cache_op(self._cache.delete(str(account_id)))

    async def _ask(self, account: Any) -> tuple[InstallationOutcome, str | None]:
        credentials = await fresh_credentials(
            account, account.user_id, connector_service=self._service
        )
        token = credentials.get("access_token") if credentials else None
        reveal = getattr(token, "get_secret_value", None)
        if callable(reveal):
            token = reveal()
        if not token:
            # Nothing to ask with. Not "no installation": saying so would send
            # somebody to install an App they may already have.
            logger.warning(
                "connectors.github_reconciler.no_token.degraded",
                account_id=str(account.id),
            )
            return InstallationOutcome(InstallState.INSTALL_REQUIRED), None
        # GitHub can take seconds to answer and this runs inside a request that
        # holds a pooled connection. The binding write below needs the session
        # again, so only the round trip is outside it.
        async with connection_released(self._session), self._bounded():
            return await resolve_outcome(str(token)), str(token)

    async def _judged(
        self,
        account: AccountEntity,
        outcome: InstallationOutcome,
        token: str | None,
    ) -> InstallationOutcome:
        """What GitHub said, for this organization.

        GitHub answers which installations this person can *see*; seeing one
        is not holding it here (audit H4). One the organization holds is
        READY. One it does not hold is offered to somebody who could claim it
        -- GitHub says they control it, and Lemma lets them install apps here
        -- and otherwise waits on whoever could. ``token`` is ``None`` for a
        reader who is not the account's owner: their read proves nothing.
        """
        installation_id = outcome.installation_id
        if not outcome.is_ready or not installation_id:
            return outcome
        if await self._bindings.holds(account.organization_id, installation_id):
            return outcome
        said: AdministrationCheck | bool | None = None
        if token:
            async with connection_released(self._session), self._bounded():
                said = await self._prove(token, installation_id)
        reason = _reason(said)
        if reason is not Administration.ADMINISTERED:
            return InstallationOutcome(
                InstallState.PENDING_APPROVAL,
                choices=outcome.choices,
                waiting_on=WaitingOn.GITHUB_PERMISSION
                if reason is Administration.MISSING_MEMBERS_PERMISSION
                else WaitingOn.GITHUB_ADMIN,
            )
        if not await self._bindings.may_claim(account.user_id, account.organization_id):
            return InstallationOutcome(
                InstallState.PENDING_APPROVAL,
                choices=outcome.choices,
                waiting_on=WaitingOn.LEMMA_ADMIN,
            )
        # Theirs to use here: picking it is the claim. Never bound by a read.
        choices = outcome.choices or (
            InstallationChoice(installation_id=installation_id),
        )
        return InstallationOutcome(InstallState.CHOOSE_INSTALL, choices=choices)

    async def _cache_op(self, awaitable: Any) -> Any:
        """Run one cache call, and never let it be the reason something failed.

        One boundary rather than three identical ones. Every caller here is
        best effort in the same way: a read that fails means asking GitHub
        again, a write that fails means asking sooner than we would have, and
        an invalidation that fails costs one short TTL of staleness. Meanwhile
        `bind_account_installation` commits before it invalidates, so an
        escaping Redis error would report failure for work that succeeded.

        The connection goes back for the duration: Redis is fast, but a session
        holds a pooled Postgres connection until it closes.
        """
        try:
            async with connection_released(self._session):
                return await awaitable
        except Exception:
            logger.warning(
                "connectors.github_reconciler.cache_unavailable.degraded", exc_info=True
            )
            return None

    async def _cached(self, key: str) -> InstallationOutcome | None:
        return _from_payload(await self._cache_op(self._cache.get_json(key)))

    async def _remember(self, key: str, outcome: InstallationOutcome) -> None:
        await self._cache_op(self._cache.set_json(key, _to_payload(outcome)))


def _to_payload(outcome: InstallationOutcome) -> dict[str, Any]:
    return {
        "state": outcome.state.value,
        "installation_id": outcome.installation_id,
        "waiting_on": outcome.waiting_on.value if outcome.waiting_on else None,
        "choices": [
            {
                "installation_id": choice.installation_id,
                "account_login": choice.account_login,
                "account_type": choice.account_type,
                "repository_selection": choice.repository_selection,
            }
            for choice in outcome.choices
        ],
    }


def _from_payload(payload: Any) -> InstallationOutcome | None:
    if not isinstance(payload, dict):
        return None
    try:
        state = InstallState(payload["state"])
    except KeyError, ValueError:
        return None
    choices = payload.get("choices")
    try:
        waiting_on = (
            WaitingOn(payload["waiting_on"]) if payload.get("waiting_on") else None
        )
    except ValueError:
        waiting_on = None
    return InstallationOutcome(
        state=state,
        installation_id=payload.get("installation_id"),
        waiting_on=waiting_on,
        choices=tuple(
            InstallationChoice(**choice)
            for choice in (choices if isinstance(choices, list) else [])
            if isinstance(choice, dict)
        ),
    )


async def forget_accounts(account_ids) -> None:
    """Drop what was last heard for these accounts, from a caller with no
    connector service -- a background job that ended their installation."""
    cache = RedisJsonCache(
        redis_url=settings.redis_url,
        key_prefix=_CACHE_PREFIX,
        ttl_seconds=RECONCILE_TTL_SECONDS,
    )
    for account_id in account_ids:
        try:
            await cache.delete(str(account_id))
        except RedisError, OSError:
            # A stale answer lives one short TTL; failing the job over it
            # would retry work already committed.
            logger.warning(
                "connectors.github_reconciler.cache_unavailable.degraded",
                exc_info=True,
            )


__all__ = ["GithubInstallationReconciler", "RECONCILE_TTL_SECONDS", "forget_accounts"]
