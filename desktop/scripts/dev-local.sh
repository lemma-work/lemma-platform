#!/usr/bin/env bash
# Run Desktop locally.
#
#   dev-local.sh --source                          run this checkout's code
#   dev-local.sh /absolute/path/to/local-runtime   run a released host pack
#   dev-local.sh --source --control                ...and open Local settings
#   dev-local.sh --source --fresh                  ...from an empty dev root
#   dev-local.sh --source --chooser --fresh        ...a first run, at the chooser
#
# Opens the workspace, like the packaged app does. This script used to force
# Local settings open because iterating on that page was the only thing it was
# for; now that it can run the whole app from source, that was just the wrong
# window. `--control` brings it back for when Local settings *is* the thing
# being worked on.
#
# `--source` is the one to use while developing: locald supervises the backend
# out of lemma-backend/ through `uv run` and lemma-frontend through its own
# `server.mjs --dev` (Next in development mode, voice gateways included), so
# the workspace you get is the code you are editing rather than whatever the
# last release shipped. Everything else -- the managed runtime, ports, health
# checks, restart policy -- is identical to the packaged path, because a dev run
# that exercises a different supervisor proves nothing about the real one.
#
# The packaged app keeps its state in ~/Library/Application Support/Lemma. This
# script points every path at a throwaway root instead, so a dev session never
# adopts - or corrupts - the daemon, runtime, or Agent Host identity a real
# install owns.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
dev_support_root="${LEMMA_DESKTOP_APP_SUPPORT_DIR:-/tmp/lemma-desktop-dev}"
source_mode=0
open_control=0
show_chooser=0
fresh=0
host_pack_root="${LEMMA_DESKTOP_HOST_PACK_ROOT:-}"
for argument in "$@"; do
  case "${argument}" in
    --source) source_mode=1 ;;
    --control) open_control=1 ;;
    --chooser) show_chooser=1 ;;
    --fresh) fresh=1 ;;
    -*) echo "Unknown option: ${argument}" >&2; exit 1 ;;
    *) host_pack_root="${argument}" ;;
  esac
done

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "desktop/scripts/dev-local.sh currently supports macOS hosts only." >&2
  exit 1
fi
if (( ! source_mode )) && [[ -z "${host_pack_root}" || ! -f "${host_pack_root}/release.json" ]]; then
  echo "Usage: desktop/scripts/dev-local.sh --source [--control] [--chooser] [--fresh]" >&2
  echo "   or: desktop/scripts/dev-local.sh /absolute/path/to/local-runtime" >&2
  echo "The host pack must contain release.json." >&2
  exit 1
fi

"${repo_root}/desktop/scripts/build-sidecar.sh"

# The Tauri CLI version lives in one file, read by this script, the Makefile,
# and every workflow. It used to be typed inline in five places, which is four
# chances for the next upgrade to leave one behind.
tauri_cli="@tauri-apps/cli@$(tr -d '[:space:]' < "${repo_root}/desktop/scripts/tauri-cli-version.txt")"

host_triple="$(uname -m)-apple-darwin"
locald_bin="${repo_root}/desktop/binaries/lemma-locald-${host_triple}"
vz_bin="${repo_root}/desktop/binaries/lemma-vz-${host_triple}"
dev_locald_root="${dev_support_root}/locald"

