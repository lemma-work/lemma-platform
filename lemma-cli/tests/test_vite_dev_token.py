"""The starter app's dev server asks the CLI for a token once, not once per request.

Every request in flight when a token expires is refused at once, and each
refusal asks the dev server for a new token. Each of those ran its own blocking
``lemma auth print-token``, stalling the server once per refusal. The resolver
is now async and shares one call among concurrent requests.

The resolver is cut out of the template and run under Node, so this checks the
code a scaffolded app actually ships.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

import pytest

TEMPLATE = files("lemma_cli.cli_core.assets").joinpath(
    "app_vite_template", "vite.config.ts"
)


def _resolver_source() -> str:
    config = TEMPLATE.read_text(encoding="utf-8")
    start = config.index("const DEV_TOKEN_REUSE_MS")
    end = config.index("// Only this dev server's own page may read the token.")
    return (
        "import { exec } from 'node:child_process'\n"
        + config[start:end]
        + "\nexport { devTokenSource, DEV_TOKEN_REUSE_MS }\n"
    )


def _node_supports_types(node: str) -> bool:
    version = subprocess.run(
        [node, "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    major = int(version.lstrip("v").split(".")[0])
    return major >= 23


@pytest.fixture
def node() -> str:
    found = shutil.which("node")
    if found is None or not _node_supports_types(found):
        pytest.skip("needs Node 23+ to run TypeScript directly")
    return found


def test_concurrent_requests_share_one_cli_call(tmp_path: Path, node: str) -> None:
    calls = tmp_path / "calls"
    # A slow CLI that counts its calls.
    cli = f"{json.dumps(sys.executable)} -c " + json.dumps(
        "import pathlib,time;"
        f"p=pathlib.Path({str(calls)!r});"
        "p.write_text(p.read_text()+'x' if p.exists() else 'x');"
        "time.sleep(0.3);print('tok-1')"
    )
    (tmp_path / "resolver.mts").write_text(_resolver_source(), encoding="utf-8")
    (tmp_path / "check.mjs").write_text(
        f"""
import {{ devTokenSource }} from './resolver.mts'
const resolve = devTokenSource({json.dumps(cli)})
const tokens = await Promise.all([1, 2, 3, 4, 5].map(() => resolve()))
// Straight after, the answer is reused rather than asked for again.
const again = await resolve()
console.log(JSON.stringify({{ tokens, again }}))
""",
        encoding="utf-8",
    )

    out = subprocess.run(
        [node, "check.mjs"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["tokens"] == ["tok-1"] * 5
    assert result["again"] == "tok-1"
    assert calls.read_text() == "x"


def test_a_failing_cli_gives_no_token_and_is_asked_again(
    tmp_path: Path, node: str
) -> None:
    (tmp_path / "resolver.mts").write_text(_resolver_source(), encoding="utf-8")
    (tmp_path / "check.mjs").write_text(
        """
import { devTokenSource } from './resolver.mts'
let calls = 0
const resolve = devTokenSource('cli', async () => {
  calls += 1
  if (calls === 1) throw new Error('not logged in')
  return 'tok-2\\n'
})
const first = await resolve()
const second = await resolve()
console.log(JSON.stringify({ first, second, calls }))
""",
        encoding="utf-8",
    )

    out = subprocess.run(
        [node, "check.mjs"], cwd=tmp_path, capture_output=True, text=True, timeout=30
    )

    assert out.returncode == 0, out.stderr
    # No token is not cached: the next request asks again.
    assert json.loads(out.stdout.strip().splitlines()[-1]) == {
        "first": "",
        "second": "tok-2",
        "calls": 2,
    }
