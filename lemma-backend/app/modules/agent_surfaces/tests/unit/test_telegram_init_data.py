"""Telegram Mini App ``initData``: only Telegram's own signature makes a launch."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from urllib.parse import urlencode

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.modules.agent_surfaces.domain.telegram_init_data import (
    MAX_INIT_DATA_AGE_SECONDS,
    bot_id_of_token,
    verify_init_data,
)

BOT_ID = "7000111222"
NOW = 1_800_000_000
TELEGRAM = Ed25519PrivateKey.generate()
TELEGRAM_PUBLIC = TELEGRAM.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def signed_init_data(
    *,
    signer: Ed25519PrivateKey = TELEGRAM,
    bot_id: str = BOT_ID,
    auth_date: int = NOW - 30,
    user: object = None,
    extra: dict[str, str] | None = None,
) -> str:
    """``initData`` as Telegram builds it: the fields, a ``hash`` and a
    ``signature`` over the sorted fields and the bot's id."""
    fields = {
        "auth_date": str(auth_date),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps(
            {"id": 424242, "first_name": "Ada"} if user is None else user,
            separators=(",", ":"),
        ),
        **(extra or {}),
    }
    check = "\n".join(f"{name}={fields[name]}" for name in sorted(fields))
    signature = signer.sign(f"{bot_id}:WebAppData\n{check}".encode())
    fields["signature"] = base64.urlsafe_b64encode(signature).decode().rstrip("=")
    fields["hash"] = hmac.new(b"anything", check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def verify(init_data: str, **kwargs):
    return verify_init_data(
        init_data,
        bot_id=kwargs.pop("bot_id", BOT_ID),
        now=NOW,
        public_key=kwargs.pop("public_key", TELEGRAM_PUBLIC),
        **kwargs,
    )


def test_a_launch_telegram_signed_for_this_bot_names_who_opened_it():
    launch = verify(signed_init_data())

    assert launch is not None
    assert launch.telegram_user_id == "424242"
    assert launch.auth_date == NOW - 30


def test_a_launch_signed_for_another_bot_is_refused():
    assert verify(signed_init_data(bot_id="9999")) is None


def test_a_launch_signed_by_anybody_but_telegram_is_refused():
    # Whoever holds the bot's token can mint a valid ``hash``; only Telegram can
    # mint the signature, so a forged one is the case that matters.
    assert verify(signed_init_data(signer=Ed25519PrivateKey.generate())) is None


def test_any_field_changed_after_signing_is_refused():
    tampered = signed_init_data().replace("424242", "424243")

    assert verify(tampered) is None


@pytest.mark.parametrize(
    "auth_date",
    [NOW - MAX_INIT_DATA_AGE_SECONDS - 1, NOW + 3600],
    ids=["too-old", "from-the-future"],
)
def test_a_launch_outside_its_window_is_refused(auth_date):
    assert verify(signed_init_data(auth_date=auth_date)) is None


@pytest.mark.parametrize(
    "user",
    [{"first_name": "No id"}, {"id": True}, {"id": "424242"}, {"id": 0}, ["id"]],
    ids=["missing", "bool", "string", "zero", "not-an-object"],
)
def test_a_launch_without_a_usable_user_is_refused(user):
    assert verify(signed_init_data(user=user)) is None


@pytest.mark.parametrize(
    "init_data",
    ["", "not a query", "auth_date=1&auth_date=2&signature=AA", "x" * 5000],
    ids=["empty", "unparseable", "repeated-field", "too-long"],
)
def test_malformed_init_data_is_refused(init_data):
    assert verify(init_data) is None


def test_init_data_without_a_signature_is_refused():
    unsigned = "&".join(
        part
        for part in signed_init_data().split("&")
        if not part.startswith("signature=")
    )

    assert verify(unsigned) is None


def test_extra_fields_are_part_of_what_was_signed():
    launch = verify(
        signed_init_data(extra={"chat_instance": "-123", "start_param": "x"})
    )

    assert launch is not None


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("7000111222:AAE-secret", "7000111222"),
        ("not-a-token", None),
        ("abc:def", None),
        ("", None),
        (None, None),
    ],
)
def test_bot_id_is_the_tokens_numeric_head(token, expected):
    assert bot_id_of_token(token) == expected
