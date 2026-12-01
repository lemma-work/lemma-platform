"""Who opened a Telegram Mini App, from the ``initData`` Telegram handed it.

Telegram signs ``initData`` two ways. The ``hash`` is an HMAC keyed with the
bot's token, and anyone holding that token can forge one: for a pod's own
custom bot that is whoever pasted the token in. Trusting it would let a pod
editor sign in as any member who linked their Telegram account. So only the
``signature`` is checked here -- Ed25519 under Telegram's own key, over the
fields and the bot's id, which no bot owner can produce.

See "Validating data for Third-Party Use" in Telegram's Mini Apps docs.
"""

from __future__ import annotations

import base64
import binascii
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

#: Telegram's production key for third-party validation, as hex.
TELEGRAM_INIT_DATA_PUBLIC_KEY_HEX = (
    "e7bf03a2fa4602af4580703d88dda5bb59f32ed8b02a56c187fe7d34caed242d"
)

#: How old an ``initData`` may be. Telegram signs it when the Mini App opens
#: and sets no limit; the app host's access cookie lasts twelve hours, so a
#: launch older than that is not one the page could still be renewing.
MAX_INIT_DATA_AGE_SECONDS = 12 * 60 * 60

#: A launch signed a little ahead of this server's clock is not forged.
_CLOCK_SKEW_SECONDS = 60

#: Telegram's own ``initData`` is a few hundred bytes.
MAX_INIT_DATA_LENGTH = 4096

_UNSIGNED_FIELDS = frozenset({"hash", "signature"})


@dataclass(frozen=True, slots=True)
class TelegramLaunch:
    """A Mini App launch Telegram vouches for."""

    telegram_user_id: str
    auth_date: int


def _fields(init_data: str) -> dict[str, str] | None:
    """The fields, or ``None`` for anything Telegram would not have sent."""
    if not init_data or len(init_data) > MAX_INIT_DATA_LENGTH:
        return None
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        return None
    fields = dict(pairs)
    # One field twice is not something Telegram sends.
    return fields if len(fields) == len(pairs) else None


def _signed_by_telegram(
    fields: dict[str, str], *, bot_id: str, public_key: bytes
) -> bool:
    value = fields.get("signature", "")
    try:
        signature = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except binascii.Error, ValueError:
        return False
    check = "\n".join(
        f"{name}={fields[name]}"
        for name in sorted(fields)
        if name not in _UNSIGNED_FIELDS
    )
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            signature, f"{bot_id}:WebAppData\n{check}".encode()
        )
    except InvalidSignature, ValueError:
        return False
    return True


def _fresh_auth_date(value: str, *, now: int, max_age_seconds: int) -> int | None:
    try:
        auth_date = int(value)
    except ValueError:
        return None
    if auth_date > now + _CLOCK_SKEW_SECONDS or now - auth_date > max_age_seconds:
        return None
    return auth_date


def _user_id(value: str) -> str | None:
    try:
        user = json.loads(value)
    except ValueError:
        return None
    user_id = user.get("id") if isinstance(user, dict) else None
    # A bool is an int to Python, and is nobody's id.
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        return None
    return str(user_id)


def verify_init_data(
    init_data: str,
    *,
    bot_id: str,
    public_key: bytes,
    now: int | None = None,
    max_age_seconds: int = MAX_INIT_DATA_AGE_SECONDS,
) -> TelegramLaunch | None:
    """The launch ``init_data`` describes, if Telegram signed it for ``bot_id``.

    ``None`` for anything else: malformed, signed for another bot or by anyone
    but Telegram, too old, or with no user (a launch from inline mode or a
    keyboard button carries none).
    """
    fields = _fields(init_data)
    if (
        fields is None
        or not bot_id
        or not _signed_by_telegram(fields, bot_id=bot_id, public_key=public_key)
    ):
        return None
    auth_date = _fresh_auth_date(
        fields.get("auth_date", ""),
        now=int(time.time()) if now is None else now,
        max_age_seconds=max_age_seconds,
    )
    user_id = _user_id(fields.get("user", ""))
    if auth_date is None or user_id is None:
        return None
    return TelegramLaunch(telegram_user_id=user_id, auth_date=auth_date)


def bot_id_of_token(bot_token: str | None) -> str | None:
    """The bot's numeric id, which Telegram puts before the token's ``:``."""
    head, sep, _ = (bot_token or "").partition(":")
    return head if sep and head.isdigit() else None


__all__ = [
    "MAX_INIT_DATA_AGE_SECONDS",
    "MAX_INIT_DATA_LENGTH",
    "TELEGRAM_INIT_DATA_PUBLIC_KEY_HEX",
    "TelegramLaunch",
    "bot_id_of_token",
    "verify_init_data",
]
