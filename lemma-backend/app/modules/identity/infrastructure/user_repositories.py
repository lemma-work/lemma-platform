from __future__ import annotations

from collections.abc import Collection
from typing import Optional
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.identity.events.identity_work import stage_identity_work
from app.modules.identity.domain.email import normalize_identity_email
from app.modules.identity.domain.errors import UserConflictError, UserNotFoundError
from app.modules.identity.domain.ports import UserRepositoryPort
from app.modules.identity.domain.user_entities import UserEntity
from app.modules.identity.domain.user_preferences import UserPreferences, WorkAnswer
from app.modules.identity.infrastructure.mobile_number_claims import (
    acquire_mobile_number_claim_lock,
    get_other_mobile_number_owner_id,
)
from app.modules.identity.infrastructure.chat_account_policy import chat_account_clause
from app.modules.identity.infrastructure.models import EmailChallenge, User
from app.modules.identity.infrastructure.user_work import (
    record_memory_in_shared_chats,
    record_work,
)
from app.core.helpers.identifiers import normalize_mobile_digits


#: Ids per statement in ``existing_ids``. Well under asyncpg's 32,767
#: bind-parameter ceiling, and large enough that the batches this serves are
#: one statement in practice.
_EXISTENCE_CHUNK = 10_000

#: The columns an erased account rewrites. ``preferences`` is written apart,
#: because the entity holds it typed and the column holds JSON.
_ERASED_FIELDS = (
    "email",
    "first_name",
    "last_name",
    "mobile_number",
    "mobile_verified_at",
    "country",
    "timezone",
    "date_of_birth",
    "is_active",
    "is_deleted",
    "deactivated_at",
    "deactivation_reason",
)


