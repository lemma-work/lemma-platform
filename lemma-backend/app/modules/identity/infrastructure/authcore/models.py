"""Tables of the embedded auth core, in a Postgres schema of its own.

They hold what SuperTokens Core holds in its own database, for the recipes
Lemma uses: logins, sessions, password-reset tokens, email codes and email
verifications. Times are epoch milliseconds, the unit of the core API they
answer, so nothing converts on the way out.

**Owned by the core, not by the application.** The tables live in schema
``auth_core`` on a ``MetaData`` of their own -- not the application's `Base` --
so Alembic, the application's models and the e2e schema template never see
them. `schema.ensure_schema` creates them the first time an embedded core is
used, and changes them later through its own version table. A deployment on
SuperTokens Core (every one but Lemma Desktop) never creates the schema at all,
and dropping it (``DROP SCHEMA auth_core CASCADE``) removes every trace. That is
the same arrangement SuperTokens Core has with its own database.

No table stores a bearer secret. Refresh tokens are kept as ``hash2``
(``sha256(sha256(token))``, the core's own scheme); reset tokens, email codes
and verification tokens as a keyed hash (`CoreKeys.lookup_hash`).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "auth_core"

#: A JSONB column: claims and metadata the SDK writes and reads as it likes.
_Json = dict[str, Any]


class AuthCoreBase(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class AuthCoreSchemaVersion(AuthCoreBase):
    """One row: the version of this schema the database holds (`schema.py`)."""

    __tablename__ = "schema_version"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)


class AuthCoreLogin(AuthCoreBase):
    """One login method: a SuperTokens *recipe user*.

    Account linking is off, so a recipe user is also the user, and its id is
    Lemma's ``User.id``.
    """

    __tablename__ = "logins"
    __table_args__ = (
        Index("uq_logins_recipe_email", "recipe_id", text("lower(email)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    recipe_id: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str | None] = mapped_column(Text)
    time_joined: Mapped[int] = mapped_column(BigInteger)


class AuthCoreSession(AuthCoreBase):
    __tablename__ = "sessions"

    handle: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    tenant_id: Mapped[str] = mapped_column(String(64))
    refresh_hash2: Mapped[str] = mapped_column(String(64))
    user_data_in_jwt: Mapped[_Json] = mapped_column(JSONB)
    user_data_in_database: Mapped[_Json] = mapped_column(JSONB)
    created_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class AuthCorePasswordResetToken(AuthCoreBase):
    __tablename__ = "password_reset_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.logins.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320))
    expires_at: Mapped[int] = mapped_column(BigInteger)


class AuthCorePasswordlessDevice(AuthCoreBase):
    """A pending email-code sign-in; its id is the core's ``preAuthSessionId``."""

    __tablename__ = "passwordless_devices"

    device_id_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)


class AuthCorePasswordlessCode(AuthCoreBase):
    __tablename__ = "passwordless_codes"

    code_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    device_id_hash: Mapped[str] = mapped_column(
        ForeignKey(f"{SCHEMA}.passwordless_devices.device_id_hash", ondelete="CASCADE"),
        index=True,
    )
    link_code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[int] = mapped_column(BigInteger)


class AuthCoreEmailVerification(AuthCoreBase):
    """A (login, address) pair that has been proven."""

    __tablename__ = "email_verifications"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), primary_key=True)


class AuthCoreEmailVerificationToken(AuthCoreBase):
    __tablename__ = "email_verification_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    email: Mapped[str] = mapped_column(String(320))
    expires_at: Mapped[int] = mapped_column(BigInteger)


class AuthCoreUserMetadata(AuthCoreBase):
    """A user's free-form metadata (the user-metadata recipe), e.g. an Apple token."""

    __tablename__ = "user_metadata"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    metadata_json: Mapped[_Json] = mapped_column("metadata", JSONB)
