#!/usr/bin/env bash
# Run Playwright's apt step only when the installed Chromium is missing a
# system library, and never let that step fail the job.
#
# Usage: scripts/playwright_deps_if_missing.sh <command that installs deps...>
#   e.g. scripts/playwright_deps_if_missing.sh npx --no-install playwright install-deps chromium
#
# `playwright install-deps` (and `install --with-deps`) is an apt-get update
# plus ~15 MB of fonts and libraries, every run, from the Ubuntu mirror. From
# GitHub's runners that mirror has served at 65 kB/s: four minutes a run for
# packages ubuntu-latest already has -- it ships Chrome and the libraries
# Chromium links. So ask the binaries instead: `ldd` names any shared library
# that will not resolve, and only then is apt worth its cost.
#
# Non-fatal on purpose. A failed apt (a slow mirror, a "Hash Sum mismatch" on
# an index this repository does not control) should not take down a lane whose
# browser may launch fine; if it does not, the test that launches it fails next
# and names the library, which is the better failure.
set -euo pipefail

if [ "$(uname -s)" != "Linux" ]; then
  exit 0
fi

root="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
# Chromium's directories only: Firefox and WebKit, when present, resolve their
# own bundled libraries through wrapper scripts that `ldd` does not see, and
# would read as missing.
shopt -s nullglob
dirs=("$root"/chromium-* "$root"/chromium_headless_shell-*)
if [ "${#dirs[@]}" -eq 0 ]; then
  echo "::warning::no Playwright Chromium under $root; running the deps step anyway"
  missing="(no browser installed)"
else
  missing="$(
    find "${dirs[@]}" -type f \( -name chrome -o -name headless_shell -o -name '*.so' -o -name '*.so.*' \) \
      -exec ldd {} + 2>/dev/null \
      | awk '/=> not found/ { print $1 }' \
      | sort -u || true
  )"
fi

if [ -z "$missing" ]; then
  echo "Chromium resolves every shared library it links; skipping the apt step."
  exit 0
fi

echo "Chromium is missing: $(echo "$missing" | tr '\n' ' ')"
if ! "$@"; then
  echo "::warning::'$*' failed; continuing on the runner image's own libraries"
fi
