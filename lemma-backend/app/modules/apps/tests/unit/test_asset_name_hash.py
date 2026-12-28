"""Which of an app's files a bundler named after their content."""

from __future__ import annotations

import pytest

from app.modules.apps.services.app_storage_phase import name_has_hash


@pytest.mark.parametrize(
    "path",
    [
        "assets/index-CNOd4Umr.js",
        "assets/index-yXh2HVzh.css",
        "assets/index-C_-dFx9a.js",
        "assets/chunk-4KJ7QW2M.js",
        "assets/inter-latin-B1x9Qk2z.woff2",
        "static/js/main.8f3c1b2a.chunk.js",
        "static/js/main.8f3c1b2a9d4e5f60718a.js",
        "assets/index-CNOd4Umr.js.map",
    ],
)
def test_a_bundlers_hash_is_recognised(path):
    assert name_has_hash(path) is True


@pytest.mark.parametrize(
    "path",
    [
        "",
        "index.html",
        "app.js",
        "styles.css",
        "assets/app-settings.js",
        "assets/my-component.js",
        "assets/team-Homepage.png",
        "assets/styles-darkMode.css",
        "assets/logo-LinkedIn.svg",
        "assets/styles-RTLtoLTR.css",
        "assets/hero-iPhone15.png",
        "assets/hero-1024x768.png",
        "assets/icon-HTMLPage.svg",
        "assets/app-version2.js",
        "vendor/jquery-3.7.1.min.js",
        "data/report-20261228.csv",
        "people/anna-CNOd4Umr",
        "assets-CNOd4Umr/app.js",
        # A real hash with no digit: asked for again rather than guessed at.
        "assets/index-CNOdmUmr.js",
    ],
)
def test_a_plain_name_is_not_taken_for_a_hash(path):
    assert name_has_hash(path) is False