# A desktop daemon is deliberately durable, which in development means a locald
# from an earlier run happily outlives `dev-local.sh` and keeps supervising with
# whatever code it was built from. That is not a theoretical problem: a daemon
# an hour older than the fix under test kept reproducing the bug it fixed, and
# the evidence pointed everywhere except at the stale process.
#
# Ask it to leave, then make sure it did.
if [[ -f "${dev_locald_root}/control.token" ]]; then
  # Ask the daemon who it is before asking it to leave. locald takes its root
  # from the environment, not from argv, so a pattern match on the path finds
  # nothing and would silently spare the very process we need gone -- while
  # `pkill lemma-locald` would take out the real install's daemon too. Its own
  # hello carries the pid, which is exactly the one to insist on.
  # `|| true` is load-bearing under `set -e`: a control token left behind by a
  # daemon that is already gone makes `send` exit non-zero, and a failing
  # command substitution in an assignment takes the whole script with it. That
  # is not a failure — there is simply nothing to retire.
  stale_pid="$(
    env LEMMA_LOCALD_ROOT="${dev_locald_root}" "${locald_bin}" \
      send '{"cmd":"status","id":"dev-identify"}' 2>/dev/null |
      sed -n 's/.*"event":"hello".*"pid":\([0-9]*\).*/\1/p' | head -1 || true
  )"
  env LEMMA_LOCALD_ROOT="${dev_locald_root}" \
    "${locald_bin}" send '{"cmd":"shutdown-daemon","id":"dev-refresh"}' \
    >/dev/null 2>&1 || true
  if [[ -n "${stale_pid}" ]]; then
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      kill -0 "${stale_pid}" 2>/dev/null || break
      sleep 0.5
    done
    if kill -0 "${stale_pid}" 2>/dev/null; then
      echo "Previous dev locald (pid ${stale_pid}) ignored shutdown; stopping it." >&2
      kill -9 "${stale_pid}" 2>/dev/null || true
      sleep 1
    fi
  fi
fi

# A locald that was killed never got to run its own `stop()`, so the VM helper
# it was supervising is reparented to init and keeps holding the runtime
# directory and its vsock. The next run then starts a second VM against the same
# disk, and the survivor wins: "Lemma's private runtime exited (signal: 9)".
#
# The helper takes its runtime path in argv, so unlike locald it can be matched
# without risking the real install's VM.
vz_pattern="lemma-vz .*${dev_locald_root}"
if pgrep -f "${vz_pattern}" >/dev/null 2>&1; then
  echo "Retiring an orphaned dev VM helper." >&2
  pkill -f "${vz_pattern}" >/dev/null 2>&1 || true
  # pkill only asks, and a VM shutting down takes its time over the disk. One
  # still going would hold it against the next start, or write into the root
  # `--fresh` is about to remove. Waited for, then refused rather than raced,
  # as for the Agent Host below.
  for _ in $(seq 1 20); do
    pgrep -f "${vz_pattern}" >/dev/null 2>&1 || break
    sleep 0.5
  done
  if pgrep -f "${vz_pattern}" >/dev/null 2>&1; then
    echo "A dev VM helper for ${dev_locald_root} is still stopping; run this again in a moment." >&2
    exit 1
  fi
fi

# --fresh: a first run again, from nothing. Done here rather than as an
# `rm -rf` before `make desktop-dev`, because the order is the whole point: the
# daemon above is asked to leave with the control token inside this root, and
# its VM helper is found by a path inside it. Deleting the root first left both
# running with nothing to find them by -- Ctrl-C stops the app, not the daemon,
# which is durable on purpose -- and the daemon wrote half the tree back while
# `rm` was still taking it apart: "Directory not empty".
if (( fresh )); then
  # Only ever one throwaway folder directly under /tmp, named plainly:
  # LEMMA_DESKTOP_APP_SUPPORT_DIR can point anywhere, and this deletes it. A
  # pattern on the whole path let `/private/tmp//` through -- all of /tmp --
  # and a path through a symlinked folder would be followed; one plain name
  # and nothing after it admits neither.
  fresh_name="${dev_support_root#/private/tmp/}"
  if [[ "${fresh_name}" == "${dev_support_root}" ]]; then
    fresh_name="${dev_support_root#/tmp/}"
  fi
  plain_name='^[A-Za-z0-9_-][A-Za-z0-9._-]*$'
  if [[ "${fresh_name}" == "${dev_support_root}" || ! "${fresh_name}" =~ ${plain_name} || -L "${dev_support_root}" ]]; then
    echo "--fresh clears only a dev root named directly under /tmp, not ${dev_support_root}." >&2
    exit 1
  fi
  # locald stops its Agent Host on the way out; one it was killed before
  # stopping is matched by its data dir, which is in argv. pkill reads a
  # regular expression, and the only character a plain name can carry that
  # means something there is the dot.
  agent_host_pattern="lemma-agent-host --data-dir ${dev_support_root//./\\.}/"
  pkill -f "${agent_host_pattern}" >/dev/null 2>&1 || true
  # pkill only asks. The host finishes its own shutdown -- up to five seconds
  # for its agents -- and one still going would write into the root as it is
  # removed, so `--fresh` would not start from an empty one. Waited for, then
  # refused rather than raced.
  for _ in $(seq 1 20); do
    pgrep -f "${agent_host_pattern}" >/dev/null 2>&1 || break
    sleep 0.5
  done
  if pgrep -f "${agent_host_pattern}" >/dev/null 2>&1; then
    echo "An Agent Host from ${dev_support_root} is still stopping; run this again in a moment." >&2
    exit 1
  fi
  # PostgreSQL and Valkey are detached on purpose, so a daemon that is gone
  # leaves them running. Deleting their folder under them is worse than
  # leaving them: the old postmaster notices its data is gone, exits, and on
  # the way out unlinks its socket by path -- which by then is the *new*
  # cluster's socket, leaving a server nobody can reach.
  native_root="${dev_locald_root}/native"
  postmaster="${native_root}/postgres/postmaster.pid"
  if [[ -f "${postmaster}" ]]; then
    pg_pid="$(head -1 "${postmaster}")"
    kill -INT "${pg_pid}" 2>/dev/null || true
    for _ in $(seq 1 40); do kill -0 "${pg_pid}" 2>/dev/null || break; sleep 0.25; done
  fi
  valkey_pattern="valkey-server unixsocket:${native_root//./\\.}/run/"
  pkill -f "${valkey_pattern}" >/dev/null 2>&1 || true
  for _ in $(seq 1 20); do
    pgrep -f "${valkey_pattern}" >/dev/null 2>&1 || break
    sleep 0.25
  done
  rm -rf "${dev_support_root}"
  echo "Starting from an empty dev root at ${dev_support_root}"
