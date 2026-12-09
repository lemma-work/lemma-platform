# Functions on the host on Desktop

**Status:** macOS on Apple Silicon, local deployments. The default there,
and on Desktop the only target for now: nothing yet selects the Linux sandbox
for functions (§2). Everywhere else the default
(`FUNCTION_RUNTIME_TARGET=auto`) runs functions in the deployment's sandbox
fabric unchanged; an explicit `host` selects the host on any platform.

**Related:** [Sandbox function execution](sandbox/function-execution.md) ·
[Host execution on Desktop](desktop-host-execution.md) ·
[Desktop security](desktop-security.md)

## 1. What it is for

A pod's functions -- run directly, from a workflow's function node, from a
schedule (which starts a workflow), or from an app -- ran in a `FUNCTION`
sandbox. On Desktop that sandbox is a container in the guest VM, so a Mac
without the VM ran no functions at all.

Here the same `lemma-function-runtime`, with the same protocol
([function-execution.md §5](sandbox/function-execution.md#5-invocation-protocol-v2)),
runs as a process on the Mac: one per pod, started by the backend, on
loopback, under its own Seatbelt profile. Everything above the runtime -- the
run row, the delegated token, deadlines, cancellation, terminal reports,
revisions -- is the code every other deployment runs.

## 2. Where functions run: one setting

`FUNCTION_RUNTIME_TARGET` (`workspace/config.py`) is `auto`, `host` or
`sandbox`. `auto` means the host on a Desktop installation on macOS and the
sandbox fabric everywhere else. It is read in exactly one place,
`workspace/services/function_runtime_target.py`, and everything that differs
between the two reads that:

| What differs | Host | Sandbox |
|---|---|---|
| The pod's sandbox row | slug `host-functions`, id a UUIDv8 tagged `lmhfn1` derived from the pod (`domain/host_functions.py`) | slug `default`, id the pod id |
| Provider | `HostFunctionProvider`, reached through `HostRoutingProvider` by the id's tag | the configured one |
| Profile on the lease | `function-python-v1-host` | `function-python-v1` |
| Dependencies built for | `aarch64-apple-darwin` | `x86_64-manylinux_2_28` (or `FUNCTION_BUILDER_PYTHON_PLATFORM`) |
| Artifact ABI | `lemma-function-python-3.14-macos-arm64-1` | `lemma-function-python-3.14-linux-x86_64-1` |
| Gateway the runtime reaches the backend at | `FUNCTION_HOST_RUNTIME_GATEWAY_URL` (loopback), else `API_URL` | `FUNCTION_RUNTIME_GATEWAY_URL`, else `API_URL` |

Desktop offers no way to run functions in the Linux sandbox yet: locald
starts the backend with a cleared environment and does not pass
`FUNCTION_RUNTIME_TARGET`, and the VM is enabled by a setting of its own. On
other deployments the backend's environment sets it.

**The two fabrics never share anything.** Separate rows and ids mean a
switch never adopts the other fabric's runtime; the endpoint cache keys on
the profile name, so an endpoint leased on one is never served for the other.

**A revision is built for one of them.** The target is part of the build
(platform) and of the manifest (ABI), so it is part of the revision hash: the
same source saved for the Mac and for the VM is two revisions. A runtime
refuses an artifact built for another ABI before importing anything
(`sandbox_runtime/function/worker.py`).

**A revision built for the other target is rebuilt when it is called.** A pod
imported from the cloud, or a revision saved while functions ran in the VM,
needs no action from anyone. Before a run starts, the dispatcher compares the
ABI its revision was built for with where functions run now
(`function/application/revision_retarget.py`). On a mismatch it rebuilds the
function's current revision from its stored source and dependency list -- the
build a save of the unchanged code runs, keeping its schemas -- makes that the
current revision, and moves the PENDING run onto it, so the run never starts
on the old one. This is in the dispatcher rather than where a run is created
because a workflow step creates its run inside the workflow's own
transaction, where nothing can be built.

- *Cheap when nothing changed.* A revision is immutable and named by its
  content hash, so its ABI is read from the artifact's manifest once and
  cached in Redis (`revision_hash -> runtime_abi`); every later run of it is
  one Redis read.
- *Once per function.* Concurrent calls take a Redis lock on (function,
  target ABI); one builds and publishes the new revision hash, the others wait
  for it and use it.
- *A dependency with no macOS build* fails the run with the builder's own
  message, which names the Linux sandbox as the way out.
- *Only the current revision.* A save that lands during the rebuild wins, and
  an earlier revision run by reference is not rebuilt; the runtime's refusal
  is what those runs report.

A dependency that publishes nothing for macOS arm64 fails the save with a
message that says so and names the Linux sandbox as the way out, rather than
uv's resolver output alone (`function_artifact_builder.py`).

## 3. Who starts the runtime: the backend

The backend starts each pod's runtime itself (`workspace/providers/host_function.py`),
as it starts every other sandbox through a provider. Not the Agent Host, and
not locald:

- **The Agent Host** is paired to one person, and pauses while they are signed
  out. Its `op` channel serves that person's own runs on their Mac
  ([desktop-host-execution.md §2](desktop-host-execution.md#2-who-gets-it)). A
  function runs for whoever calls it -- a workflow, a schedule, an app, a
  contact who is not a member -- including when nobody is signed in.
- **locald** supervises the deployment's fixed services from a manifest. It
  has no channel the backend can ask for a per-pod process on, and adding one
  would split one lifecycle across two processes.
- **The backend already owns this lifecycle**: create on first lease, idle
  release, quarantine, the orphan sweep, epochs. A provider is the seam all of
  it goes through, so the host is one more provider, routed by sandbox id
  exactly as host workspaces are (`HostRoutingProvider`).

The runtime cannot outlive the backend. It is started with its stdin a pipe
from the backend and `--exit-with-stdin`, so when the backend dies for any
reason the pipe closes and the runtime stops, waiting at most
`HOST_GRACEFUL_SHUTDOWN_SECONDS` for open requests -- a synchronous run's
request lasts as long as the run, and a dead backend is not there to signal
the group. Each revision worker is passed the runtime's pid and kills its own
process group when its parent is no longer that runtime, including a runtime
that died before the worker ran a line. A graceful stop closes stdin, waits,
then signals the process group.

**Idle release.** Idle is counted from the last lease, so a long run looks
idle the whole time it runs. Before the idle sweep releases a host runtime it
asks it what it has in flight (`GET /activity`: every unsettled run, every
schema inspection), through the provider's `list_processes`; a runtime that
cannot answer is busy. That answer is a snapshot, so release itself first
asks the runtime to drain (`POST /drain`): under its admission lock it either
finds work and changes nothing -- release then backs off until the next sweep
-- or finds none and turns every later run and inspection away with 503, which
the invoker replays on a fresh runtime. Only the idle sweep releases a function
sandbox. **Destroy** stops unconditionally and removes the pod's folder, which carries no
epoch, under the sandbox's lock that `create` takes, and not while a newer
epoch of the same sandbox runs in it.

## 4. The process

`host_function_launch.py` decides what the process is, as data:

- **Listening socket.** The backend binds `127.0.0.1:0` and passes the socket
  as `--fd`, so the port is known before the process starts and nothing else
  can take it.
- **Token.** A random per-process token, required on every route but
  `/healthz` as `X-Lemma-Runtime-Token` (the runtime's existing middleware);
  `reach_port` returns it as a lease header.
- **Environment built from nothing.** The backend's own holds its database
  and Redis passwords and every provider key. The runtime gets `PATH`,
  `HOME`, `TMPDIR` and caches inside the pod's folder, `PYTHONPATH`, the
  token, the gateway allow-list (`127.0.0.1`, `localhost`), its ABI, its
  rlimits and `SSL_CERT_FILE` (the standalone CPython has no system trust
  store path on macOS).
- **Interpreter.** In a host pack, the pack's standalone CPython with `-S`
  and `PYTHONPATH=function-runtime/app:function-runtime/site-packages`: the
  interpreter's own site-packages are the backend's, and a function must see
  what the Linux image gives it -- the runtime's locked closure from
  `sandbox-images/templates/function-python` and the SDK -- not the backend's.
  Workers inherit `-S`. From a checkout, the backend's own interpreter and
  source.
- **Per pod.** Each pod's folder is `<WORKSPACE_HOST_FUNCTION_ROOT>/<sandbox id hex>`:
  home, temp, artifact cache and per-run scratch.
- **Limits.** Deadlines, output and log caps are the runtime's own, unchanged.
  The runtime also lowers its own rlimits at start, inherited by every worker:
  no core dumps, 4096 open files, 4 GiB for any one file
  (`runner.apply_resource_limits`).

## 5. The Seatbelt profile

`workspace/providers/host_function_sandbox.sb`, passed as `sandbox-exec -p`.
Stricter than the agent's
([desktop-host-execution.md §6](desktop-host-execution.md#6-the-seatbelt-profile)),
because an agent's commands run for the person at the Mac and a function runs
for anyone who can call it:

- **Deny by default**, Mach services allowed by name (logging, directory
  services, DNS, TLS trust) -- no launchd, LaunchServices, Apple Events,
  Keychain or preferences.
- **Reads:** the system's libraries and configuration, the interpreter's
  prefix, the runtime's code, and the pod's own folder. Nothing in the home
  folder beyond the path to those. Metadata is readable everywhere, because
  resolving a path walks every folder above it; contents are not. A checkout
  adds its virtual environment and SDK source, and may list (not read) the
  backend's source root so the import system finds `sandbox_runtime` in it.
- **Writes:** inside the pod's own folder, `/dev/null` and `/dev/zero`. Not
  the folder's own entry: a function that could move it could put a link to
  anywhere in its place, and the next launch would hand that target to the
  runtime. Inside it anything may be a link the function planted, so the
  backend, which is not confined, never resolves the pod's entry, replaces
  whatever is not a real folder at it and at `home`, `tmp`, `cache` and `runs`
  before making anything there, and opens the runtime's log with
  `O_NOFOLLOW | O_NONBLOCK` after removing anything but a plain file with one
  link. Run scratch it removes without following links; the runtime's own
  writes through a link are the kernel's to refuse.
- **Network:** open to the internet, for now; outbound restriction is later
  work. On this Mac's loopback the profile allows the backend's gateway
  (`GATEWAY_PORT_n`, the port of `FUNCTION_HOST_RUNTIME_GATEWAY_URL`, else
  `API_URL`) and denies other ports at the addresses Seatbelt's `localhost`
  matches: everything else listening there acts for the person at the Mac --
  the agent's browser, whose gate forwards cookie reads and `Runtime.evaluate`
  and whose Chrome port is unfiltered CDP, locald, their own dev servers. The
  browser's two ports, read from the Agent Host's `browser/ports.json` at each
  launch -- the gate does not serve until they are written there -- are
  refused on every address and for bind (`REFUSED_PORT_n`). A runtime
  launched before those ports moved is stopped, whether or not it is asked
  for, within a second and its stop graces; a gate on new ports serves
  nothing, Chrome included, until that handover has passed.
  Outbound connections to Unix-domain sockets are refused, except DNS's.

`WORKSPACE_HOST_FUNCTION_CONFINEMENT=none` runs without it, for a platform
that has no Seatbelt (a Linux CI runner running the host lane).

## 6. The host pack

`scripts/build_local_host_pack.py` writes `backend/function-runtime/`
(`app/sandbox_runtime` and `site-packages/`, byte-compiled at build because the
profile lets the runtime write none of it) and `backend/bin/uv`, which builds
every function's dependencies on a Mac that may have no `uv`.
`desktop/contracts/host-pack-layout.json` names all three, and
`scripts/check_host_pack.py` imports the runtime under `-S` and asserts the
backend's packages are not on its path.

locald (`native_host_pack/build.rs`) sets the backend's
`FUNCTION_HOST_RUNTIME_GATEWAY_URL` to its loopback port and
`WORKSPACE_HOST_FUNCTION_ROOT` under the data root, and -- only when the pack
carries them -- `WORKSPACE_HOST_FUNCTION_RUNTIME_PATH`,
`WORKSPACE_HOST_FUNCTION_PYTHON` and `FUNCTION_BUILDER_EXECUTABLE`.

## 7. Tests

| Lane | What it proves |
|---|---|
| Backend unit (`test_host_function_launch.py`, `test_host_routing.py`, `test_function_artifact_builder.py`, `test_function_runtime_gateway_url.py`) | the launch plan as data (`-S` in a pack, an environment with none of the backend's, canonical Seatbelt parameters, a folder per pod, and a link at the pod's entry never becoming `ROOT`); the target truth table and the profile per target; the build platform, and the macOS message; loopback gateway on the host; host function ids routed to the host provider only |
| Backend, real process (`test_host_function_runtime_process.py`) | the provider starts a runtime that fetches and runs an artifact without the backend's environment; release stops it, but backs off from a runtime that took work after the sweep looked, and a runtime whose drain went unanswered is asked again before it is handed out; the folder above the pods' is made on a fresh install; it stops when its stdin closes, and mid-run within `HOST_GRACEFUL_SHUTDOWN_SECONDS` plus 8 seconds of slack -- bounded, not proof of the grace itself; a run in flight is listed for the idle sweep; a link planted at `runtime.log` or in place of the pod's folder or `runs` is replaced, not written through, and a FIFO there is never waited on; destroying an old epoch, or one still stopping, never removes the folder a newer epoch runs in; it refuses a Linux artifact; on macOS (`local_host`), under the real profile, a file outside the pod's folder is unreadable and unwritable, its own folder writable, and the folder itself cannot be moved; and (`test_host_function_network.py`) the gateway is reached; a stand-in browser port and another loopback port are refused at `127.0.0.1`, `0.0.0.0`, `::1` and `::ffff:127.0.0.1`, and the browser port at `::ffff:0.0.0.0` too |
| `sandbox_runtime` (`test_function_resource_limits.py`, `test_function_worker_orphan.py`, `test_function_server.py`) | the rlimits are lowered when asked, never raised, and untouched otherwise; a worker whose runtime died before it started is killed; `/activity` lists unsettled runs and inspections; `/drain` refuses while busy and, once drained, turns runs and inspections away with 503 |
| Backend e2e (`test_host_function_execution_e2e.py`) | no sandbox fabric up: saving a function with a third-party package (and a compiled one on macOS) builds for the host; an API run through the HTTP API writes a record through the Lemma API with its delegated token; a JOB function queued through `FunctionControlAdapter.execute_function`, as a workflow node queues it, and run by its `function.run` work item completes on this machine and writes its record (no workflow node, suspension or resumption is exercised) |
| locald (`native_host_pack/tests/manifest.rs`, `domain.rs`, `layout.rs`) | the loopback gateway and folder always; the runtime, Python and `uv` only from a pack that carries them; the layout contract |
