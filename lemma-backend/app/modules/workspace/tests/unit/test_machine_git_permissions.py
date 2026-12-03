"""Further App token permissions on a process's `git_credentials`.

Checked when asked (the request's 422), kept with a service so its restart
asks again, and filtered on the way back so nothing kept widens a token.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.workspace.api.controllers.machine_process_git import (
    GitCredentialsRequest,
)
from app.modules.workspace.services.machine_git_credentials import (
    GitCredentialsSpec,
    resolve_git_credential,
)

pytestmark = pytest.mark.unit


def test_the_request_takes_allowlisted_permissions():
    asked = GitCredentialsRequest(
        connector="github",
        access="write",
        repositories=["acme/site"],
        permissions={"issues": "write", "checks": "read"},
    )

    assert asked.permissions == {"issues": "write", "checks": "read"}


@pytest.mark.parametrize(
    ("access", "permissions", "says"),
    [
        ("write", {"workflows": "write"}, "is not a permission"),
        ("write", {"secrets": "read"}, "is not a permission"),
        ("read", {"issues": "write"}, "needs a token that writes"),
        ("write", {"issues": "admin"}, "read"),
    ],
)
def test_the_request_refuses_what_may_not_be_asked(access, permissions, says):
    with pytest.raises(ValidationError) as refused:
        GitCredentialsRequest(
            connector="github", access=access, permissions=permissions
        )

    assert says in str(refused.value)


def test_the_spec_keeps_permissions_for_a_restart():
    spec = GitCredentialsSpec(
        connector="github",
        access="write",
        pod_id=uuid4(),
        repositories=("acme/site",),
        permissions={"issues": "write"},
    )

    again = GitCredentialsSpec.from_json(spec.to_json())

    assert again == spec


def test_what_is_read_back_cannot_widen_the_token():
    stored = GitCredentialsSpec(
        connector="github", access="read", pod_id=uuid4()
    ).to_json()
    stored["permissions"] = {"workflows": "write", "issues": "write", "checks": "read"}

    again = GitCredentialsSpec.from_json(stored)

    assert again is not None
    assert dict(again.permissions) == {"checks": "read"}


def test_a_spec_stored_before_permissions_existed_reads_as_none():
    stored = GitCredentialsSpec(
        connector="github", access="write", pod_id=uuid4()
    ).to_json()
    del stored["permissions"]

    again = GitCredentialsSpec.from_json(stored)

    assert again is not None
    assert dict(again.permissions) == {}


async def test_the_permissions_reach_the_source():
    from contextlib import asynccontextmanager

    from app.modules.connectors.contracts.git_credentials import (
        GitCredentialRefusal,
    )
    from app.modules.workspace.domain.machine_errors import (
        MachineGitCredentialsRefused,
    )

    asked: dict[str, object] = {}

    @asynccontextmanager
    async def uow_factory():
        yield object()

    async def context_for(_uow):
        return object()

    async def source(_uow, _ctx, **kwargs):
        asked.update(kwargs)
        return GitCredentialRefusal(code="X", message="no")

    with pytest.raises(MachineGitCredentialsRefused):
        await resolve_git_credential(
            uow_factory,  # type: ignore[arg-type]
            GitCredentialsSpec(
                connector="github",
                access="write",
                pod_id=uuid4(),
                permissions={"actions": "write"},
            ),
            context_for=context_for,  # type: ignore[arg-type]
            machine_id=uuid4(),
            source=source,
        )

    assert asked["permissions"] == {"actions": "write"}
