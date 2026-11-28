"""An edit made against a revision that is no longer live is refused."""

import pytest

from app.modules.function.domain.errors import (
    FunctionConflictError,
    refuse_stale_revision,
)

LIVE = "sha256:" + "a" * 64
OLD = "sha256:" + "b" * 64


def test_an_edit_against_the_live_revision_or_none_goes_ahead() -> None:
    refuse_stale_revision("score", LIVE, LIVE)
    refuse_stale_revision("score", LIVE, None)


def test_an_edit_against_an_older_revision_is_a_conflict() -> None:
    with pytest.raises(FunctionConflictError) as refused:
        refuse_stale_revision("score", LIVE, OLD)
    assert refused.value.status_code == 409
    assert OLD in refused.value.message