fi

declare -a source_env=()
if (( source_mode )); then
  # The VM guest artifacts are the one thing a checkout cannot build on demand,
  # so reuse the ones an install already downloaded. Read-only: every mutable
  # path still points at the throwaway root below.
  installed_runtime="${LEMMA_DESKTOP_MANAGED_RUNTIME_ROOT:-}"
  if [[ -z "${installed_runtime}" ]]; then
    releases="${HOME}/Library/Application Support/Lemma/runtime/releases"
    # `|| true`: with no install there is no releases folder, `find` fails,
    # and under `set -euo pipefail` that failure ended the script right here
    # -- silently, a line above the message that says what to do about it.
    installed_runtime="$(
      find "${releases}" -maxdepth 2 -type d -name managed-runtime 2>/dev/null |
        grep -v '/\.' | sort | tail -1 || true
    )"
  fi
  if [[ -z "${installed_runtime}" || ! -d "${installed_runtime}" ]]; then
    echo "No managed runtime found to borrow." >&2
    echo "Install one once (any released Desktop build will do), or build the" >&2
    echo "artifacts with the Release Local Images workflow (publish: false)." >&2
    echo "Override the location with LEMMA_DESKTOP_MANAGED_RUNTIME_ROOT." >&2
    exit 1
  fi

  release_manifest="$(dirname "${installed_runtime}")/local-runtime/release.json"
  if [[ ! -f "${release_manifest}" ]]; then
    echo "Managed runtime at ${installed_runtime} has no sibling release.json." >&2
    exit 1
  fi

  # locald renders the manifest itself, deliberately. It owns the managed
  # runtime's Postgres and Redis passwords -- it generates them and boots the VM
  # with them -- so a manifest rendered out here could not agree with the
  # database the backend is about to connect to.
  # A checkout that has never run the frontend -- a new worktree -- has
  # neither its packages nor the built SDK it imports, and fails only once the
  # window opens: "Cannot find package 'next'", then "Can't resolve
  # 'lemma-sdk'".
  if [[ ! -f "${repo_root}/lemma-typescript/dist/index.js" ]]; then
    echo "Building lemma-sdk (once)..."
    npm --prefix "${repo_root}/lemma-typescript" ci --no-audit --no-fund
    npm --prefix "${repo_root}/lemma-typescript" run build
  fi
  if [[ ! -d "${repo_root}/lemma-frontend/node_modules/next" ]]; then
    echo "Installing lemma-frontend packages (once)..."
    npm --prefix "${repo_root}/lemma-frontend" ci --no-audit --no-fund
  fi
  # PostgreSQL and Valkey run on the Mac (docs/architecture/desktop.md). A
  # checkout has no pack to take them from, so build them once per version of
  # the build script -- a few minutes, then cached.
  infra_key="$(shasum -a 256 "${repo_root}/scripts/build_native_infra.py" | cut -c1-12)"
  native_infra="${LEMMA_DESKTOP_NATIVE_INFRA_ROOT:-${HOME}/Library/Caches/lemma-desktop/native-infra-${infra_key}}"
  if [[ ! -x "${native_infra}/postgres/bin/postgres" ]]; then
    echo "Building native PostgreSQL and Valkey into ${native_infra} (once)..."
    rm -rf "${native_infra}"
    python3 "${repo_root}/scripts/build_native_infra.py" --output "${native_infra}"
  fi
  # The `lemma` CLI the app carries for its Agent Host. A pack names its own to
  # local runs; a checkout has none, so without this an agent ran whatever
  # `lemma` the person installed, and every command asked for approval.
  cli_key="$(git -C "${repo_root}" rev-parse HEAD:lemma-cli HEAD:lemma-python 2>/dev/null | shasum -a 256 | cut -c1-12)"
  agent_cli="${HOME}/Library/Caches/lemma-desktop/lemma-cli-${cli_key}"
  if [[ ! -x "${agent_cli}/bin/lemma" ]]; then
    echo "Staging the agents' lemma CLI into ${agent_cli} (once per CLI change)..."
    rm -rf "${agent_cli}"
    uv run --project "${repo_root}/lemma-backend" python "${repo_root}/scripts/build_desktop_lemma_cli.py" --output "${agent_cli}"
  fi
  source_env=(
    "LEMMA_AGENT_HOST_CLI_ROOT=${agent_cli}"
    "LEMMA_LOCALD_NATIVE_INFRA_ROOT=${native_infra}"
    "LEMMA_LOCALD_SOURCE_ROOT=${repo_root}"
    "LEMMA_LOCALD_SOURCE_RELEASE_MANIFEST=${release_manifest}"
    "LEMMA_LOCALD_MANAGED_RUNTIME_ARTIFACT_ROOT=${installed_runtime}"
    # A pack root is still required to reach the native renderer; source mode
    # takes precedence over it and never reads it.
    "LEMMA_DESKTOP_HOST_PACK_ROOT=$(dirname "${installed_runtime}")/local-runtime"
  )
  echo "Running Desktop local mode from ${repo_root}"
  echo "  borrowing the managed runtime at ${installed_runtime}"
