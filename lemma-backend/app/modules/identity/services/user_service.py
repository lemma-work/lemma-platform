from __future__ import annotations

from typing import Optional
from uuid import UUID

from app.core.infrastructure.db.session_uow import active_uow
from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.helpers.identifiers import normalize_mobile_digits
from app.modules.identity.domain.email import normalize_identity_email
from app.modules.identity.domain.errors import UserConflictError, UserNotFoundError
from app.modules.identity.domain.ports import (
    OrganizationRepositoryPort,
    UserCachePort,
    UserRepositoryPort,
)
from app.modules.identity.domain.user_entities import UserEntity
from app.modules.identity.domain.user_preferences import WorkAnswer


class UserService:
    def __init__(
        self,
        user_repository: UserRepositoryPort,
        organization_repository: OrganizationRepositoryPort,
        user_cache: UserCachePort | None = None,
    ):
        self.user_repository = user_repository
        self.organization_repository = organization_repository
        self.user_cache = user_cache

    async def create_user(
        self,
        entity: UserEntity,
        *,
        send_welcome: bool = True,
        signup_method: str | None = None,
    ) -> UserEntity:
        entity.email = normalize_identity_email(entity.email)
        existing = await self.user_repository.get_by_email(entity.email)
        if existing:
            raise UserConflictError("User with this email already exists")

        if send_welcome:
            entity.mark_signed_up(method=signup_method)
        user = await self.user_repository.create(entity)
        await self._cache_after_commit(user)
        return user

    async def mark_email_verified(self, user_id: UUID) -> UserEntity:
        """Persist the first verified transition and its one-time welcome event."""
        user = await self.user_repository.get(user_id)
        if not user:
            raise UserNotFoundError()
        user.mark_email_verified()
        updated = await self.user_repository.update(user)
        await self._cache_after_commit(updated)
        return updated

    async def _cache_after_commit(self, user: UserEntity) -> None:
        """Populate the user cache once the write has actually committed.

        Deliberately not `connection_released`, which is what the read path
        above uses: these callers have just written, so `safe_to_release`
        correctly refuses and the release would be a silent no-op -- the "false
        clean" its own docstring warns about, where the report disappears and
        the hold does not.

        Deferring is also the right order on its own terms. Writing the cache
        before the commit means a rollback leaves an entry for a user that never
        existed, and the next reader believes it.

        Falls back to caching immediately when there is no unit of work to defer
        to, which is also when there is no pooled connection to keep.
        """
        if self.user_cache is None:
            return
        uow = active_uow(self.user_repository)

        async def _run() -> None:
            await self.user_cache.set(user)

        if uow is None:
            await _run()
            return
        uow.after_commit(_run)

    async def get_user(self, user_id: UUID) -> UserEntity:
        """Read a user, cache-first, without holding a connection over Redis.

        This runs on `/users/me` and on token verification, so it is one of the
        most-called reads in the system -- and the request-scoped unit of work
        means the caller's pooled connection is checked out for the whole
        request. Both cache round trips are wrapped so the connection is back in
        the pool while Redis is being asked; only the repository read between
        them needs it.
        """
        session = getattr(self.user_repository, "session", None)
        if self.user_cache is not None:
            async with connection_released(session):
                cached = await self.user_cache.get(user_id)
            if cached is not None:
                return cached
        user = await self.user_repository.get(user_id)
        if not user:
            raise UserNotFoundError()
        if self.user_cache is not None:
            async with connection_released(session):
                await self.user_cache.set(user)
        return user

    async def get_user_by_email(self, email: str) -> Optional[UserEntity]:
        return await self.user_repository.get_by_email(normalize_identity_email(email))

    async def _ensure_identifiers_unique(self, entity: UserEntity) -> None:
        """Reject a mobile number already held by another user.

        It powers identity resolution, so a duplicate must be blocked with a
        clean 409 before the database unique index raises an IntegrityError.
        """
        digits = normalize_mobile_digits(entity.mobile_number)
        if digits:
            owner_id = await self.user_repository.get_id_by_mobile_digits(digits)
            if owner_id is not None and owner_id != entity.id:
                raise UserConflictError("This mobile number is already in use")

    async def set_work(self, user_id: UUID, answer: WorkAnswer) -> UserEntity:
        """Keep what the person said they do; reads see it once it commits."""
        updated = await self.user_repository.set_work(user_id, answer)
        await self._cache_after_commit(updated)
        return updated

    async def set_memory_in_shared_chats(
        self, user_id: UUID, allowed: bool
    ) -> UserEntity:
        """Whether agents use what they keep about this person in shared chats."""
        updated = await self.user_repository.set_memory_in_shared_chats(
            user_id, allowed
        )
        await self._cache_after_commit(updated)
        return updated

    async def update_user(self, entity: UserEntity) -> UserEntity:
        await self._ensure_identifiers_unique(entity)
        updated = await self.user_repository.update(entity)
        await self._cache_after_commit(updated)
        return updated
