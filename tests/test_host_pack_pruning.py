"""What the host pack leaves out, decided over small trees rather than a build.

Each rule here removes files from a pack that a person then runs; the tests
pin both halves -- what goes, and the look-alike that has to stay.
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.build_local_host_pack import (
    excluded_node_packages,
    installed_distributions,
    named_target,
    node_target,
    prune_foreign_native_binaries,
    prune_test_suites,
    without_shadowed_requirements,
)

ELF = b"\x7fELF" + b"\0" * 60
MACHO = b"\xcf\xfa\xed\xfe" + b"\0" * 60
PE = b"MZ" + b"\0" * 62


def _write(path: Path, content: bytes | str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content)
    return path


# -- test suites -------------------------------------------------------------


def test_test_suites_go_and_importable_test_modules_stay(tmp_path: Path) -> None:
    site = tmp_path / "site-packages"
    suite = _write(site / "numpy/_core/tests/test_multiarray.py", "x = 1\n")
    _write(site / "numpy/_core/tests/data/fixture.csv", "1,2\n")
    top_level = _write(site / "tests/conftest.py", "")
    tornado = _write(site / "tornado/test/httpclient_test.py", "")
    # A `test` module that is a stub for a real package's API, not a suite.
    stub = _write(
        site / "jedi/third_party/django-stubs/django-stubs/test/client.pyi", ""
    )
    stub_init = _write(
        site / "jedi/third_party/django-stubs/django-stubs/test/__init__.pyi", ""
    )
    # Public testing helpers and same-named *files* are never touched.
    helpers = _write(site / "numpy/testing/_private/utils.py", "")
    jinja_tests = _write(site / "jinja2/tests.py", "")
    plain = _write(site / "pkg/tests/__init__.py", "")

    removed = prune_test_suites(site)

    assert removed > 0
    assert not suite.parent.exists()
    assert not top_level.parent.exists()
    assert not tornado.parent.exists()
    assert stub.is_file() and stub_init.is_file()
    assert helpers.is_file()
    assert jinja_tests.is_file()
    # No test files in it: an importable package that happens to be named so.
    assert plain.is_file()


def test_pruning_a_missing_tree_is_a_no_op(tmp_path: Path) -> None:
    assert prune_test_suites(tmp_path / "absent") == 0


# -- foreign native binaries -------------------------------------------------


def test_the_build_target_uses_nodes_own_names() -> None:
    assert node_target("darwin", "arm64") == ("darwin", "arm64")
    assert node_target("win32", "AMD64") == ("win32", "x64")
    assert node_target("linux", "x86_64") == ("linux", "x64")
    assert node_target("linux", "aarch64") == ("linux", "arm64")


def test_platform_names_are_read_from_package_and_file_names() -> None:
    assert named_target("liteparse.linux-x64-gnu.node") == ("linux", "x64")
    assert named_target("reflink-win32-arm64-msvc") == ("win32", "arm64")
    assert named_target("sharp-linuxmusl-x64") == ("linux", "x64")
    assert named_target("sharp-libvips-darwin-arm64") == ("darwin", "arm64")
    assert named_target("cli-darwin-universal") == ("darwin", "universal")
    assert named_target("liteparse") is None
    assert named_target("darwinism-x64tools") is None


def test_only_the_targets_native_code_survives_on_macos(tmp_path: Path) -> None:
    modules = tmp_path / "tools/node/node_modules"
    liteparse = modules / "@llamaindex/liteparse"
    linux_addon = _write(liteparse / "liteparse.linux-x64-gnu.node", ELF)
    linux_pdfium = _write(liteparse / "libpdfium.so", ELF)
    loader = _write(liteparse / "dist/lib.js", "export {}\n")
    own_addon = _write(
        modules / "@llamaindex/liteparse-darwin-arm64/liteparse.darwin-arm64.node",
        MACHO,
    )
    own_pdfium = _write(
        modules / "@llamaindex/liteparse-darwin-arm64/libpdfium.dylib", MACHO
    )
    reflink = modules / "pnpm/dist/node_modules/@reflink"
    for triple in ("darwin-x64", "win32-x64-msvc", "win32-arm64-msvc", "darwin-arm64"):
        _write(reflink / f"reflink-{triple}/reflink.{triple}.node", MACHO)
    prebuilds = _write(modules / "addon/prebuilds/linux-x64/addon.node", ELF)
    own_prebuild = _write(modules / "addon/prebuilds/darwin-arm64/addon.node", MACHO)
    universal = _write(modules / "fsevents/fsevents-darwin-universal.node", MACHO)
    windows_shim = _write(modules / "tool/bin/tool.exe", PE)
    # Not native code, whatever its name says.
    script = _write(modules / "tool/lib/helper.linux-x64.js", "module.exports = 1\n")
    # Outside `node_modules` nothing is touched.
    outside = _write(tmp_path / "tools/node/linux-x64/readme.so", ELF)

    removed = prune_foreign_native_binaries(tmp_path / "tools", ("darwin", "arm64"))

    assert removed > 0
    assert not linux_addon.exists()
    assert not linux_pdfium.exists()
    assert not prebuilds.parent.exists()
    assert not windows_shim.exists()
    assert sorted(path.name for path in reflink.iterdir()) == ["reflink-darwin-arm64"]
    for kept in (
        loader,
        own_addon,
        own_pdfium,
        own_prebuild,
        universal,
        script,
        outside,
    ):
        assert kept.is_file(), kept


def test_a_windows_pack_keeps_its_own_and_drops_the_macs(tmp_path: Path) -> None:
    modules = tmp_path / "frontend/node_modules"
    own = _write(modules / "@img/sharp-win32-x64/lib/sharp-win32-x64.node", PE)
    own_dll = _write(modules / "@img/sharp-win32-x64/lib/libvips-42.dll", PE)
    mac = _write(modules / "@img/sharp-darwin-arm64/lib/sharp-darwin-arm64.node", MACHO)
    mac_lib = _write(modules / "something/lib/libthing.dylib", MACHO)

    prune_foreign_native_binaries(tmp_path / "frontend", ("win32", "x64"))

    assert own.is_file() and own_dll.is_file()
    assert not mac.parent.parent.exists()
    assert not mac_lib.exists()


def test_an_excluded_package_takes_its_platform_binaries_with_it(
    tmp_path: Path,
) -> None:
    modules = tmp_path / "node_modules"
    _write(
        modules / "agent-browser/package.json",
        json.dumps(
            {
                "name": "agent-browser",
                "optionalDependencies": {
                    "@agent-browser/cli-darwin-arm64": "0.44.0",
                    "@agent-browser/cli-linux-x64-gnu": "0.44.0",
                    "shared-helper": "1.0.0",
                },
            }
        ),
    )
    _write(
        modules / "@agent-browser/cli-darwin-arm64/package.json",
        json.dumps({"name": "@agent-browser/cli-darwin-arm64"}),
    )
    _write(
        modules / "kept/package.json",
        json.dumps({"name": "kept", "dependencies": {"shared-helper": "1.0.0"}}),
    )

    names = excluded_node_packages(modules, ("agent-browser",))

    assert names == [
        "agent-browser",
        "@agent-browser/cli-darwin-arm64",
        "@agent-browser/cli-linux-x64-gnu",
    ]


# -- distributions shadowed by a later path entry ---------------------------


def _dist(site: Path, name: str, version: str) -> None:
    _write(
        site / f"{name.replace('-', '_')}-{version}.dist-info/METADATA",
        f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n\nbody\nName: wrong\n",
    )


def test_installed_distributions_are_keyed_by_normalized_name(tmp_path: Path) -> None:
    _dist(tmp_path, "PyYAML", "6.0.3")
    _dist(tmp_path, "typing_extensions", "4.16.0")
    assert installed_distributions(tmp_path) == {
        "pyyaml": "6.0.3",
        "typing-extensions": "4.16.0",
    }
    assert installed_distributions(tmp_path / "absent") == {}


def test_only_same_version_distributions_on_the_later_path_are_skipped(
    tmp_path: Path,
) -> None:
    cli = tmp_path / "cli"
    backend = tmp_path / "site-packages"
    _dist(backend, "pillow", "13.0.0")
    _dist(backend, "numpy", "2.3.0")
    _dist(backend, "pydantic", "2.12.5")
    _dist(backend, "rich", "15.0.0")
    # The CLI's own pydantic is searched first, and it differs: the tools'
    # copy is what keeps the tools on their locked version.
    _dist(cli, "pydantic", "2.11.0")
    requirements = (
        "# This file was autogenerated by uv\n"
        "pillow==13.0.0\n"
        "    # via matplotlib\n"
        "numpy==2.4.1\n"
        "pydantic==2.12.5\n"
        "Rich==15.0.0 ; sys_platform == 'darwin'\n"
        "pandas==3.0.0\n"
    )

    text, skipped = without_shadowed_requirements(requirements, [cli, backend])

    assert skipped == ["pillow==13.0.0", "rich==15.0.0"]
    lines = text.splitlines()
    assert "pillow==13.0.0" not in lines
    assert "numpy==2.4.1" in lines
    assert "pydantic==2.12.5" in lines
    assert "pandas==3.0.0" in lines
    assert "# This file was autogenerated by uv" in lines