else
  source_env=("LEMMA_DESKTOP_HOST_PACK_ROOT=${host_pack_root}")
fi

declare -a control_env=()
if (( open_control )); then
  control_env=("LEMMA_DESKTOP_OPEN_CONTROL=1" "LEMMA_DESKTOP_CONTROL_DEBUG=1")
fi

# Local mode is forced, so a dev run goes straight to starting the stack. With
# --chooser it is not: a dev root that has never chosen opens at the first-run
# chooser, and "Install local services" starts it the way a new install does --
# including the questions asked while it sets up.
#
# Only a root that has never chosen: one that has keeps its choice, which is
# what --fresh is for. And a mode inherited from the caller's environment would
# skip the chooser as surely as the forced one, so it goes too.
declare -a mode_env=("LEMMA_DESKTOP_CONNECTION_MODE=local")
if (( show_chooser )); then
  mode_env=()
  unset LEMMA_DESKTOP_CONNECTION_MODE
fi

cd "${repo_root}/desktop"
exec env \
  LEMMA_DESKTOP_APP_SUPPORT_DIR="${dev_support_root}" \
  ${mode_env[@]+"${mode_env[@]}"} \
  LEMMA_DESKTOP_RUNTIME_ROOT="${repo_root}" \
  "${source_env[@]}" \
  ${control_env[@]+"${control_env[@]}"} \
  LEMMA_DESKTOP_LOCALD_BIN="${locald_bin}" \
  LEMMA_DESKTOP_VZ_BIN="${vz_bin}" \
  npx -y "${tauri_cli}" dev
