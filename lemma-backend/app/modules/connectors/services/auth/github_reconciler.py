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

from app.core.config import settings
from app.core.infrastructure.cache.redis_json_cache import RedisJsonCache
from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.log.log import get_logger
from app.modules.connectors.domain.account import AccountEntity
from app.modules.connectors.domain.github_installation_errors import (
    GithubInstallationNotAdministeredError,
    InstallationClaimNotPermittedError,
)
from app.modules.connectors.services.auth.github_bindings import (
    InstallationBindings,
)
from app.modules.connectors.services.auth.github_installation import (
    Administration,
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
Prove = Callable[[str, str], Awaitable[Administration | bool]]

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
        self, account: Any, *, force: bool = False, bind: bool = True
    ) -> InstallationOutcome:
        """Where this account stands, asking GitHub only when that can change it.

        A bound account is ready and costs one read: `external_ref` is the
        installation, its organization holds it, and an installation that has
        gone away announces itself through the `installation` webhook, which
        retires the account. One naming an installation its organization does
        not hold is not ready, whatever it names: it mints nothing there
        (`routable_external_ref`), so it is worked out again like an unbound
        one. `force` is for the two moments where the stored answer is the
        thing in doubt -- somebody pressing Refresh, and a repository lookup
        that came back empty.

        `bind=False` is for somebody other than the account's owner reading
        it -- a shared account on the Connections page. GitHub is asked the
        same, but nothing is claimed on anybody's proof: an installation this
        organization does not hold yet waits on its GitHub admin, the owner,
        whose own read binds it. One the organization already holds, which
        the account's own token reaches, is recorded as the account's routing
        key -- the value the owner's read would write, and what makes the
        account usable. Nothing such a read says is remembered, so it cannot
        stand in for the owner's.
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
        if not force:
            cached = await self._cached(key)
            if cached is not None:
                return cached

        if self._budget is not None:
            self._deadline = asyncio.get_running_loop().time() + self._budget
        # A timeout escapes before anything is remembered or bound: a slow
        # GitHub is not an answer.
        answer, token = await self._ask(account)
        outcome, administered = await self._proven(account, answer, token)
        if administered and not bind:
            return InstallationOutcome(
                InstallState.PENDING_APPROVAL,
                choices=outcome.choices,
                waiting_on=WaitingOn.GITHUB_ADMIN,
            )
        # Bound before it is remembered: READY is what the claim made true,
        # not what GitHub said, and a claim refused here must not leave a
        # cached READY with nothing bound and no token to mint.
        outcome = await self._bind(account, outcome, administered=administered)
        if bind:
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

    async def _proven(
        self,
        account: AccountEntity,
        outcome: InstallationOutcome,
        token: str | None,
    ) -> tuple[InstallationOutcome, bool]:
        """The outcome, unless it names an installation nobody holds yet that
        this person cannot prove they control; and whether GitHub said they
        control it (asked only when it decides something).

        Binding an unbound installation hands this organization the App's
        token on every repository in it (audit H4), so only its owner on
        GitHub's side may: the GitHub user it is installed on, or an admin of
        the GitHub organization. Anyone else is told it waits on them --
        PENDING_APPROVAL, "an owner has to act" -- and nothing is bound. One
        this organization already holds needs no proof; whether another holds
        it changes nothing, since each organization's binding is its own.
        One this organization let go of is offered, not bound: only an
        explicit pick takes it back, and only to somebody whose pick would
        stand -- anyone else is told it waits, as for one never bound.
        """
        installation_id = outcome.installation_id
        if not outcome.is_ready or not installation_id:
            return outcome, False
        if await self._bindings.holds(account.organization_id, installation_id):
            return outcome, False
        said: Administration | bool = Administration.DOES_NOT
        if token:
            async with connection_released(self._session), self._bounded():
                said = await self._prove(token, installation_id)
        if not (said is True or said is Administration.ADMINISTERS):
            return (
                InstallationOutcome(
                    InstallState.PENDING_APPROVAL,
                    choices=outcome.choices,
                    waiting_on=WaitingOn.GITHUB_PERMISSION
                    if said is Administration.CANNOT_TELL
                    else WaitingOn.GITHUB_ADMIN,
                ),
                False,
            )
        if await self._bindings.released(account.organization_id, installation_id):
            # Let go of on purpose. Reading an account is no reason to take it
            # back -- on the proof of the very person who let it go -- so it is
            # offered, and picking it is the explicit claim that does. Offered
            # only where that pick would stand: the claim needs Lemma's
            # permission as well as GitHub's proof.
            if await self._bindings.may_claim(account.user_id, account.organization_id):
                return (
                    InstallationOutcome(
                        InstallState.CHOOSE_INSTALL, choices=outcome.choices
                    ),
                    False,
                )
            return (
                InstallationOutcome(
                    InstallState.PENDING_APPROVAL,
                    choices=outcome.choices,
                    waiting_on=WaitingOn.LEMMA_ADMIN,
                ),
                False,
            )
        return outcome, True

    async def _bind(
        self, account: Any, outcome: InstallationOutcome, *, administered: bool
    ) -> InstallationOutcome:
        """Record a newly resolved installation on the account, and say what
        that made true.

        This is what closes the loop with no redirect and no webhook: somebody
        installs the App, comes back, and the next read of their account binds
        it. `external_ref` is the inbound routing key, so it is only ever
        written from an answer GitHub gave about this account's own token.

        READY only once the claim stands. Refused for want of Lemma's
        permission -- a GitHub admin who may not install apps for the
        organization -- it is PENDING_APPROVAL: somebody who manages the
        organization's installations has to connect it.
        """
        if not outcome.is_ready or not outcome.installation_id:
            return outcome
        if str(account.external_ref or "") == outcome.installation_id and not (
            administered
        ):
            # Held here already (`_proven` passes nothing else unproved), and
            # already the account's: nothing to write.
            return outcome
        try:
            # `_proven` let it through: held by this organization already, or
            # proved to be this person's to bind.
            await self._bindings.claim(
                account, outcome.installation_id, administered=administered
            )
        except InstallationClaimNotPermittedError:
            return InstallationOutcome(
                InstallState.PENDING_APPROVAL,
                choices=outcome.choices,
                waiting_on=WaitingOn.LEMMA_ADMIN,
            )
        except GithubInstallationNotAdministeredError:
            return InstallationOutcome(
                InstallState.PENDING_APPROVAL,
                choices=outcome.choices,
                waiting_on=WaitingOn.GITHUB_ADMIN,
            )
        # The routing key alone. `account` was read before `_ask`, which may
        # have refreshed its token since; writing the whole of it back put the
        # token it had been read with over the new one, and GitHub's refresh
        # tokens are single-use -- the account could never refresh again.
        await self._service.account_repository.set_external_ref(
            account.id, outcome.installation_id
        )
        await self._service.uow.commit()
        account.external_ref = outcome.installation_id
        logger.info(
            "connectors.github_reconciler.installation_bound.diagnostic",
            account_id=str(account.id),
        )
        return outcome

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


__all__ = ["GithubInstallationReconciler", "RECONCILE_TTL_SECONDS"]
