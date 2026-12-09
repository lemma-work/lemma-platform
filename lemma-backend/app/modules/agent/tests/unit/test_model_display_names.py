"""A system model reads as its configured id, the same wherever it is shown.

Title-casing turned ``deepseek-v4.1-flash`` into "Deepseek V4.1 Flash" and
``glm-5.3`` into "Glm 5.3" in the picker, while the "Default (...)" label beside
it showed the id. Correct capitals need each vendor's brand, a registry this
code does not keep, so the id is the name.
"""

from __future__ import annotations

import pytest

from app.modules.agent.services.runtime_system_profiles import system_lemma_profile

pytestmark = pytest.mark.unit


def test_a_system_model_is_displayed_as_its_id(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LEMMA_DEFAULT_MODEL_TYPE", "openai_compat")
    monkeypatch.setenv("LEMMA_OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("LEMMA_OPENAI_MODEL_NAMES", "deepseek-v4.1-flash,glm-5.3")
    monkeypatch.setenv("LEMMA_OPENAI_DEFAULT_MODEL", "deepseek-v4.1-flash")

    profile = system_lemma_profile()

    assert profile is not None
    assert [(m.name, m.display_name) for m in profile.model_catalog] == [
        ("deepseek-v4.1-flash", "deepseek-v4.1-flash"),
        ("glm-5.3", "glm-5.3"),
    ]
