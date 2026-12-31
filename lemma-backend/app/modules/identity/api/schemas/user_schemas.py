from datetime import date, datetime
from uuid import UUID

from pydantic import EmailStr, Field, field_validator

from app.core.api.schemas import BaseSchema
from app.core.helpers.identifiers import normalize_mobile_e164
from app.modules.identity.domain.user_preferences import WORK_OTHER_MAX_CHARS, Job

#: More than there are jobs, so a list repeating some is still taken (and each
#: kept once); a bound so a body cannot be a megabyte of them.
_WORK_JOBS_MAX = 32


class WorkAnswerRequest(BaseSchema):
    """What the person does, in answer to the one time they are asked."""

    jobs: list[Job] = Field(
        max_length=_WORK_JOBS_MAX,
        description=(
            "What they do, any number of them, each kept once in the order "
            "given. Empty with no `other` records that they skipped the "
            "question, which still stops it being asked again."
        ),
    )
    other: str | None = Field(
        default=None,
        max_length=WORK_OTHER_MAX_CHARS,
        description=(
            "Something else, in their words. Trimmed; empty is no answer. "
            f"At most {WORK_OTHER_MAX_CHARS} characters once trimmed."
        ),
    )

    @field_validator("other", mode="before")
    @classmethod
    def _blank_is_nothing(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class SharedChatMemoryRequest(BaseSchema):
    """Whether agents may use what they keep about the person in shared chats."""

    allowed: bool = Field(
        description=(
            "True lets agents answering this person in a group or channel other "
            "people read use what they remember about them. Their own chats "
            "always do, and nothing is ever added to it from a shared chat."
        ),
    )


class WorkAnswerResponse(BaseSchema):
    """What the person said they do, and when."""

    jobs: list[Job]
    other: str | None = None
    answered_at: datetime


class UserProfileRequest(BaseSchema):
    """User profile request schema."""

    first_name: str | None = None
    last_name: str | None = None
    mobile_number: str | None = None
    telegram_username: str | None = Field(
        default=None,
        deprecated=True,
        description=(
            "Deprecated: accepted and ignored, and will be removed. A Telegram "
            "account is linked by sharing a contact with a Lemma bot, never by "
            "a handle typed onto a profile."
        ),
    )
    country: str | None = None
    timezone: str | None = None
    date_of_birth: date | None = None

    @field_validator("mobile_number", mode="before")
    @classmethod
    def normalize_mobile_number(cls, value: object) -> str | None:
        """Require an explicit country code and persist canonical E.164."""
        if value is None or not str(value).strip():
            return None
        return normalize_mobile_e164(str(value))


class UserResponse(BaseSchema):
    """User response schema."""

    id: UUID
    email: EmailStr
    is_verified: bool
    is_active: bool
    is_superuser: bool
    email_verified_at: datetime | None = None
    deactivated_at: datetime | None = None
    deactivation_reason: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    mobile_number: str | None = None
    mobile_verified_at: datetime | None = None
    country: str | None = None
    timezone: str | None = None
    date_of_birth: date | None = None
    created_at: datetime
    updated_at: datetime
    # Filled only where a person reads their own record (`/users/me`), never
    # where this schema describes somebody else -- a member list, a pod's
    # people -- since what someone does is theirs to tell colleagues.
    work: WorkAnswerResponse | None = Field(
        default=None,
        description=(
            "What they said they do, or null until they have been asked. An "
            "answer with no jobs and no `other` means they skipped it. Only "
            "on the current user's own record."
        ),
    )
    memory_in_shared_chats: bool | None = Field(
        default=None,
        description=(
            "Whether agents use what they remember about this person when "
            "answering them in a chat other people read. Only on the current "
            "user's own record."
        ),
    )


class AccountDeletionRequest(BaseSchema):
    """Proof that the person means this account, typed back by them."""

    # Unbounded on purpose: an empty box or an overlong paste is a mismatch
    # like any other typo, answered with the code clients branch on, not 422.
    confirm_email: str = Field(
        description=(
            "The account's own email address, typed by the person. Compared "
            "case-insensitively; anything else is refused with "
            "ACCOUNT_DELETION_CONFIRMATION_MISMATCH."
        ),
    )


class AccountDeletionResponse(BaseSchema):
    """What deleting the account did.

    By the time it is read no token of the person's opens anything; their
    sessions and login are removed by work that commits with the deletion.
    """

    deleted: bool = Field(
        description="Always true: this request deleted the account. A request "
        "for an account that is already deleted never gets here; it is "
        "refused 403 ACCOUNT_INACTIVE."
    )
    organizations_left: int = Field(
        description="Organizations others are still in, which the person left; "
        'their shared work stays there under "Deleted user".'
    )
    organizations_deleted: int = Field(
        description="Organizations the person was the only member of, deleted "
        "with their pods."
    )
    pods_deleted: int
