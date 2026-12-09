# Host execution on Desktop

**Status:** macOS, local deployments. Windows and Linux keep VM execution.

**Related:** [Agent Host](agent-host.md#the-link) ·
[Desktop security](desktop-security.md) ·
[Sandbox provider adapters](sandbox/provider-adapters.md) ·
[Functions on the host](desktop-host-functions.md)

## 1. What it is for

On Desktop, every command a Lemma agent ran used to execute inside a container
in the guest VM. That is the right boundary for a Lemma shared with other
people, and the wrong one for the person whose Mac it is: their `gh` login,
git credentials, Homebrew tools and checked-out repositories are on the Mac,
and the VM cannot see any of them.

Host execution runs a user's agent commands **on their own Mac** -- the one
whose Agent Host is paired to them -- inside an OS
sandbox modelled on Claude Code's, so `gh pr create` or `npm run dev` just
works. The agent's browser runs on the Mac too, headless, outside the
sandbox ([§10](#10-the-agents-browser-on-the-mac)). An install that keeps the
browser in the Linux VM instead reaches a server the agent started on the Mac
through a separate piece, the
[loopback relay](desktop-security.md#the-loopback-relay): the VM browser of
the user this Mac's Agent Host is paired to asks for `localhost:3000`, and when nothing in the sandbox serves it
the request reaches port 3000 on the Mac's own loopback.

This is about an agent's commands. A pod's *functions* also run on the Mac,
but for whoever calls them and under a stricter profile, started by the
backend rather than the Agent Host: see
[Functions on the host on Desktop](desktop-host-functions.md).

## 2. Who gets it

There is no installation owner and no privileged account. A run is routed by
the **Agent Host pairing**: a host is paired to exactly one user, and only that
user's runs are ever routed to it. A run executes on the host only when **all**
of these hold; otherwise it gets the VM sandbox, exactly as before
(`app/modules/agent/agent_host/control/host_execution_selection.py`).

1. The deployment is a Desktop local install (`DEPLOYMENT_KIND=desktop`): the
   backend runs beside the hosts it routes to. A hosted deployment never routes
   a run to a machine.
2. The run acts as the conversation's user -- the workspace is theirs.
3. The run's **triggering human** is that user, in Lemma's own app
   (`triggered_by_run_user`): their message, the queued follow-up of messages
   they sent, a retry, an approval resume, or an answer to a question. A
   `wait_for` waking qualifies only when the run it continues -- the newest
   earlier run in the conversation that is not itself a wake -- was one of
   those. The conversation itself must have been opened in the app: one that
   a workflow, a schedule, a surface or a notification opened says so in its
   `origin`, and no run in it ever executes on the host, whatever later
   arrives in it. A teammate's
   reply to a message the agent sent (`message_replies`) never qualifies:
   somebody else's words would drive commands on the user's Mac. Nor does an
   inbound channel message (Slack, email, Telegram, WhatsApp -- the platform's
   assertion, not the user's session), or any sub-agent conversation.
4. The user the run is for has a paired Agent Host that is **online**, with
   **host execution turned on** (Settings → This Mac → Coding agents). The host
   reports this on `hello` and on every `control` as `host_execution: {enabled,
   platform, available}`; Lemma routes here only when `enabled` and
   `available` are both true. `available` is macOS with
   `/usr/bin/sandbox-exec`. The setting is `host_execution` on the **local
   pairing** in the Agent Host's `config.json` -- the pairing with the Lemma
   installed on this Mac, plain HTTP to loopback (`TargetConfig::
   is_local_install`) -- toggled by `lemma-agent-host host-execution
   enable|disable` or locald's `agent-host.host-execution` (`{"enabled":
   bool}`), both of which act on that pairing only. A running host notices
   within five seconds and says so on its next `control`, without a reconnect.
   **Only the local pairing runs `op` frames at all**: every other pairing on
   the Mac -- a hosted workspace, a teammate's shared install -- has no exec
   relay, reports `enabled: false`, and answers an `op` as a host without
   host execution. A server elsewhere asking this Mac to `process.start` is
   exactly what the switch must never mean. An older host kept one host-wide
   `host_execution`; it is moved onto the local pairing when the config is
   read and never written again. The local pairing is also paused -- no host
   commands, no new runs -- while somebody other than its person, or nobody,
   is signed in to the app ([Agent Host](agent-host.md)).

A user with more than one usable host is routed to the one the conversation's
most recent host run used, and otherwise to the most recently seen. Somebody
else on the same installation is routed to their own paired host if
they have one, and to the VM otherwise. Whoever controls a host's machine
chooses whether it runs anything at all: the switch lives on that machine.

   In the app it is the "Run commands on this Mac" switch under Settings →
   This Mac → Coding agents. The switch calls the Tauri command
   `set_host_execution`, which only the app's own window on this installation's
loopback origin may call
   (`require_local_settings_caller`) and which sends locald nothing but the
   boolean. It reads its state from the Agent Host status locald reports,
   `host_execution: {enabled, available}`, and is disabled with the reason
   when `available` is false.

This check happens once, when a run's sandbox is chosen, and the choice --
VM, or which host and which folder -- is recorded on the run. A run never
moves between the two mid-flight, nor between two Macs. If the
host goes offline, an operation fails with a sentence the agent can act on
("This Mac is not connected"). It does not fall back to the VM, because a
command half-run in two places is worse than one that clearly did not run.

## 3. Shape

```
backend (on the Mac)                      lemma-agent-host (on the Mac)
  AgentHostSandboxProvider                  link worker
    │  op request ── Redis ──► link session ──ws `op`──►  exec relay
    │                                                        │ stdio, JSON lines
    │  ◄── Redis reply ◄── link session ◄──ws `op_ok`──      ▼
                                              lemma-agent-host exec-server
                                              one per open workspace, each under
                                              sandbox-exec + host-sandbox.sb
                                                 processes · PTYs · files
```

- **The provider** (`app/modules/workspace/providers/agent_host.py`) implements
  `SandboxProvider` and `SandboxOpsProvider`. Each operation becomes one `op`
  request to the host paired to the run's user.
- **Routing.** Only one replica holds a host's socket (newest connection wins),
  and the provider may be running on another replica. The provider publishes
  the request on the host's notice channel with a one-off reply channel. The
  session holding the socket forwards it as an `op` frame and publishes the
  answer to the reply channel. If no session picks the request up within
  `OP_PICKUP_TIMEOUT` (2 s), the host is treated as offline.
- **The exec-server** is `lemma-agent-host exec-server`, the same binary,
  spawned by the link worker under `sandbox-exec -p <host-sandbox.sb>` with
  the parameters below, **one per open workspace**. Every process it starts
  and every file it touches inherits that confinement. It speaks JSON lines on
  stdin/stdout: `{id, workspace, method, params, deadline_ms}` in,
  `{id, result}` or `{id, error: {kind, message, retryable}}` out, answered in
  whatever order ops finish. When its stdin closes it kills every process
  group it started and exits. It also reports each group it starts to the
  relay (a `group` field the relay strips from `process.start`'s answer), and
  when an exec-server's output ends -- it exited, crashed, or was killed after
  its stop grace -- the relay, outside the sandbox, kills whatever of those
  groups is left. The relay does the same for every workspace when the link
  worker that owns it goes away. A crash of the Agent Host itself closes each
  exec-server's stdin, which stops them in turn.
- **Why one per workspace.** Seatbelt fixes a process's confinement when it
  starts, and a workspace's root and granted folders are only known at
  `workspace.open`. One exec-server per host would have to be confined to the
  union of every workspace's folders -- so a command in one conversation could
  write into another's bound project -- or be restarted with wider parameters
  whenever a workspace opened somewhere new, killing every other workspace's
  running commands. One per workspace costs a process each and confines each
  to exactly its own root and grants. A `workspace.open` naming a different
  root or grants than the running exec-server was started with replaces it.
- **Restarts.** An exec-server that exits is restarted with backoff (250 ms
  doubling to 30 s) and its workspace reopened. Its processes died with it, so
  reads of them answer `process_not_found`. While it is down, ops answer
  `exec_server_unavailable` (retryable). An Agent Host restart forgets every
  open workspace: ops then answer `workspace_not_open`, and **the provider
  reopens the workspace and retries once**.

## 4. The `op` frames

Lemma → host requests. The id namespace is separate from host-originated ids;
an answer is matched by `re` against the requester's own ids only.

```json
{ "type": "op", "id": "s42", "body": { "workspace": "<uuid>", "method": "process.start", "params": { … }, "deadline_ms": 30000 } }
{ "type": "op_ok", "re": "s42", "body": { "result": { … } } }
{ "type": "error", "re": "s42", "body": { "code": "OP_FAILED", "message": "…", "retryable": false, "detail": { "kind": "not_found" } } }
```

`workspace` is the sandbox's logical id. The host maps it to its root folder
(§5) and refuses an op for a workspace it has not been told to `open`.

**File data never rides the link.** The API reads no websocket message past
1 MiB (`WS_MAX_BYTES`) and closes the socket with 1009 on one, so a file chunk
crosses HTTP as a *transfer* the op names
([agent-host.md](agent-host.md#bulk-bytes)):

- `file.write` names a chunk Lemma staged, `transfer: {id, size, sha256}`. The
  host fetches it (`GET /agent-host/transfers/{id}`), checks its size and
  SHA-256, and writes it.
- `file.read` names an empty slot, `transfer: {id, max_bytes}`. The host reads
  at most `max_bytes`, delivers the chunk (`PUT /agent-host/transfers/{id}`,
  its SHA-256 in `x-lemma-sha256`), and answers `size` and `sha256` instead of
  `data`. Lemma takes the bytes only if they match that answer.

A read chunk is at most `OP_MAX_DATA_BYTES` (1 MiB) and a write chunk half
that (`WRITE_CHUNK_BYTES`, so it still fits a frame inline for a host without
transfers), so large files still move as ranged reads and chunked writes. The relay -- outside the sandbox -- does
the HTTP half, and the exec-server still reads and writes base64 `data` on its
stdio; confined, it has no network. What still travels inline is held to
`INLINE_DATA_BYTES` (256 KiB before base64): `process.read` output (Lemma
asks with `max_bytes`), `process.input`, `secret.deliver` and `initial_input`.
A larger secret or initial input is refused before anything is sent. An op
answer that would still not fit in a frame is answered `too_large` instead.

A host released before transfers reports no `transfers` in `host_execution`.
Its link session does the host's half for it: a write's chunk is put inline as
`data`, and a read asks for at most `INLINE_DATA_BYTES` and its inline answer
is delivered into the slot. That host ignores `process.read`'s `max_bytes`
and answers with whatever its process kept since the last read, one JSON
object per chunk with its data base64'd. Its ring is bounded in raw bytes
only, so its `process.start` is sent `output_limit_bytes` of at most
`OLD_HOST_OUTPUT_LIMIT_BYTES` (about 14 KiB, `old_host_params`): small enough
that even a process flushing one byte per chunk answers inside the ceiling. A
command that prints more than that between two reads keeps its newest output
and reports the rest as truncated (`truncated_before_sequence`); the command's
output then says where something was dropped (`process_output`).

| `method` | `params` | `result` |
|---|---|---|
| `workspace.open` | `conversation_id` (uuid \| null), `root_hint` (host folder \| null), `slug` \| null, `date` (`yyyy-mm-dd`) \| null, `grants` `[path]` (≤ 8), `lemma_cli` (folder \| absent; §6), `machine` (bool, default false; below) | `root` (host absolute path), `home`, `platform` |
| `workspace.close` | — | `{}` |
| `process.start` | `operation_id`, `shell_command` \| `argv`, `cwd`, `environment` `[{name,value}]`, `tty` `{rows,cols}` \| null, `output_limit_bytes`, `initial_input` (b64) \| null | `process_id` |
| `process.read` | `process_id`, `after_sequence`, `wait_ms` (≤ 30 000), `max_bytes` (≤ 1 MiB; Lemma sends 256 KiB) | `chunks` `[{sequence, stream: stdout\|stderr\|pty, data}]`, `next_sequence`, `truncated_before_sequence`, `state` (`running`\|`exited`\|`killed`), `exit_code` |
| `process.input` | `process_id`, `data` | `{}` |
| `process.resize` | `process_id`, `rows`, `cols` | `{}` |
| `process.terminate` | `process_id`, `grace_ms` (default 2000) | `{}` |
| `process.list` | — | `processes` `[{process_id, command, state, exit_code, started_at}]` |
| `file.stat` | `path` | a `FileStat`: `path`, `kind` (`file`\|`directory`\|`symlink`), `size_bytes`, `modified_at` (RFC 3339), `mode` (permission bits as an integer), `sha256` (`sha256:<hex>`, files ≤ 32 MiB, else null) |
| `file.list` | `path` | `entries` `[FileStat]`, sorted by path, `sha256` always null |
| `file.mkdir` | `path` | `{}` |
| `file.read` | `path`, `offset`, `length` (≤ 1 MiB, default 1 MiB), `transfer` `{id, max_bytes}` | `eof`, `size`, `sha256` (the bytes go to the transfer) |
| `file.write` | `path`, `upload_id` (`[A-Za-z0-9_-]{1,64}`), `offset`, `transfer` `{id, size, sha256}`, `final`, `expected_sha256` (optional, on `final`; `sha256:<hex>` or bare hex) | `{}`, or the written `FileStat` on `final` |
| `file.move` | `source`, `destination` | `{}` |
| `file.delete` | `path`, `recursive` | `existed` |
| `secret.deliver` | `path`, `data` | `{}` (written 0600, parent 0700) |
| `python.ensure` | `session_id`, `cwd`, `interpreter` `[program, args…]` | `created` |
| `python.execute` | `session_id`, `cwd`, `interpreter`, `operation_id`, `code` (≤ 256 KiB), `environment` `[{name,value}]`, `output_limit_bytes` (≤ 256 KiB), `timeout_ms` | the worker's `PythonResult`: `operation_id`, `state` (`succeeded`\|`failed`\|`timed_out`), `stdout`, `stderr`, `result`, `error_name`, `error_message`, `traceback`, `output_truncated` |
| `python.delete` | `session_id` | `existed` |

`file.write` writes each chunk to a temporary sibling. `final` verifies the
digest, `fsync`s and renames it into place, so a reader never sees a partial
file; a mismatch removes the temporary and leaves the target untouched. An
upload not written to for 5 minutes is removed. Missing parent folders are
created. `stat`, `delete` and `move` act on a symbolic link itself; the other
file ops follow it.

`process.start` is idempotent on `operation_id`: a retry after a lost answer
returns the process it already started. When an `operation_id` is given it
*is* the `process_id`, because Lemma's sandbox protocol addresses every later
op by the id it chose. `shell_command` runs under
`/bin/bash -c` (no `-l`: the environment is already the login shell's);
`argv` runs directly. Each process leads its own process group (a `tty`
process its own session), so `terminate` sends SIGTERM to the group, then
SIGKILL to whatever of it is left after `grace_ms`, children that outlived the
leader included. A process ended by a signal, or by `terminate`, reads as
`killed`.

Process output is kept in a ring per process, bounded by
`output_limit_bytes` (default 1 MiB, at most 16 MiB), with 1-based sequences
that are exclusive in `after_sequence`, as in `sandbox_runtime`.
`next_sequence` is the sequence the next chunk will get, and
`truncated_before_sequence` the first one still held once anything was
dropped. One read carries at most `max_bytes` of output (`OP_MAX_DATA_BYTES`
when absent; at least one chunk); when it stops short, `next_sequence` is the first chunk it left out
and the process still reads as `running`, so a reader carries on.
`process.read` waits up to `wait_ms` for new output, and returns at once for
a process that has exited. A process reads as exited only once its reader has
all of its output (or 2 s after exit, for a background child holding the pipe
open). It is tracked for 60 seconds after it has exited and been read to the
end, or for 10 minutes after exit -- and never forgotten while anything in its
process group is still running, so `workspace.close` still reaches a server a
command left in the background. A `process.start` is checked, spawned and
registered in one step, so two tries of one `operation_id` start one process.

An op carries `deadline_ms` (default 120 s); past it the host answers
`timeout` itself. At most 32 ops run at once per link.

**Failures** use `detail.kind`, which the provider maps onto
`sandbox_runtime` errors: `not_found`, `already_exists`, `not_a_directory`,
`is_a_directory`, `permission_denied` (including a Seatbelt denial),
`outside_workspace`, `digest_mismatch`, `too_large`, `process_not_found`,
`workspace_not_open`, `exec_server_unavailable`, `timeout`, `invalid_request`
(a malformed op: unknown method, missing or mistyped parameter), `io_error`
(any other operating-system failure). `retryable` is true for
`exec_server_unavailable` and `timeout` only. The methods and kinds are listed
in `wire_contract.json` under `host_execution`, which both sides test against.

**Python sessions.** A persistent session is one interpreter per
`session_id`, its namespace kept between `python.execute` calls, as the VM
runtime's `python_session_manager` keeps one. The interpreter is the same
stdlib-only worker (`sandbox_runtime/workspace/python_worker.py`, copied into
the host pack as `tools/python_worker.py`) run by the pack's `tools/bin/python3`
(§6); the backend names the command in `interpreter`, because the pack is its
own release on the same Mac (`providers/host_tools.py`). The exec-server
(`host_exec/python.rs`) starts it in `cwd`, with its scrubbed environment,
inside the same Seatbelt confinement, leading its own process group (reported
as `group`, like `process.start`'s). Every `python.execute` carries `cwd` and
`interpreter`, so a session the Mac lost -- the Agent Host restarted, the
worker died -- is started again with an empty namespace rather than refused.
`timeout_ms` is the op's deadline less a margin: past it the worker's group is
killed and the answer is `timed_out`, in time to arrive. A call cut off before
its answer leaves the worker owing a line nobody will read, so the next call
replaces that worker. The last 16 answers are kept, so a retried
`operation_id` is answered again rather than run twice. A backend without a
host pack (development) raises `SandboxCapabilityUnsupported` with a sentence
that tells the agent to run `python3` through `exec_command`.

**Ports.** The provider declares `ProviderCapability.PORT_REACH`: Desktop's
backend runs on the same Mac, so a server a host command started is reached
at `http://127.0.0.1:<port>` with nothing in front of it, and the port proxy
and machine previews work on a host sandbox as on a VM machine
(`require_capability(..., sandbox_id=)` asks the fabric that sandbox is on).
`exec_command(service=...)` starts a named service on the host sandbox, on the
Mac the run recorded. `expose_port` on a host run with no machine named answers
the Mac's own `http://localhost:<port>/` -- Desktop sets no preview domain, and
the person is at that Mac -- or, where a preview domain is configured, a
preview of the host sandbox. DevTools' ports and the ports Lemma itself listens
on (its API and its app) are refused: a preview of either would hand Lemma or
the person's browser to whoever holds the link.

## 5. Paths

The workspace **root** is a real host folder, and paths in ops are host
absolute paths. The provider never rewrites a command string. The agent is told
its working directory by the host, never a hard-coded machine path:

- If the conversation is bound to a folder (the folder chip, or an Agent Host
  run's cwd), the root is that folder. The user's native tools and Lemma's
  tools then see the same files.
- Otherwise it is `~/lemma/c/<yyyy-mm-dd>/<conversation-slug>`, the same folder
  an Agent Host run would use: `date` and `slug` from `workspace.open`
  (`date` defaults to today, `slug` to the conversation id; the backend should
  send both so a reopen on another day finds the same folder).

**The Mac remembers the folder.** It owns the disk, so the host -- not Lemma --
keeps which root each conversation's workspace opened in
(`conversation-roots.json` beside the Agent Host's `config.json`, written by
the host; `host_exec/roots.rs`). An open with a `conversation_id` chooses, in
order:

1. `root_hint`, when it is the folder the user bound this conversation to (the
   user choosing, now);
2. the root this conversation opened in before, while it is still admissible
   (below) -- a default folder that was deleted is made again;
3. `root_hint`, when it is a folder under `~/lemma`;
4. the default folder above;

and records what it chose. So a re-open -- after the host restarted and forgot
every open workspace, or by a later run -- lands in the folder the
conversation already works in whatever day, slug or `~/lemma` hint Lemma
sends. The `root` in the answer stays authoritative; Lemma stores nothing about
folders but the root a run recorded (§9).

**The backend naming a folder is not the user choosing it.** The host uses a
`root_hint` or a grant only if it is a folder the user bound this
conversation to on this machine (the desktop shell records those from a native
folder dialog, in `conversation-folders.json`; see `conversation_folders.rs`),
or a folder under `~/lemma` that this paired workspace already owns in the
directory registry (`~/lemma/.lemma/directories.sqlite3`, the one Agent Host
runs claim their folders in; `conversation_directory.rs`) -- never a hidden
folder such as the registry's own, never the home folder or anything
containing it. The root a workspace opens in under `~/lemma` -- the default
folder included -- is claimed for this paired workspace as it opens, and one
another paired workspace owns is refused (`permission_denied`) rather than
shared. Any other `root_hint` is ignored in favour of the default root,
which `workspace.open`'s `root` reports; any other grant is dropped.

`machine: true` opens the root base itself, `~/lemma`, with no grants and
nothing claimed: My machine while the Linux sandbox is off, whose Terminal,
Files and Processes tabs see every conversation's folder. Lemma sends it only
for the person's own host sandbox (`my_mac_sandbox_id`), never for a
conversation's. It runs under the same profile as any other workspace; the
relay makes the directory registry before starting it, and the profile keeps
the registry's folder read-only (`REGISTRY`), so a command there cannot
rewrite which workspace owns which folder.

A path in a file op must resolve, after following symlinks, inside the root,
`$TMPDIR`, or a folder the user granted; otherwise `outside_workspace`. This
is the exec-server's own check, and Seatbelt enforces it again underneath.
Commands are not path-checked, only sandboxed.

## 6. The Seatbelt profile

`desktop/agent-host/resources/host-sandbox.sb`, compiled into the binary and
passed as `sandbox-exec -p`, parameterised with `-D ROOT=… -D HOME=… -D TMP=…
-D USER_TMP=… -D CACHE=… -D GRANT_0=… … -D GRANT_7=…`, plus
`RESOLVED_0`, `RESOLVED_1`, … (as many as needed), `KEEP_REPOSITORIES`,
`KEEP_REPOSITORY_ENTRIES` and, on the root base,
`REGISTRY`, `KEEP_ANY_DEPTH` and `HOST_CLONES` (below), all canonical paths (Seatbelt matches
`/private/var`, not `/var`). It is modelled on Claude Code's and Codex's:
**deny by default**, then broad reads, narrow writes, open network. Deny by
default rather than allow by default, because an allowed default also allows
the ways out of a sandbox that are not files at all -- `launchctl submit`,
`open -a Terminal`, Apple Events -- so Mach services are allowed by name
(logging, directory services, DNS, TLS trust, the Keychain, FSEvents).

The rule behind every write denial: **nothing a command writes may be run
later, unconfined, without the user asking for it.** The user's own terminal,
editor, git and the coding agents the Agent Host starts all run outside this
sandbox.

- **Reads:** allowed everywhere except credentials and private data, which are
  neither readable nor writable: `~/.ssh`, `~/.aws`, `~/.gnupg`,
  `~/.config/gcloud`, `~/.azure`, `~/.kube`, `~/.docker/config.json`,
  `~/.netrc`, `~/.npmrc`, `~/.pypirc`, `~/.git-credentials`,
  `~/.config/git/credentials`, `~/.pgpass`, `~/.my.cnf`, `~/.vault-token`,
  `~/.cargo/credentials{,.toml}`, `~/.gem/credentials`, `~/.terraform.d`,
  `~/.config/op`, `~/.password-store`, `~/.codex/auth.json`,
  `~/.claude/.credentials.json`; shell and REPL history (`~/.zsh_history`,
  `~/.zsh_sessions`, `~/.bash_history`, `~/.bash_sessions`, fish, Python,
  Node, psql, MySQL, SQLite, irb); `~/Library/Keychains`; browser and chat
  profiles under `~/Library/Application Support` (Chrome, Chromium, Edge,
  Vivaldi, Opera, Firefox, Arc, Brave, Slack, Discord), `~/Library/Safari`,
  `~/Library/Mail`, `~/Library/Messages`, `~/Library/Cookies`; and Lemma's own
  data -- `~/Library/Application Support/Lemma` (the Agent Host's pairing
  secrets and journal, the app's database and vault), `~/.lemma` (the CLI),
  and every `work.lemma.*` entry under `~/Library/{Application Support,WebKit,
  HTTPStorages,Caches,Preferences}` plus `~/Library/Caches/lemma-desktop`
  (the app's web storage, its signed-in session included, for release,
  candidate and QA bundle ids alike). The denials come after every allow, so a
  root or grant that contains one still cannot reach it. A credential path
  that is a **symbolic link** -- or a `work.lemma.*` entry that is one -- is
  denied where it really points too (`RESOLVED_n`, every one, resolved by the
  host when the exec-server starts), because the kernel matches the resolved
  path.
- **Lemma's own CLI.** A host pack ships the `lemma` CLI of its release,
  `backend/bin/lemma` beside the pack's own Python, under Lemma's data folder
  (`~/Library/Application Support/Lemma/runtime/releases/…`), which is denied
  above. The backend names that folder in `workspace.open` (`lemma_cli`, from
  `WORKSPACE_HOST_CLI_ROOT`, which the host pack sets), and the host decides
  whether to take it (`seatbelt::lemma_cli_root`): a folder holding
  `bin/lemma`, not the home folder or anything containing it, and not inside
  any path denied above except the host packs' own
  (`Library/Application Support/Lemma/runtime`) and the CLIs the Agent Host
  downloads for itself (`Library/Application Support/Lemma/agent-host/cli`,
  see [Agent Host](agent-host.md)) -- so a pairing secret or the
  app's vault is never made readable by naming it. A folder it takes is
  `LEMMA_CLI`, readable and not writable (nothing a command writes may be run
  later by another conversation's `lemma`), and its `bin/` goes first on the
  exec-server's `PATH`, so a command's `lemma` is this release's rather than
  whatever the owner installed, if anything. The launcher finds its Python
  from `$0`, never `cd ..`: under the profile the pack's parents are denied,
  and `cd` through them fails.
- **The workspace toolchain.** The VM's image carries Python with NumPy,
  pandas, matplotlib, openpyxl, Pillow, ipykernel and the rest
  (`sandbox-images/templates/workspace-python`), and Node packages --
  liteparse's `lit`, readability, jsdom, turndown, pnpm
  (`templates/workspace-node`). A macOS host pack ships the same locked sets
  under the CLI root, `backend/tools/` (`install_host_tools` in
  `scripts/build_local_host_pack.py`), so it is readable exactly where `lemma`
  is and nothing is installed on the Mac: `tools/python` (the image's closure,
  installed `--target`), `tools/node` (the pack's Node and a hoisted
  `node_modules`, the browser excluded -- it is its own piece), and launchers.
  `tools/bin` -- `python3`, `python`, `pip`, `pip3`, `lit`, `pnpm` -- goes on
  `PATH` right after `bin/`; `tools/fallback-bin/node` goes last, so an owner's
  own Node, the version their projects pin, wins. The Python launcher runs the
  pack's interpreter with `tools/python` and the CLI's packages on
  `PYTHONPATH` (a venv names its base by absolute path, and the pack is
  unpacked wherever the app keeps it). `NODE_PATH` names the toolchain's
  `node_modules`, so a script run by any `node` can `require` readability.
- **What is deliberately readable:** the login keychain file
  (`~/Library/Keychains/login.keychain-db`) and `~/.config/gh`. `gh` and git's
  osxkeychain helper open the keychain file in-process to find their item and
  securityd then decides whether to release the secret; with it denied, `gh
  auth token` answers "no oauth token found". Without `hosts.yml`, `gh` refuses
  to start at all. So a command can obtain what those tools can use -- `gh auth
  token` prints the GitHub token, and `/usr/bin/security` reads any item whose
  access list admits it. That is the cost of `gh pr create` working as the
  user; the file is encrypted with the login password, and the rest of
  `~/Library/Keychains` stays denied.
- **Writes:** the root, granted folders, `TMP`, `USER_TMP` and `CACHE`, and
  nothing else. Also `/dev/null`, `/dev/tty*` and `/dev/ptmx`.
  - `TMP` is this exec-server's own `$TMPDIR`, `CACHE/tmp/<workspace>`.
  - `USER_TMP` is the user's per-user temporary folder
    (`/private/var/folders/…/T`). It cannot be moved: macOS's `mktemp` and the
    system frameworks take it from `confstr`, not from `$TMPDIR`. The rest of
    `/private/var/folders` and all of `/private/tmp` are read-only.
  - `CACHE` is `~/Library/Caches/lemma-host-exec`. The package managers' own
    caches are **not** writable: `~/.npm` (npx runs code out of `_npx`),
    `~/Library/pnpm` (on `PATH`), `~/.cache`, `~/Library/Caches`, `~/.cargo`,
    `~/go`, `~/.gradle`, `~/.m2` and `~/.bun` all hold code the user's own
    terminal runs next. Instead the exec-server's environment sends every
    package manager to `CACHE` (`seatbelt::cache_environment`):
    `XDG_CACHE_HOME`, `npm_config_cache`, `npm_config_store_dir`,
    `npm_config_devdir`, `YARN_CACHE_FOLDER`, `BUN_INSTALL_CACHE_DIR`,
    `COREPACK_HOME`, `DENO_DIR`, `PIP_CACHE_DIR`, `UV_CACHE_DIR`,
    `POETRY_CACHE_DIR`, `CARGO_HOME`, `GOMODCACHE`, `GOCACHE`,
    `GRADLE_USER_HOME`, `CLANG_MODULE_CACHE_PATH`, `PYTHONUSERBASE` (where
    `pip install` lands, the pack being read-only) and `MPLCONFIGDIR`
    (matplotlib's font cache). It is outside every root
    so a bound project does not fill up with caches. Maven's
    `~/.m2/repository` has no environment variable and is not redirected, so
    Maven downloads fail on the host.
- **Kept as they are, in the root and every grant:** `.git/hooks`, `.claude`,
  `.codex`, `.gemini`, `.opencode`, `.cursor`, `opencode.json`, `.mcp.json`,
  `.envrc`, `.vscode` and `.idea` -- git's hooks, the coding agents' settings
  (their hooks and MCP servers; the Agent Host starts those agents
  unconfined), direnv, and editor tasks all run without being asked
  (`seatbelt::KEPT_FOLDERS`, `KEPT_FILES`). And every repository that
  **already existed** when the exec-server started, at any depth up to six
  folders down the root or a grant -- a bound folder of projects, a
  submodule -- keeps its `.git` entry, `.git/config` (where `core.fsmonitor`
  or `core.hooksPath` names a program the user's shell prompt runs on every
  `cd`), its hooks, and the config and hooks of its submodules under
  `.git/modules` (`KEEP_REPOSITORIES`, one regular expression; at most 128
  repositories and 20,000 folders looked at, the root's and each grant's own
  repository first, past which the rest are not kept and a warning says so;
  every folder from the root or grant down to each, the repository's own
  included, cannot be renamed or removed (`KEEP_REPOSITORY_ENTRIES`), which
  would carry its `.git` out from under the rule; a repository whose path is
  not UTF-8 cannot be named in a regular expression, so the exec-server
  refuses to start; links are not followed, nor are
  `node_modules`, `.venv`, `venv`, `target`, `__pycache__` and `.cache`).
  Commits, branches and pushes still work; `git push -u` pushes but cannot
  record the upstream. A repository a command creates or clones is its own:
  `git init` and `git clone` may write its config, and make no hooks, because
  `GIT_TEMPLATE_DIR` is an empty folder under `CACHE`. Project files
  themselves -- `package.json` scripts, a `Makefile` -- are the work, and are
  the user's to review before running.
- **The root's and each grant's own entry** can be neither removed nor
  created (`file-write-unlink`, `file-write-create` on the literal path), so
  a command cannot put a link to the home folder where its root was for the
  next workspace to open in. Everything inside them stays writable. The relay
  backs this up when it opens a workspace: a default root is made one real
  folder at a time and refused (`permission_denied`) if any folder in its
  path is a link (`conversation_directory::make_beneath`), and goes through
  the same admissibility check as any other root.
- **On the root base** (`machine: true`, §5), every folder is one an Agent
  Host run may start in unconfined, so the coding agents' settings above and
  every `.git`, its config and hooks are kept **at any depth** under it
  (`KEEP_ANY_DEPTH`), and the Agent Host's own clones, `~/lemma/repos`, which
  it fetches in with the person's own git and makes each conversation's
  worktree from -- a branch rewritten there would be checked out, agent
  settings and all, for the next run -- are read-only (`HOST_CLONES`). So a
  repository cannot be made or cloned there, and a commit in a worktree fails
  (its objects and refs are the clone's); files in conversations' folders
  and worktrees are still the person's to edit.
- **Network:** open, outbound and loopback, for TCP and UDP. `npm install` and
  `npm run dev` need both. **Unix-domain sockets are refused** -- each one is a
  service acting for the user outside the sandbox: the Docker daemon,
  ssh-agent, a password manager's agent, tmux. The one exception is
  `/private/var/run/mDNSResponder`, through which every `getaddrinfo` goes.
  Listening is not limited to loopback: a dev server bound to `0.0.0.0` is
  reachable from the local network, as it would be from the user's terminal.
  One loopback port is closed: the agent's browser's own debugging port
  (`BROWSER_CHROME_PORT`), which a command may neither connect to nor bind,
  so it drives the browser only through the gate ([§10](#10-the-agents-browser-on-the-mac)).
  It is denied as `*:<port>`, every host: Seatbelt's `localhost` covers
  `127.0.0.1`, `::1`, `0.0.0.0` and `::ffff:127.0.0.1` but not
  `::ffff:0.0.0.0`, which the kernel delivers to a listener on `127.0.0.1`.
- **Processes:** fork and exec are allowed. Children inherit the profile and
  cannot drop it. Setuid programs (`ps`, `sudo`) cannot run under any
  sandbox profile. **Not closed by the profile:** a command can read another
  of the user's processes' command line and initial environment with
  `sysctl(KERN_PROCARGS2)` -- measured on macOS 27 against a non-platform
  binary, with `sysctl-read` narrowed to a named list and every
  `process-info` allowance removed, so no Seatbelt rule gates it (platform
  binaries' environments are withheld by the kernel itself). Whatever runs as
  the user with a secret in its environment at exec -- locald hands the
  backend `DATABASE_URL` and the rest that way -- is readable from a host
  command; keeping secrets out of the environment at exec is the fix, and is
  locald's to make.
- **Environment:** a snapshot of the user's login shell (`$SHELL -lic env`,
  taken once, cached, refreshed from Settings). `LEMMA_*`, `AGENT_HOST_*`,
  `AWS_*`, `OP_SESSION_*`, anything ending `_TOKEN`, `_SECRET`, `_KEY`,
  `_PASSWORD`, `_PASSWD`, `_PAT` or `_CREDENTIALS`, and `SSH_AUTH_SOCK`,
  `GPG_AGENT_INFO` and `PGPASSWORD` are removed. `PATH` is kept whole, so
  Homebrew, nvm and asdf tools resolve as they do in the user's terminal.
  `HOME` is the user's, `TMPDIR` is `TMP`, and the cache variables above point
  into `CACHE`. `PATH` has Lemma's CLI first when the workspace has one
  (above). Each command's own environment then adds the run's Lemma identity:
  the same delegated session a VM command gets (`LEMMA_TOKEN`, `LEMMA_USER_ID`,
  `LEMMA_POD_ID`, `LEMMA_ORG_ID`, and `LEMMA_CONVERSATION_ID`, which the CLI's
  conversation commands default to), with the addresses this Mac reaches the
  backend at -- `LEMMA_BASE_URL`, `LEMMA_AUTH_URL` and `LEMMA_HOST_ORIGIN` from
  the CLI's settings -- rather than the sandbox's `host.lemma.internal`, which
  only the VM's containers resolve (`workspace/services/host_environment.py`).
  `LEMMA_WORKSPACE_URL` is left out: it addresses the VM's runtime.

The profile is data and is tested as data: `desktop/agent-host/tests/seatbelt.rs`
runs on a macOS runner and proves the denials and the allowances with real
processes (§8).

## 7. The rest of the run

- **Agent Host runs** (Claude Code, Codex, …) already execute on the host with
  their own tools. When host execution is on, Lemma stops offering them its
  `exec_command` and file tools. Two tools that do the same thing in the same
  folder only confuse the model. Browser, pod, connector, `ask_user`,
  `display_resource` and the rest stay. This applies only to a run its user
  started in the app, by the §2 rule (`triggered_by_run_user`): the agent's
  own shell asks a person before each command, and a workflow, schedule or
  channel run has nobody there to answer, so it keeps Lemma's command tools,
  which run without asking, and the VM they run in. The run's own `lemma`
  CLI never asks either way: Claude Code is started with it allowed by its
  exact path and by the name its `PATH` resolves to it
  ([Agent Host](agent-host.md#what-a-coding-agent-loads)).
- **The prompt** tells the agent it is on the user's Mac, names the root, and
  says the browser is a headless Chrome on the same Mac, on a Lemma profile of
  its own. An in-process run's workspace guidance is the Mac's, not
  the VM's (`prompts/workspace_cli_host_execution.md` replaces the sections of
  `workspace_cli.md` that describe the VM): no persistent home to install
  into; the toolchain is the pack's (§6), with `execute_python` on the same
  interpreter, and `pip install` reaches these commands only. A skill
  loaded on such a run is told to use the tools the run has -- `exec_command`
  on the Mac and the `browser` tool, or on an Agent Host run its own shell and
  `lemma_browser` -- never `lemma_exec_command`, which it was not given
  (`skill_runtime_override`).
- **Screenshots** land in the run's folder on the Mac, by a relative path,
  where `view_image` reads them. Only where the browser is in the VM does one
  belong under `/home/user/`.

## 8. Tests

| Lane | What it proves |
|---|---|
| Rust unit (`make desktop-test`) | exec-server op handling, output ring and sequences, chunked write and digest, path policy including symlink escape, env scrubbing; Python sessions keeping their namespace, a retried operation answered once, a timeout killing the worker and starting fresh, a session's `cwd` held to the workspace; the toolchain on `PATH` and `NODE_PATH` (`src/host_exec/`); the browser gate's CDP rules, and the gate against a stand-in Chrome -- a refused command answered by the gate and never received, an allowed one received as sent, no compression offered, `/json/new?file:` and pipelined requests refused, a binary or oversized message closing the connection (`src/host_browser/`) |
| Rust, macOS only (`tests/seatbelt_browser.rs`) | under the real profile: Chrome's debugging port (`BROWSER_CHROME_PORT`) refused at `127.0.0.1`, `localhost`, `0.0.0.0`, `::1`, `::ffff:127.0.0.1` and `::ffff:0.0.0.0`, and not bindable on `127.0.0.1` or `0.0.0.0`, while another loopback port is reachable and bindable; no port denied without a browser |
| Rust, macOS only (`tests/seatbelt.rs`) | under the real profile, with a test-made `HOME`: a host pack's `bin/lemma` runs with `LEMMA_CLI` set and not without it, stays unwritable, and the pairing secrets beside the pack stay unreadable; through the relay, the `lemma` a command finds is the one `workspace.open` named; `cat ~/.ssh/x` denied, including through a symbolic link, `touch ~/x` denied; the app's WebKit and HTTPStorages data, `~/.git-credentials`, `~/.codex/auth.json`, shell history and `~/.lemma` unreadable, `~/.config/gh` readable; writes in the root, `CACHE` (through the package managers' environment variables) and both temporary folders allowed; `~/.npm/_npx`, `~/Library/pnpm`, `~/Library/Caches`, `~/.cache`, `~/.cargo/registry` and `/private/tmp` denied; in an existing repository `.git/hooks`, `.git/config` and `.git` itself kept, `.claude`, `.cursor`, `.mcp.json`, `.envrc` and `.vscode` kept, while commit and branch work; a repository nested in a grant, and its submodule's config, kept while a new one can be made or cloned beside it; `git init` of a fresh root works; the root itself can be neither removed nor moved, and a default root replaced by a link to the home folder is never the next root; on the root base, a conversation's `.claude`, `.mcp.json`, a worktree's `.codex` and `.git` and the Agent Host's clones kept while their files stay editable; a CLI root holding `~/Library` refused; a Unix-domain socket connect refused while names still resolve; grants; `curl` to loopback; and the real exec-server binary under `sandbox-exec`, driven through the relay |
| Link tests (`src/link/tests.rs`) | `op` → relay → exec-server → `op_ok` across a real WebSocket, disabled host, no handler, unopened workspace, exec-server restart, a crashed exec-server's commands killed by the relay, root-hint admissibility, a folder under `~/lemma` given only to the workspace that owns it, a conversation re-opening in the folder it remembers (and a folder the owner binds later winning), a waiting read not blocking other ops |
| Backend unit | provider maps every op and every failure kind, the Python ops (the pack's interpreter named, output and timeout bounded, no pack → the `exec_command` sentence) and port reach at `127.0.0.1`; selection truth table (paired user, user with no host, another user's own host, steered, inbound, host offline, toggle off, cloud); tool filtering for Agent Host runs |
| Bulk bytes (`src/link/tests.rs`, `transfer.rs`, `runtime/event_payloads.rs`; backend `test_agent_host_transfers.py`, `test_agent_host_transfers_e2e.py`) | a 1 MiB chunk written and read through transfers with no frame near the ceiling, digest and size refusals, `max_bytes` bounding output reads; event batches bounded by bytes, images uploaded as blobs and named, oversized events cut; the routes' refusals (no or unknown secret, another host, used, expired, too large, wrong digest, a run the host does not hold); a host without `transfers` served inline by its link session |
| Backend e2e | the real `lemma-agent-host` binary on the link runs `exec_command` for the paired user's run on the host; `lemma me get` in a host command runs the CLI the backend named -- built by the host pack's own step -- and answers as the paired user, with the run's `LEMMA_CONVERSATION_ID`; and a run of a user with no host lands in the VM; after the binary restarts, the next command re-opens the workspace in the same folder with nothing about the folder stored by Lemma. Over the link: a `control` without `host_execution` keeps the stored report; a host sandbox follows the conversation's latest host run |

## 9. The backend half

Where each part of the above lives in `lemma-backend`, and the choices the
contract left to it.

- **Selection** (§2) is `agent/services/host_execution_selection.py`, called
  once from `build_run_context`. "Triggering human" is read from how the run
  started, the run's `trigger`: a person in Lemma's own app qualifies
  (`MESSAGE`, `FOLLOW_UP`, `RETRY`, `RESUME`). A continuation (`WAKE`,
  `DELEGATION_RESULT`) qualifies only through the run it continues: the
  conversation's earlier runs are walked back past other continuations
  (`run_execution_record.earlier_run_triggers`), and the first that is not
  one has to be one of those person triggers. `REPLIES` -- a teammate's reply
  -- never qualifies. A conversation whose `origin` is not `CHAT`, `PROJECT`
  or `CALL`, or that a surface has bound (`surface_platform`), was not opened
  in the app (`opened_in_app`), so no run in it qualifies: that covers
  workflows, schedules, surfaces, notifications and sub-agents, and a channel
  sender resolved to the paired user too, because that identity is the
  platform's assertion, not the user's session. A Mac that cannot open the workspace at selection time gives
  the run the VM; nothing has run yet, so nothing moves.
- **Where the choice is recorded.** A host sandbox's id is a UUIDv8 tagged
  `lmhost`, derived from the conversation (`workspace/domain/host_execution.py`),
  and its instance rows record provider `agent_host`. `HostRoutingProvider`
  sends a call to the host provider only for such an id, so a host sandbox can
  never reach the VM and nothing else can reach the host. The user's VM
  workspace keeps its own id; the browser stays there. **No table records
  which host or folder**: both are derived per operation (next items).
- **Which host an op goes to** (`workspace/services/host_workspace.py`,
  `SqlHostTargets.target`). A run's ops go to the host in **that run's own**
  `execution` record: selection stamps the chosen `host_id` on the run's
  `HostWorkspace`, and the host session pins every client call to it
  (`RunPinnedClient`, `run_pinned_host`), so two runs of one conversation that
  chose different Macs never borrow each other's. Whatever that host's state
  now, a run never moves: offline is `host_offline`, never another Mac and
  never the VM. Only an op with no calling run (a close, a sweep) falls back
  to the conversation: the sandbox row's slug (`host-<conversation hex>`)
  names the conversation and its owner the user, and the op goes to the host
  in the `execution` record of the conversation's most recent run that chose
  the host (`host_for_host_sandbox`). A conversation no run has
  chosen the host in yet falls to the user's usable host, and with none of
  those the op is `host_offline` without being sent. Selection picks among
  the user's online hosts with host execution on and available
  (`host_execution_host_id`): the conversation's last host if it is one of
  them, else the most recently seen.
- **`workspace.open`** is sent by selection, to the host it chose, with
  `conversation_id`, `root_hint` (the folder an Agent Host run in the
  conversation last reported, else null), `date` and `slug` from the
  conversation's own `c/<date>/<slug>` directory, and no grants. A re-open --
  the host answered `workspace_not_open` -- sends the same inputs read again
  from the conversation, with the root the run recorded as the hint; the Mac's
  own memory (§5) is what makes it land in the same folder. `create` opens
  nothing.
- **Routing** (§3). The notice is `{type: "op", op_id, reply, workspace,
  method, params, deadline_ms}` on the host's notice channel. The link session
  first claims it (`SET NX` on the op id, so two links open across a reconnect
  cannot both forward it), then publishes `{type: "picked_up"}` and, once the
  host answers, `{type: "result", result}` or `{type: "result", error: {code,
  message, retryable, kind}}` on the reply channel.
- **Capabilities.** `host_execution` from `hello` and every `control` is kept
  under the `host_execution` key of the host row's `capacity` (the wire is
  unchanged: it is still its own field on both frames). A `control` without it
  keeps the stored report, and a report never replaces the run slots
  (`repository._stored_capacity`).
- **Failures.** `detail.kind` maps as in
  [provider adapters §8.3](sandbox/provider-adapters.md#83-failures);
  `host_offline` -- nothing picked the op up -- reaches the agent as "This Mac
  is not connected, so the command did not run".
- **Agent Host runs** (§7) their user started have Lemma's `WORKSPACE_CLI`
  toolset withheld
  (`RunToolAssembler.assemble(host_execution="native")`), and their runtime
  prompt swaps its Runtime and Browser sections for
  `prompts/agent_host_host_execution.md`. Whether they do is decided once,
  when the run's context is first built, for the host the run's harness is on
  -- not for whichever of the person's Macs has host execution -- and written
  on the run (`host_native_commands` in the run's `agent_host_run_records`
  row). Every relayed tool call reads it back, so a toggle mid-run
  cannot change the toolset under the prompt the run was given.
- **The browser.** Such a run used to drive the VM browser with
  `agent-browser` through `lemma_exec_command`, and an in-process host run's
  `exec_command` now runs on the Mac, where `agent-browser` does not exist. Both
  are given the `browser` tool instead (`tools/browser/vm_browser.py`), offered
  only when the agent has the workspace CLI: one `agent-browser` invocation per
  call where the browser is (§10) -- the run's host workspace, or for a
  coding-agent run the conversation's, opened on demand; or the user's VM
  workspace -- with `exec_command`'s session and output shaping. The arguments
  are split and re-quoted, so nothing but `agent-browser` runs through it. On a
  host run `view_image` reads a path under `/home/user/` from the VM and any
  other path from the Mac.
- **Recorded on the run.** The choice -- `{"target": "vm"}` or `{"target":
  "host", "host_id", "sandbox_id", "root"}` -- is written as `execution` in the run's
  `agent_host_run_records` row the first time its context is built. A reclaimed run reads it back
  instead of selecting again, and an approved tool executed after a pause uses
  the paused run's record, so neither can land in the VM when the run was on
  the host. A recorded host whose Mac is offline fails the op with
  `host_offline`.
- **`grants`** are always empty: the backend has no notion of folders a user
  granted. The folder chip's binding lives in the desktop shell, which the
  host reads from `conversation_id` itself.

## 10. The agent's browser on the Mac

The browser tool, `web_fetch`'s render and browser sign-in need no VM. The
Agent Host runs **Chrome for Testing**, headless, on the Mac; every path that
reaches "the browser" asks one seam, `host_browser_for`
(`workspace/services/host_browser/placement.py`), and `WORKSPACE_BROWSER_IN_LINUX_SANDBOX`
puts all of them back on the VM browser at once. locald sets it whenever it
boots the Linux sandbox VM, so the browser stays beside the sandbox the agent's
commands run in. Only this machine's own Agent Host counts
(`DESKTOP_AGENT_HOST_CONFIG_PATH`): the backend reaches Chrome on its own
loopback, so another of the person's Macs, however recently seen, is never the
answer, and the live view and the browser tool agree on the Mac.

- **Install.** The pinned Chrome (`resources/chrome-for-testing.lock.json`,
  about 200 MB) and the pinned `agent-browser` (`resources/agent-browser.lock.json`,
  12 MB, the version the VM image installs) are downloaded on first use into
  the Agent Host's data folder, checked against size and SHA-256 before
  anything runs, and renamed into place whole (`host_browser/install.rs`). The
  download starts in the background as soon as host execution is on.
  Downloaded rather than bundled: Chrome alone would double the installer.
- **Launch.** Chrome runs **outside** the exec-server's Seatbelt -- its own
  sandbox cannot nest inside `sandbox-exec` -- on its own profile,
  `<data>/browser/profile`, never the person's Chrome profile, so a sign-in
  survives a restart. It is stopped gracefully (SIGTERM, then
  `Browser.close` for one it adopted) so the profile is written out, within
  3 seconds, and while the host's runs wind down rather than after them:
  Chrome is in a process group of its own, which locald's kill of the host's
  group five seconds after asking it to stop does not reach.
- **The gate.** A loopback port in front of Chrome's debugging port, stable
  for the life of the Agent Host. The first connection starts Chrome; ten
  minutes with no connection stops it. The port is reported in `hello` as
  `capacity.host_execution.browser` (`HostBrowserCapability`). Every client
  goes through it -- the backend too -- and it reads what passes (below).
- **Commands.** Each exec-server's environment points `agent-browser` at the
  gate (`AGENT_BROWSER_CDP`) and at a per-workspace socket folder under the
  owner's temporary folder (`AGENT_BROWSER_SOCKET_DIR`, short enough for a
  104-byte socket path). The profile lets a command connect a Unix socket only
  there (`BROWSER_SOCKETS`), and read -- not write -- the downloaded
  `agent-browser`, which goes on `PATH` after Lemma's CLI (`BROWSER_COMMANDS`).
- **`web_fetch`.** The backend, on the same Mac, renders a page in a
  background tab of its own over CDP (`host_browser/capture.py`), reduces the
  HTML with the http path's extractor and writes the files into the run's
  workspace. No shell script, Node or capture lock on the Mac. The tab holds
  every document request, redirects included (`Fetch` at the request stage),
  until it passes `web_fetch`'s own outbound policy (`assert_safe_url`), so a
  public page cannot redirect the render to the Mac's own services.
- **The live view.** No X server: an RFB server in the API process
  (`host_browser/rfb.py`) fed by `Page.startScreencast` JPEG frames, each sent
  as one Tight-JPEG rectangle the size of the frame, so the existing noVNC
  pane shows it unchanged and a click lands where it was aimed. Input is
  mapped to `Input.*`; a paste is typed with `Input.insertText`; a watcher's
  input is dropped. WebRTC is refused with `CLOSE_USE_VNC`, which the pane
  already answers by falling back to VNC.
- **Which page.** The pane, the toolbar, the window size and a sign-in's
  session all act on the page Chrome shows (`cdp.front_page`): the one whose
  `document.visibilityState` is `visible`. Headless Chrome shows one page per
  window, and `agent-browser`'s tab switch (`Page.bringToFront`), a new
  foreground tab and `/json/activate` each show theirs. `/json/list`'s order
  is not that: it puts the page created or activated last first, a
  background tab included, and a hidden page sends no screencast frames.
  `web_fetch`'s render tab is claimed while it is open and never chosen. The
  pane keeps its page while that page is shown or cannot answer (a dialog is
  open on it), checks every second, and brings a hidden page forward before
  watching it when no page is shown.
- **Sign-in.** `HostBrowserRelay` answers the calls the VM's relay answers
  (cookies, sign-in marks, toolbar commands, window size) over CDP; the
  sign-in marks are kept beside the profile.

**Chrome is outside the Seatbelt, so the gate filters CDP.** A command
inside the sandbox drives an unconfined Chrome, and CDP can open `file://`
pages, save downloads anywhere and hand local files to a page -- each a way
to reach files the profile denies. Two pieces close that:

- **The gate is the only way in.** When the gate starts, the Agent Host
  reserves a second loopback port and starts Chrome with
  `--remote-debugging-port=<it>` every time, for the life of the process
  (`host_browser/chrome.rs`, which records it in the profile as
  `LemmaDebuggingPort` so the next process finds a Chrome left running and
  closes it if it is on another port). Each exec-server's profile denies
  `network-outbound` to `*:<port>` and `network-bind` on `*:<port>`
  (`BROWSER_CHROME_PORT`), so a command can neither reach Chrome directly nor
  take the port first and stand in for it; every other loopback port stays
  open. Both ports are recorded in `<data>/browser/ports.json`, for the
  backend on the same Mac -- which refuses them to a pod's functions and to
  previews and port reach (`providers/lemma_listeners.py`) -- and the next
  host process takes the same two again while they are free, so that record
  stays true across restarts. If the port is taken when Chrome starts, the start fails with that
  reason rather than moving Chrome to a port the sandbox does not deny.
- **The gate reads CDP** (`host_browser/gate.rs`, `host_browser/cdp_filter.rs`).
  Over HTTP it serves only `/json`, `/json/list`, `/json/version`,
  `/json/protocol`, `/json/activate/*`, `/json/close/*` and `/json/new` for an
  `http(s)` URL or `about:blank` (Chrome percent-decodes the query; so does the
  check), one request at a time so a pipelined request is judged too;
  anything else is `403`. A WebSocket upgrade on `/devtools/browser/*` or
  `/devtools/page/*` is forwarded without `Sec-WebSocket-Extensions`, and from
  then on the gate is a WebSocket endpoint on both sides: each client message
  is reassembled (up to 16 MiB), parsed, judged and re-serialised before it
  goes to Chrome, so Chrome reads exactly what was judged; Chrome's messages
  pass back unread. A refused command is answered by the gate with
  `{"id", "sessionId", "error": {"code": -32000, "message": "Refused by
  Lemma: …"}}` and never reaches Chrome; a binary or unparseable message
  closes the connection (`1008`). Refused, by exact method name:
  `Page.navigate` and `Target.createTarget` to anything but `http(s)` or
  `about:blank`; `Fetch.continueRequest` and
  `Network.continueInterceptedRequest` rewriting a request to anything but
  `http(s)`; `Browser.setDownloadBehavior` and `Page.setDownloadBehavior`
  other than `deny`/`default`, or with a `downloadPath`;
  `DOM.setFileInputFiles`; `Page.handleFileChooser`; `Input.dispatchDragEvent`
  carrying `data.files`; `Network.loadNetworkResource`;
  `Target.exposeDevToolsProtocol` (a CDP binding inside a page, past the
  gate); `Extensions.loadUnpacked`; `PWA.install`; `PWA.launchFilesInApp`. A
  message inside `Target.sendMessageToTarget` is judged by the same rules.
  What the backend sends -- `Target.*` on `about:blank` and `http(s)` origins,
  `Runtime.evaluate`, `Page.*` navigation, history, screencast, PDF and
  screenshots, `Input.*`, `Fetch.enable`/`continueRequest`/`failRequest`,
  `Browser.*WindowBounds` -- passes. `agent-browser`'s `upload` and
  `download` do not: they are the file handoffs refused above.