class UserRepository(UserRepositoryPort):
    """User repository implementation local to identity module."""

    def __init__(
        self,
        uow: SqlAlchemyUnitOfWork,
    ):
        self.uow = uow
        self.session = uow.session

    async def _collect_events(self, entity: UserEntity) -> None:
        if hasattr(entity, "collect_events"):
            events = entity.collect_events()
            if events:
                self.uow.collect_events(events)
                await stage_identity_work(self.uow, events)

    async def create(self, entity: UserEntity) -> UserEntity:
        digits = normalize_mobile_digits(entity.mobile_number)
        if digits:
            await acquire_mobile_number_claim_lock(self.session, digits)
            owner_id = await get_other_mobile_number_owner_id(
                self.session, digits=digits, user_id=entity.id
            )
            if owner_id is not None:
                raise UserConflictError("This mobile number is already in use")
        instance = User(**entity.model_dump())
        self.session.add(instance)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            error = str(exc.orig).lower()
            if "uq_users_email_lower" in error or "ix_users_email" in error:
                raise UserConflictError("User with this email already exists") from exc
            if "uq_users_verified_mobile_e164" in error:
                raise UserConflictError("This mobile number is already in use") from exc
            raise
        await self._collect_events(entity)
        return instance.to_entity()

    async def get(self, id: UUID) -> Optional[UserEntity]:
        stmt = select(User).where(User.id == id)
        result = await self.session.execute(stmt)
        instance = result.scalars().first()
        return instance.to_entity() if instance else None

    async def existing_ids(self, user_ids: Collection[UUID]) -> set[UUID]:
        """Which of these ids name a real user.

        The batch spelling of ``get``, and deliberately as permissive: no
        ``is_active`` or ``is_deleted`` filter, because the caller is checking
        that a stored reference points at somebody, not that they can sign in.
        Its two callers validate USER-typed record columns, where someone
        leaving must not make the rows naming them unwritable.

        Projected to ids -- the answer is membership, so hydrating a user row
        per id would be reading a person's whole record to learn they exist.

        Chunked because the id list is the caller's, not this module's. The
        HTTP record endpoints cap their batch, but a pod-bundle import calls
        the same validation through ``seed_table_rows`` with however many rows
        the bundle holds -- and one bind parameter per distinct id runs into
        asyncpg's ceiling of 32,767 long before a large import is unusual. A
        driver-level error on a number nobody chose is the worst way to find
        that out.
        """
        unique_ids = set(user_ids)
        if not unique_ids:
            return set()
        ordered = list(unique_ids)
        found: set[UUID] = set()
        for start in range(0, len(ordered), _EXISTENCE_CHUNK):
            rows = await self.session.execute(
                select(User.id).where(
                    User.id.in_(ordered[start : start + _EXISTENCE_CHUNK])
                )
            )
            found.update(rows.scalars().all())
        return found

    async def get_by_email(self, email: str) -> Optional[UserEntity]:
        normalized = normalize_identity_email(email)
        stmt = select(User).where(func.lower(User.email) == normalized)
        result = await self.session.execute(stmt)
        instance = result.scalars().first()
        return instance.to_entity() if instance else None

    async def get_id_by_email_insensitive(self, email: str) -> Optional[UUID]:
        """The live user with this address, if there is one.

        Deactivated and deleted rows are excluded, as they already are in
        ``get_ids_by_mobile_numbers`` below. Its one caller resolves an inbound
        surface sender into the identity an agent run then executes as, so a
        match here is an authority grant -- and a departed colleague's address
        used to still be one.
        """
        stmt = select(User.id).where(
            func.lower(User.email) == email.lower(),
            User.is_active.is_(True),
            User.is_deleted.is_(False),
        )
        return await self.session.scalar(stmt)

    async def get_ids_by_mobile_numbers(
        self, numbers: list[str], *, verified: bool = True
    ) -> list[UUID]:
        digits = sorted(
            {
                normalized
                for number in numbers
                if (normalized := normalize_mobile_digits(number)) is not None
            }
        )
        if not digits:
            return []
        stmt = select(User.id).where(
            User.mobile_number.isnot(None),
            func.regexp_replace(User.mobile_number, r"\D", "", "g").in_(digits),
            chat_account_clause(),
        )
        stmt = stmt.where(
            User.mobile_verified_at.isnot(None)
            if verified
            else User.mobile_verified_at.is_(None)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_id_by_mobile_digits(self, digits: str) -> Optional[UUID]:
        """Any owner of this phone number, compared on digits only.

        Unfiltered, and deliberately: this answers "is the number taken", for
        the 409 in ``_ensure_identifiers_unique``. The unique index it stands in
        front of counts deactivated and deleted rows too, so a filtered lookup
        here would let a second person claim a departed one's number and then
        fail on the insert with an ``IntegrityError`` instead of a clean
        refusal. Nothing resolves an inbound sender through this -- that path
        uses ``get_ids_by_mobile_numbers``, which filters.
        """
        stmt = select(User.id).where(
            User.mobile_number.isnot(None),
            func.regexp_replace(User.mobile_number, r"\D", "", "g") == digits,
        )
        return await self.session.scalar(stmt)

    async def get_live_id(self, user_id: UUID) -> Optional[UUID]:
        """This id, if it still names somebody who is here.

        The by-id spelling of the sender lookups above, for re-checking an
        answer that was cached rather than derived. The surfaces module keeps an
        external-user row per platform sender holding the Lemma user it resolved
        to, and a cache hit used to be returned without asking identity
        anything -- so every liveness filter here was skipped for exactly the
        people who message most often, and deactivating somebody left their chat
        access running.

        ``is_active`` and ``is_deleted``, and deliberately not ``is_verified``:
        this is the *weakest* of what the fresh lookups require. A cache
        entry must never be refused where a fresh resolution would have
        succeeded, or a sender matched by email -- which does not ask for
        ``is_verified`` -- would work on their first message and be turned away
        on their second.
        """
        stmt = select(User.id).where(
            User.id == user_id,
            User.is_active.is_(True),
            User.is_deleted.is_(False),
        )
        return await self.session.scalar(stmt)

    async def update(self, entity: UserEntity) -> UserEntity:
        digits = normalize_mobile_digits(entity.mobile_number)
        if digits:
            await acquire_mobile_number_claim_lock(self.session, digits)
            owner_id = await get_other_mobile_number_owner_id(
                self.session, digits=digits, user_id=entity.id
            )
            if owner_id is not None:
                raise UserConflictError("This mobile number is already in use")

        stmt = select(User).where(User.id == entity.id)
        result = await self.session.execute(stmt)
        instance = result.scalars().first()

        if not instance:
            raise UserNotFoundError()

        data = entity.model_dump(exclude_unset=True)
        for key, value in data.items():
            # ``preferences`` holds UUIDs that are not JSONB-serializable via the
            # plain model_dump above; it has its own JSON-safe writer below.
            if key in {"id", "created_at", "updated_at", "preferences"}:
                continue
            if hasattr(instance, key):
                setattr(instance, key, value)

        try:
            await self.session.flush()
        except IntegrityError as exc:
            error = str(exc.orig).lower()
            if "uq_users_verified_mobile_e164" in error:
                raise UserConflictError("This mobile number is already in use") from exc
            raise
        await self._collect_events(entity)
        return instance.to_entity()

    async def get_for_update(self, id: UUID) -> Optional[UserEntity]:
        result = await self.session.execute(
            select(User).where(User.id == id).with_for_update()
        )
        instance = result.scalars().first()
        return instance.to_entity() if instance else None

    async def save_erased(
        self, entity: UserEntity, *, previous_email: str
    ) -> UserEntity:
        """Write every column ``UserEntity.erase`` cleared, preferences included.

        Not ``update``: that writes only the fields a caller set, skips
        ``preferences``, and claims the mobile number -- none of which is what
        erasing an account asks for. The email challenges are keyed by address
        rather than by account, and outlive their use, so they are forgotten
        here too.
        """
        instance = await self.session.get(User, entity.id)
        if instance is None:
            raise UserNotFoundError()
        for field in _ERASED_FIELDS:
            setattr(instance, field, getattr(entity, field))
        instance.preferences = None
        await self.session.execute(
            delete(EmailChallenge).where(
                func.lower(EmailChallenge.email)
                == normalize_identity_email(previous_email)
            )
        )
        await self.session.flush()
        await self._collect_events(entity)
        return instance.to_entity()

    async def set_preferences(
        self, user_id: UUID, preferences: UserPreferences
    ) -> UserEntity:
        """Persist a user's typed preferences as JSONB (UUID→str safe)."""
        stmt = select(User).where(User.id == user_id)
        result = await self.session.execute(stmt)
        instance = result.scalars().first()
        if not instance:
            raise UserNotFoundError()
        instance.preferences = preferences.model_dump(mode="json")
        await self.session.flush()
        return instance.to_entity()

    async def set_work(self, user_id: UUID, answer: WorkAnswer) -> UserEntity:
        """Keep the answer, then read the user back as it now stands."""
        if not await record_work(self.session, user_id=user_id, answer=answer):
            raise UserNotFoundError()
        return await self._as_it_now_stands(user_id)

    async def set_memory_in_shared_chats(
        self, user_id: UUID, allowed: bool
    ) -> UserEntity:
        if not await record_memory_in_shared_chats(
            self.session, user_id=user_id, allowed=allowed
        ):
            raise UserNotFoundError()
        return await self._as_it_now_stands(user_id)

    async def _as_it_now_stands(self, user_id: UUID) -> UserEntity:
        # The write went around the ORM, so a row this session already holds
        # would otherwise be handed back as it was before it.
        instance = (
            await self.session.execute(
                select(User)
                .where(User.id == user_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        return instance.to_entity()
