from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from email_validator import (
    EmailNotValidError,
    EmailSyntaxError,
    EmailUndeliverableError,
    validate_email,
)
from sqlalchemy import func, select

from app.core.config import settings
from app.core.infrastructure.db.session import async_session_maker
from app.modules.identity.domain.email import normalize_identity_email
from app.modules.identity.infrastructure.models.user_models import User
from app.core.concurrency.offload import run_blocking
from app.modules.identity.config import identity_settings


_DATA = Path(__file__).resolve().parents[1] / "data"
_DISPOSABLE_FILES = (
    _DATA / "disposable_email_domains.txt",
    _DATA / "disposable_email_domains_extra.txt",
)


@dataclass(frozen=True)
class EmailPolicyRejection:
    reason: str
    evidence_source: str
    permanent: bool = True


class EmailPolicyError(ValueError):
    def __init__(self, rejection: EmailPolicyRejection):
        super().__init__(rejection.reason)
        self.rejection = rejection


@lru_cache(maxsize=1)
def _disposable_domains() -> frozenset[str]:
    domains: set[str] = set()
    for path in _DISPOSABLE_FILES:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            continue
        domains.update(
            line.strip().lower()
            for line in lines
            if line.strip() and not line.startswith("#")
        )
    return frozenset(domains)


def _is_disposable(domain: str, allowlist: set[str]) -> bool:
    """`domain`, or any domain it sits under, is on the list and not allowed.

    A disposable service answers for every subdomain it is given --
    ``x7.example-temp.com`` reaches the same inbox as ``example-temp.com`` -- so an
    exact match alone is stepped around by adding a label. Never the bare
    top-level label, which no list carries.
    """
    labels = domain.split(".")
    listed = _disposable_domains()
    for start in range(len(labels) - 1):
        candidate = ".".join(labels[start:])
        if candidate in allowlist:
            return False
        if candidate in listed:
            return True
    return False


async def _validate_with_dns(email: str):
    # Deliverability does a DNS lookup against an attacker-supplied domain on
    # the unauthenticated sign-up path, so it is network work, not CPU work.
    return await run_blocking(
        lambda: validate_email(email, check_deliverability=True),
        limiter="external_http",
    )


def _dns_rejection(exc: EmailUndeliverableError) -> EmailPolicyRejection | None:
    """Classify only deterministic DNS evidence as account-deactivation safe."""
    message = str(exc).lower()
    if "does not exist" in message:
        return EmailPolicyRejection("INVALID_DOMAIN", "dns")
    if "does not accept email" in message and exc.__cause__ is None:
        # email-validator raises this directly only for an explicit RFC 7505
        # null MX. Its no-MX/A/AAAA path chains the underlying DNS exception.
        return EmailPolicyRejection("NULL_MX", "dns")
    if "error while checking" in message:
        # Resolver and library failures are unknown deliverability, not evidence
        # that the mailbox is permanently invalid.
        return None
    return EmailPolicyRejection(
        "UNDELIVERABLE_DOMAIN",
        "dns",
        permanent=False,
    )


async def validate_auth_email(email: str) -> str:
    """Normalize and validate an auth email without probing its SMTP recipient."""
    try:
        syntax_result = validate_email(str(email).strip(), check_deliverability=False)
    except EmailSyntaxError as exc:
        raise EmailPolicyError(
            EmailPolicyRejection("INVALID_SYNTAX", "email-validator")
        ) from exc
    except EmailNotValidError as exc:
        raise EmailPolicyError(
            EmailPolicyRejection("INVALID_EMAIL", "email-validator")
        ) from exc

    normalized = normalize_identity_email(syntax_result.normalized)
    domain = normalized.rsplit("@", 1)[1]
    allowlist = {
        item.strip().lower()
        for item in identity_settings.auth_disposable_email_allowlist
    }
    if settings.auth_disposable_email_domains_enabled and _is_disposable(
        domain, allowlist
    ):
        raise EmailPolicyError(
            EmailPolicyRejection("DISPOSABLE_DOMAIN", "oss-domain-list")
        )

    if settings.auth_email_deliverability_checks_enabled:
        try:
            deliverable = await _validate_with_dns(normalized)
            normalized = normalize_identity_email(deliverable.normalized)
            if deliverable.mx_fallback_type is not None:
                # RFC 5321 still permits falling back to an A/AAAA record when a
                # domain has no MX record. In practice this is a common source of
                # avoidable verification-email bounces. Lemma requires an explicit
                # MX record for new outbound auth mail, but treats this as a policy
                # rejection rather than deterministic evidence for deactivation.
                raise EmailPolicyError(
                    EmailPolicyRejection("MISSING_MX", "dns", permanent=False)
                )
        except EmailUndeliverableError as exc:
            rejection = _dns_rejection(exc)
            if rejection is not None:
                raise EmailPolicyError(rejection) from exc
        except EmailSyntaxError as exc:
            raise EmailPolicyError(
                EmailPolicyRejection("INVALID_SYNTAX", "email-validator")
            ) from exc
        except EmailPolicyError:
            raise
        except EmailNotValidError, TimeoutError, OSError:
            # The library treats resolver timeouts and temporary DNS failures as
            # unknown deliverability. Operational lookup failures are likewise
            # allowed here instead of deactivating a real account.
            pass

    return normalized


async def validate_outbound_email(email: str) -> str:
    """Validate an address and refuse mail to a deactivated local account."""
    normalized = await validate_auth_email(email)
    async with async_session_maker() as session:
        user = await session.scalar(
            select(User).where(func.lower(User.email) == normalized)
        )
    if user is not None and (not user.is_active or user.is_deleted):
        raise EmailPolicyError(
            EmailPolicyRejection("ACCOUNT_INACTIVE", "local-user-state")
        )
    return normalized
