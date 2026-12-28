"""What the session and login recipes require of a SuperTokens core.

Written against the SDK's own functions, not against either core, so the same
file is a check of both: run it as is and it holds SuperTokens Core to these
behaviours; run it with ``LEMMA_E2E_AUTH_CORE=embedded`` and it holds the
embedded core (`identity/infrastructure/authcore/`) to the same ones. A
difference between the two runs is a bug in the embedded core.

The cases are the ones the rest of the suite reaches only incidentally: refresh
rotation and replay, revocation, payload updates, email codes and reset tokens.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from supertokens_python.asyncio import get_user
from supertokens_python.recipe.emailpassword.asyncio import (
    consume_password_reset_token,
    create_reset_password_token,
    sign_up,
)
from supertokens_python.recipe.emailpassword.interfaces import (
    ConsumePasswordResetTokenOkResult,
    PasswordResetTokenInvalidError,
    SignUpOkResult,
)
from supertokens_python.recipe.passwordless.asyncio import consume_code, create_code
from supertokens_python.recipe.passwordless.interfaces import (
    ConsumeCodeIncorrectUserInputCodeError,
    ConsumeCodeOkResult,
)
from supertokens_python.recipe.session.asyncio import (
    create_new_session_without_request_response,
    get_all_session_handles_for_user,
    get_session_information,
    get_session_without_request_response,
    refresh_session_without_request_response,
    revoke_session,
)
from supertokens_python.recipe.session.exceptions import (
    TokenTheftError,
    UnauthorisedError,
)
from supertokens_python.types import RecipeUserId

from app.modules.test_support.e2e_base import verify_emailpassword_for_tests

pytestmark = pytest.mark.e2e


async def _new_session(payload: dict | None = None):
    # A real login, not a made-up id: with email verification on, creating a
    # session fetches the verification claim, which needs the user to exist.
    email = f"session-{uuid4().hex[:8]}@example.com"
    signed_up = await sign_up("public", email, "TestPassword@123")
    assert isinstance(signed_up, SignUpOkResult)
    user_id = signed_up.user.id
    await verify_emailpassword_for_tests(user_id, email)
    session = await create_new_session_without_request_response(
        "public", RecipeUserId(user_id), payload or {"role": "tester"}, {}, True
    )
    return user_id, session


def _refresh_token(session) -> str:
    tokens = session.get_all_session_tokens_dangerously()
    return tokens["refreshToken"]


def _access_token(session) -> str:
    return session.get_all_session_tokens_dangerously()["accessToken"]


@pytest.mark.asyncio
async def test_a_new_session_verifies_and_carries_its_payload(test_app):
    user_id, session = await _new_session({"role": "tester"})

    verified = await get_session_without_request_response(
        _access_token(session), anti_csrf_check=False
    )

    assert verified is not None
    assert verified.get_user_id() == user_id
    assert verified.get_access_token_payload()["role"] == "tester"
    info = await get_session_information(session.get_handle())
    assert info is not None and info.user_id == user_id


@pytest.mark.asyncio
async def test_a_refreshed_session_rotates_and_a_replayed_parent_is_theft(test_app):
    _, session = await _new_session()
    first_refresh = _refresh_token(session)

    child = await refresh_session_without_request_response(
        first_refresh, disable_anti_csrf=True
    )
    # Using the child's access token promotes the child to current.
    assert (
        await get_session_without_request_response(
            _access_token(child), anti_csrf_check=False
        )
        is not None
    )

    with pytest.raises(TokenTheftError):
        await refresh_session_without_request_response(
            first_refresh, disable_anti_csrf=True
        )


@pytest.mark.asyncio
async def test_refreshing_twice_with_an_unused_token_is_not_theft(test_app):
    """A client that lost the first response may ask again with the same token."""
    _, session = await _new_session()
    unused = _refresh_token(session)

    await refresh_session_without_request_response(unused, disable_anti_csrf=True)
    again = await refresh_session_without_request_response(
        unused, disable_anti_csrf=True
    )

    assert again.get_handle() == session.get_handle()


@pytest.mark.asyncio
async def test_a_child_refresh_token_can_refresh_again(test_app):
    _, session = await _new_session()

    child = await refresh_session_without_request_response(
        _refresh_token(session), disable_anti_csrf=True
    )
    grandchild = await refresh_session_without_request_response(
        _refresh_token(child), disable_anti_csrf=True
    )

    assert grandchild.get_handle() == session.get_handle()


@pytest.mark.asyncio
async def test_a_revoked_session_cannot_refresh_or_be_found(test_app):
    user_id, session = await _new_session()

    assert await revoke_session(session.get_handle()) is True

    assert await get_session_information(session.get_handle()) is None
    assert session.get_handle() not in await get_all_session_handles_for_user(user_id)
    with pytest.raises(UnauthorisedError):
        await refresh_session_without_request_response(
            _refresh_token(session), disable_anti_csrf=True
        )


@pytest.mark.asyncio
async def test_merging_into_the_payload_reaches_the_token_and_the_store(test_app):
    _, session = await _new_session({"role": "tester"})

    await session.merge_into_access_token_payload({"plan": "pro"})

    assert session.get_access_token_payload()["plan"] == "pro"
    verified = await get_session_without_request_response(
        _access_token(session), anti_csrf_check=False
    )
    assert verified is not None
    assert verified.get_access_token_payload()["plan"] == "pro"
    info = await get_session_information(session.get_handle())
    assert (
        info is not None and info.custom_claims_in_access_token_payload["plan"] == "pro"
    )


@pytest.mark.asyncio
async def test_an_email_code_makes_one_verified_user_and_finds_it_again(test_app):
    email = f"code-{uuid4().hex[:8]}@example.com"

    first = await create_code("public", email=email)
    wrong = await consume_code(
        "public",
        first.pre_auth_session_id,
        user_input_code="not-the-code",
        device_id=first.device_id,
    )
    assert isinstance(wrong, ConsumeCodeIncorrectUserInputCodeError)
    assert wrong.failed_code_input_attempt_count == 1

    made = await consume_code(
        "public",
        first.pre_auth_session_id,
        user_input_code=first.user_input_code,
        device_id=first.device_id,
    )
    assert isinstance(made, ConsumeCodeOkResult)
    assert made.created_new_recipe_user is True
    assert made.user.login_methods[0].verified is True

    second = await create_code("public", email=email)
    found = await consume_code(
        "public",
        second.pre_auth_session_id,
        user_input_code=second.user_input_code,
        device_id=second.device_id,
    )
    assert isinstance(found, ConsumeCodeOkResult)
    assert found.created_new_recipe_user is False
    assert found.user.id == made.user.id


@pytest.mark.asyncio
async def test_a_password_reset_token_is_spent_once(test_app):
    email = f"reset-{uuid4().hex[:8]}@example.com"
    signed_up = await sign_up("public", email, "TestPassword@123")
    assert isinstance(signed_up, SignUpOkResult)
    user_id = signed_up.user.id

    created = await create_reset_password_token("public", user_id, email)
    spent = await consume_password_reset_token("public", created.token)  # type: ignore[union-attr]
    again = await consume_password_reset_token("public", created.token)  # type: ignore[union-attr]

    assert isinstance(spent, ConsumePasswordResetTokenOkResult)
    assert spent.user_id == user_id
    assert isinstance(again, PasswordResetTokenInvalidError)
    user = await get_user(user_id)
    assert user is not None and user.emails == [email]
