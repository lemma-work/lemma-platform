# Agent Host in the desktop app

How the Agent Host is supervised, controlled, and reported from Lemma Desktop.
For the sidecar's own architecture — the ACP bridge, adapters, journal, and the
device half of the API — see [`desktop/agent-host/README.md`](../../desktop/agent-host/README.md).

## What it is for

The Agent Host lets a Lemma workspace run coding agents that live on a user's
own machine: Claude Code, Codex, OpenCode, Cursor. Those agents hold the user's
own credentials and see the user's own files, so they cannot move into the
cloud. The machine reaches Lemma over one outbound WebSocket (see
[The link](#the-link)) and needs no inbound port.

This was originally a CLI feature. The desktop app is now the primary way to
use it, and the CLI is the headless path.

## Who supervises it

**locald, in both connection modes.** It already owns process supervision —
own process group so stopping also stops every ACP adapter, restart backoff,
log rotation — and duplicating that in the shell would risk two `serve`
processes linked to the same backend and claiming the same runs.

| Mode | How locald starts | What it manages |
|---|---|---|
| Local | `ensure_locald`, as today | The whole local stack, plus the Agent Host |
| Hosted | `ensure_locald_without_host_pack` | The Agent Host only |

A hosted workspace has no local stack, so the shell never brought locald up for
it, and a cloud user therefore had no Agent Host at all. The hosted path starts
the same daemon but downloads no runtime artifacts and matches no host-pack
release — with no host pack, locald does nothing but hold its socket and
supervise the sidecar. It is started at launch only when this machine is already
paired and switched on, and otherwise lazily when the workspace page asks, so a
cloud user who never touches the feature never gets a daemon.

## Lifetime

**The Agent Host runs while Lemma is open.** Lemma lives in the tray and can
start at login, so this covers ordinary use with one rule the UI can state
plainly. There is no OS service install at all: Desktop compiles and supervises
the only copy of the sidecar, which is what retired the separate CLI-managed
install and its per-user launchd/systemd/schtasks job. A machine that cannot run
Desktop cannot run an Agent Host.

Full quit stops it through the `desktop.release` handshake — the same hook that
closes an open LAN or public tunnel, because the daemon deliberately outlives
the app and cannot infer either from its own shutdown.

That is the entire lifecycle the user has. **There is no off switch**, and
running is therefore not a preference anyone has to hold: it is a consequence of
the app being open, the way an open window is.

## Connecting is automatic

This computer pairs itself, once per workspace per page load, from
`lemma-frontend/src/desktop/auto-connect.ts`, which is mounted once in the
authenticated shell (`DesktopNotices` in `src/shell/shell.tsx`). The user is never asked to connect and cannot disconnect
the machine they are sitting at — those buttons are gone, along with the
`localStorage` flag that used to referee between them.

The attempt guard is module-level and keyed by workspace origin, not a `useRef`.
Two components on one page call the hook — the shell and the "This Mac" card
on the Models page — and a per-mount guard let both of them mint a pairing code, so one
machine arrived in the workspace twice and the first of the two was orphaned
offline.

The reasoning is worth keeping, because the surface reads as under-built without
it:

- **Connecting was consent that was already implied.** You are signed in, on
  this machine, in an app that supervises the sidecar itself. Pressing a button
  to agree to what you already arranged is ceremony, and it read as *broken* —
  pairing takes a moment and the harness scan takes longer, so pressing it
  looked like nothing, then nothing, then "no agents found".
- **Disconnecting this computer could not be honest.** The next authenticated
  page pairs it straight back, so the button only worked while a flag remembered
  you meant it — and that flag was a sixth state plane, kept per-origin, that
  nothing else in the system could see. Turning the host *off* set the same flag,
  collapsing "pause this laptop" and "never auto-pair me" into one bit.
- **The only real "no" is removing a machine**, and that has a durable home:
  `agent.host.revoke` sets `revoked_at`, ends the runs and commands the host
  held, closes any open link, and the link refuses the host from then on. The
  revoked row is a tombstone for that person and installation: a `pair` for
  it is refused ("This computer was removed from this account…") unless the
  frame carries `reenable: true`, which the app sends only when the person
  presses the card's "Connect again" / "Try again" — never from the automatic
  connection. So removing this computer from another screen sticks against the
  next page load, and turning it back on is a click. The Remove control is
  still hidden on this computer's own card.

Hosted workspaces connect the same way. The gate used to be
`isLocalDeployment()`, which left the cloud user — the one whose laptop and
workspace are genuinely in different places — as the only person still pressing
buttons.

### What pairing does and does not grant

This is what makes an automatic connection safe to have, and it is a property of
the backend rather than of the UI, so it is worth stating where it can be
checked.

**A paired computer belongs to the person who paired it.** `AgentHostModel`
carries a `user_id` and no organization at all. `GET /me/runtime/agent-hosts` is
`/me`-scoped, so nobody else in the workspace can even list the machine.

**Pairing alone dispatches nothing.** A workspace reaches an agent only through a
runtime profile, and `AgentRuntimeProfileService.require_ready_harness` resolves
the host through `get_for_user(host_id, user_id)` — so only the owner can bind
one. Creating that profile is the deliberate act, it defaults to
`RuntimeProfileScope.PERSONAL`, and deleting it is the undo.

So the consent boundary is the profile, not the pairing. Which is why there is
no connect/disconnect: it would be ceremony in front of a step that grants
nothing, standing in for a decision that is made one screen later.

**"Paired" means paired to the workspace on screen, for the person signed
in**, judged from this machine's own `targets`: by origin, by the target's
`user_id` (which the status reports per target), and never a target the host
turned off. Two people who sign in to the app on one Mac are two people, and
the second is paired as themselves rather than inheriting the first one's
pairing. The app also tells the host who is signed in (`agent_host_session`,
locald `agent-host.session`, the hidden CLI `session --url --user`): the
pairings to that Lemma of anybody else are paused (`session_paused` on the
target) — they take no new runs and run no host commands — until their person
signs in again, and signing out pauses them all. The workspace URL the shell
pairs with or reports on is the shell's own, never the page's: in local mode
this installation's loopback API, in hosted mode only the hosted site or its
subdomains over HTTPS (`agent_host_workspace_url` in `desktop/src/agent_host_ui.rs`).
The pairing code reaches the host on stdin (`connect --pairing-code-stdin`),
not on an argument list any process on the Mac can read. Not the backend's host list: the host learns about a
revocation by being *refused*, and it drops the target itself when Lemma refuses
it repeatedly — so the target stops existing and the ordinary "not paired here"
path re-pairs. Repeatedly, because `AGENT_HOST_REVOKED_OR_MISSING` is also what a
host pointed at the wrong backend gets, and one refusal is not enough to destroy
a pairing over.

The one thing that cannot be made silent is macOS's file-access prompt, raised
by an adapter's own binary the first time it probes. Connecting early at least
puts it in front of someone who is still in setup.

Failure is reported rather than hidden. A pairing that cannot complete says so on
the card, with a Try again that clears the attempt guard — the guard exists so a
machine that cannot pair does not mint pairing codes in a loop, not to refuse
someone who asked.

## The three status planes

These do not always agree, and the difference is the whole point. They are an
internal distinction: the UI ranks them into a single reported state.

| Plane | Source | Answers |
|---|---|---|
| Process | locald's supervisor | Is the sidecar installed, and is it alive? |
| Connection | the host's own journal, via the sidecar's `status --json` | Is it paired, is it reaching the workspace, what work does it hold? |
| Cloud | `GET /me/runtime/agent-hosts` | Did the backend hear a heartbeat in the last 90s, and what harnesses were published? |

**The UI reports reachability, not liveness.** A running host that is unpaired,
or whose connection is down, is a live process that will never pick up a run;
reporting it as simply "on" is a lie the user discovers only when nothing
happens. So both the tray and the "This computer" card rank the planes. The card
ranks them, in `describeThisComputer` (`lemma-frontend/src/desktop/this-computer.ts`):

not available → connecting → starting → connected → unreachable → reconnecting

with "couldn't connect" displacing *connecting*, and the tray adds "not starting"
for a sidecar whose spawn failed. Connecting comes before starting because the
card asks the more specific question first: a machine with no pairing for *this*
workspace is not connected to it whatever the process is doing.

Every one of those is a report, never a prompt. "Off" used to sit in that
ranking and was the only rung that needed a user to act; with the switch gone,
"installed but not running" and "running but not paired here" are both stages of
a connection on its way up, and they say so.

**A stage a thing cannot leave is a failure wearing its clothes.** Three of these
were introduced without one — an adapter whose install failed still said
"Setting up", a sidecar that could not spawn still said "starting", a pairing
that threw still said "Connecting" — and each was indistinguishable from progress
for as long as the app stayed open. Every optimistic state on this surface owes
the reader a way to stop being optimistic.

So the two stages on the way up have an end. *Starting* becomes **Not
running**, with **Restart** (`agent_host_start`, which also forgives the
crashes that made the supervisor stop trying), after 30 seconds.
*Connecting* becomes **Not connected**, with **Connect again**, after 30
seconds: the automatic connection is one attempt per page, so a pairing the
host dropped mid-session is otherwise never retried. "Connect again" is a
person's click, so it sends `reenable`. A pairing the workspace refused as too
old (close 4426, "this Lemma needs a newer Agent Host") reads **Update
needed**, with **Check for updates**, as does a build with no sidecar at all.
The card never shows the shell's or the sidecar's error text; that is what
**Open log** is for.

A coding agent that needs signing in or updating on *this* computer names the
command to type and offers **Check again**, which is `agent_host_refresh`: the
host re-probes and republishes now instead of on its own 15-minute cycle.
Settings → This Mac → Coding agents lists what was found, with each agent's
release and its update command.

A run is refused before it is queued, with a sentence naming the agent, the
computer and the fix (`domain/agent_host_readiness.py`), when the computer has
not been heard from within 90 seconds, when the agent's last report is past
its `stale_after`, or when that report is anything but READY -- for a
signed-out agent, its own sign-in command and **Check again**. Each publish
carries every agent the host's manifest knows, so an agent missing from one is
gone from that computer and is marked DISABLED.

locald merges the process and connection planes into `agent-host.status` and the
`agent_host` key of `control.snapshot`, caching the journal read for two seconds
so a polling page cannot fork the sidecar on every tick.

`targets[].host_id` is the join key between the local planes and the cloud one:
it is the same id `/me/runtime/agent-hosts` returns. That is how the workspace
page recognises which paired computer is the one you are sitting at, without a
new endpoint.

## Surfaces

| Surface | Scope | Purpose |
|---|---|---|
| Workspace → Settings → Models | local, hosted, and plain browser | The canonical surface. "This Mac"/"This PC" card (`lemma-frontend/src/desktop/this-computer-card.tsx`) in the desktop app; cloud-only view and "Get the app" elsewhere |
| Workspace → Settings → This Mac → Coding agents | local, in the app's own window | The same card, the agents it found with their releases and update commands, and "Run commands on this Mac" (off-limits until this computer's own pairing exists) |
| Tray | desktop | Glanceable state and the log, without opening a window |
| Local settings → This computer | desktop | Status row in the card's words, Restart, log, and a button that opens Coding agents (Models, in a hosted workspace) — recovery when the workspace itself will not load |

Local settings is local-mode only, so it must not be the canonical surface;
choosing which agents this workspace may use lives in the workspace page, where a
cloud user can reach it too. That choice is now the *only* decision on the page —
everything else about this computer connects itself and reports.

The tray line is a disabled label. Its "Turn Agent Host On/Off" item went with
the switch, which also removed the mirrored `running` flag on `Shell::ui` that
existed only to tell the toggle which way to point.

## The privilege boundary

The workspace page is a **remote origin** to Tauri — locald serves it over
http, and the hosted build loads `lemma.work` — so it can only reach the shell
through a capability naming its URL. `capabilities/workspace.json` grants
`open_control_center`, seven `agent_host_*` commands, `sandbox_image_status`,
the conversation-folder commands, `discover_provider_models` — and, for
Settings → This Mac, the commands that
change this computer's own settings: `local_settings_snapshot`,
`apply_local_settings`, `test_server_setup`, `local_sharing`, `set_start_at_login`,
`set_host_execution`, `repair_runtime`, `open_logs`, `diagnostic_logs`, `prepare_sandbox_image`,
`check_for_app_update`, `install_app_update`, `telemetry_status`,
`set_telemetry_enabled`, `owner_sign_in` (signing this Mac's owner in) and
`first_run_answers` (what the download page asked). Nothing destructive is granted: resetting data,
reinstalling and restarting into recovery stay in Local settings.

The Agent Host commands check `require_agent_host_caller`: the hosted site
this app navigated to in hosted mode, and in local mode only the shipped
loopback workspace origin -- while sharing is on, the origin this app
navigated to is the shared LAN or tunnel address, which is refused. The This
Mac commands carry the narrower `require_local_settings_caller`: local mode,
the `main` webview, the origin this app navigated to, and that origin one of
the shipped loopback workspace hosts. The capability also lists `https://lemma.work`, and that check is what
keeps a hosted page from reaching an installation it is not. Public sharing,
repair and installing an update each raise a native confirmation from Rust
before acting, so the page asking is never the person agreeing.
[Desktop architecture](desktop.md#tauri-ipc-commands-and-who-may-call-them)
has the full table.

None of these checks asks who is signed in, and no account is privileged:
the boundary is the app's own window on this installation's loopback origin,
which only the person at this Mac can drive. (The installation does have an
owner account, which `owner_sign_in` opens without a password -- see
[Desktop architecture](desktop.md) -- but that decides who the window signs
in as, not what these commands allow.)
Anything account-scoped beyond that -- which user's runs this Agent Host
serves -- follows the pairing, not the order accounts were created in.

Note what those five *cannot* do. `agent_host_start` has no counterpart, and
`agent_host_unpair` is gone: the workspace can ask this computer to be running,
to pair, and to look for agents again — never the reverse. A remote off switch
and an automatic connection would have spent their lives undoing each other, and
the grant is narrower for not having both.

This is why the Agent Host commands cannot sit behind `require_control_window`:
that guard is what blocks a remote origin in the first place.
`require_agent_host_caller` replaces it, accepting Local settings as a trusted
bundled page, or the main webview while it is on the origin this app actually
navigated to.

Sharing republishes the same workspace on a LAN address or tunnel host. Those
are different origins, are deliberately absent from the capability, and fail the
Rust-side check too — a visitor's browser can drive the shared Lemma, but never
this Mac's Agent Host. The app's own window moves to the shared origin while
sharing is on, so it loses the This Mac settings too; the menu's Desktop
settings… opens Local settings then, which is where sharing is turned off.

Because the app declares an ACL manifest (`desktop/build.rs`), *every* app
command now needs an explicit grant, including from the bundled pages. Adding a
command without adding it to a capability makes every call to it fail at
runtime, which is why `desktop/src/main.rs` tests that every registered command
is granted somewhere.

## Pairing

Pairing is no clicks: the page mints a code through the session it already has
open and hands it straight to the bundled sidecar over `agent-host.pair`.
Nothing is displayed and nothing is copied.

The pairing it looks for is **this workspace's**, not any pairing at all. A Mac
paired to its own local stack and then opened against a hosted workspace needs a
second one, and `status.paired` — "paired to something" — said it was already
done. `selectWorkspaceTarget` answers the narrower question, and both the card
and the automatic connection go through it so they cannot disagree.

A *different* machine pairs the same way — install Desktop there and sign in —
so there is no code to carry and no copyable command to get wrong. Failures are
still reported with the pairing code stripped: the host quotes its argument list
back on error, and one of those arguments is a live single-use credential.

## The lifecycles underneath

Seven of them sit between typing in a chat and Claude Code answering, and no one
component owns the composition. They are genuinely different concerns with
different failure modes, so they are not going to collapse into one — but the
bugs live between them, which is why they present to a user as "it's slow" or
"it's stuck" rather than as anything nameable.

| Lifecycle | Owner | Keyed on | Ends when |
|---|---|---|---|
| Host process | locald supervisor | data directory | app quits |
| Pairing | host config `targets[]` | workspace origin | revoked |
| Adapter cache | `adapters.rs` | adapter key + version | never (verified per launch) |
| Harness discovery | `runtime.rs` refresh loop | `refresh_generation` | republished on change |
| Runtime profile | backend | harness id + org | archived |
| Run | backend dispatch + host journal | run id | terminal state |
| ACP session | `acp.rs` | conversation + provider session id | session is removed or its harness changes |

Immediately after ACP opens or loads a session, Agent Host journals a
`run_state` event containing its provider session id before dispatching the
prompt. The backend consumes that event in stream order and commits the
conversation's session binding (`agent_host_sessions`) before processing answer events. Follow-up turns
load that same session in the conversation's persistent working directory.
Control checkpoints retain the binding for older hosts and recovery, but a late
checkpoint from an older run cannot replace a newer run's session. Changing to
a different provider session clears the old session's instruction-delivery
digest; instructions are acknowledged only after a prompt has landed. On the
same evidence the binding keeps the newest run whose prompt landed
(`prompted_run_id`), which is where the session's copy of the conversation
ends; see [what a resumed turn carries](#delivery).

The session binding also records `host_id` and `host_cwd`, reported by the
leased host at session establishment. `host_cwd` is the exact directory passed
to ACP for native tools; it is an observation, not a permission grant. The
existing top-level conversation `cwd` still selects the directory on the run's
Lemma [machine](machines.md) for Lemma MCP execution tools — under
`/home/user/lemma`, which Agent Host maps onto `~/lemma` for the native side.
These filesystems have no implicit mount or sync.
Agent Host supplies the native cwd in the prompt, and follow-up checkpoints
without that field preserve it for the same provider session. Conversation
directories are retained across turns and idle periods; starting another run
does not delete older conversations' files.

### A repository conversation's folder

A conversation opened with `repository: 'owner/name'` works in
`/home/user/lemma/worktrees/{owner}/{repo}/{slug}`, which the cloud sandbox
makes a worktree of the repository before the agent's first command
(`workspace_cli/github_project.py`). For a coding agent on the person's
computer the run spec names the repository too -- `repository: {owner, repo,
ref?, slug}`, set only when `workspace_cwd` is that worktree
(`agent_host/harness/run_repository.py`) -- and Agent Host makes the same layout under
`~/lemma` with the person's own `git`, before the agent starts in the folder
(`src/repository_checkout.rs`):

- **One clone per repository**, `~/lemma/repos/{owner}/{repo}`, cloned from
  `https://github.com/{owner}/{repo}.git` without a working tree (`--no-checkout`)
  into a hidden folder beside it and moved into place when complete, so a clone
  cut short is never mistaken for one. After that it is only fetched. The clone is
  claimed in the directory registry for the paired workspace that made it; another
  paired workspace on the same computer is refused it.
- **A worktree per conversation** on `lemma/{slug}`, from `origin/<ref>`, the
  ref itself for a tag or commit, or `origin/HEAD`; `pull/<n>/head` is fetched by
  name into `origin/pull/<n>/head` first. A `lemma/{slug}` branch left by a lost
  worktree is checked out again rather than re-made. `git worktree add` writes
  the worktree's `.git` file before it fills the tree, so a marker,
  `<clone>/.git/lemma-populating/{slug}`, is written before the add and removed
  only once it has succeeded.
- **Whatever is already there stays.** The conversation's own worktree (its
  `.git` file points into this clone, by an absolute path or one relative to
  the worktree as `worktree.useRelativePaths` writes it) is not fetched, reset
  or run git in on a later turn -- unless its marker is still there: an add the
  timeout, Stop or the host stopping cut short, whose `git status` would show
  every tracked file deleted. That folder is emptied, the clone's record of it
  unlocked and pruned, and the worktree made again on its `lemma/{slug}`
  branch. A worktree with no marker, including every one made before the
  marker existed, is trusted exactly as before. A folder holding anything else
  is not cloned over, and the agent is told in a `<workspace-notice>` that the
  folder is not the repository. A folder the person bound on this computer
  (`conversation_folders.rs`) and a conversation still in its legacy scratch
  directory are never checked out.
- **The person's git, unattended.** `git` is Homebrew's if present, else the
  first on the search path; `/usr/bin/git` only when `xcode-select -p` reports
  the Command Line Tools, because the stub opens an installer dialog otherwise.
  Each command is an argument list (no shell), with `GIT_TERMINAL_PROMPT=0` and
  `GCM_INTERACTIVE=never`, stdin closed, in its own process group -- on
  Windows, which has none, in a job object -- so the helpers it starts end with
  it on a timeout. Their credential helper, `gh` sign-in or SSH `insteadOf`
  answer as they do in their terminal. Owner, repository, ref and slug are
  checked against the backend's `project_repo.py` patterns first, and the
  checkout happens only when the worktree derived from them is the folder
  `workspace_cwd` resolved to.
- **Bounded, never blocking.** The whole checkout gets 300 seconds -- the cloud
  sandbox's clone timeout -- or what is left of the run's deadline, and is given
  up when the person presses Stop. Waiting for another conversation's checkout
  of the same clone spends that budget too; a run whose time runs out waiting,
  or whose deadline has already passed, starts no checkout at all, and nothing
  about it is remembered. No git, no
  access, no network, a ref that is not there, or the timeout: the agent starts
  in the empty folder anyway. It is
  told, in a `<workspace-notice>` ahead of that turn's message (so it arrives
  even on a turn that does not re-send the instructions), and the host logs it.
  git's own error is passed on as it is: a clone git cannot read is not
  reported as a ref that does not exist, and neither is a ref whose fetch
  failed: the fetch's error is given instead. A failure is remembered in the
  host's memory for 300 seconds -- the cloud sandbox's failure cache -- per paired
  workspace, conversation folder and ref, so a later turn in that time is given
  the same reason without running git again; the notice says it will be tried
  again in a few minutes. A fetch that failed is said the same way. A worktree
  that is there is described in **Native Working Directory**.
- **Nothing is swept, yet.** Every repository conversation leaves its worktree,
  and each repository its clone, on the person's own disk. The cloud sandbox
  clears finished worktrees itself (`worktree_sweep`), because its disk is
  disposable; on a person's computer a folder may hold work nobody pushed, so
  the host deletes nothing it did not just fail to make. Clearing them is left
  to a later change that lists them in the app with what each holds, for the
  person to remove.
- **One workspace per clone.** A clone belongs to the paired workspace that
  made it. If one person pairs two Lemma workspaces on one computer, the second
  workspace's conversations do not use the first's clone -- its credentials and
  the commits its agents make are that workspace's -- and are told so. Sharing
  a clone across workspaces is a decision for the person, not a default.

`repository` is optional on both sides, so it needed no protocol bump: a host
that predates it ignores the field and starts in the empty folder, as before,
and a backend that predates it never sends one. `wire_contract.json` pins the
field and its shape; `tests/repository_checkout.rs` clones a bare repository
fixture, pull request ref included.

What has to stay true across them:

**One derived answer crosses the seam.** What leaves the subsystem is a single
value — can this computer take work right now, and if not, why — mapped from the
internal states exhaustively. The ranking above is that mapping.

**The host is the sole author of its own readiness.** It is the only component
that can observe the truth; the backend and the shell cache what it last said.
The backend may report that it has not heard from a host recently — a fact about
the cache, not about the host — but it may not compose a status of its own. The
shell adds exactly one thing the host cannot say about itself: the process is not
running. Three components answering the same question, with a UI ranking their
answers, is the arrangement that produced a card reporting a dead local stack as
a live workspace's status.

**The host models transport, never conversation.** Its run states describe what
happened to a dispatch. `RunState::WaitingInput` is the one exception and should
not be: nothing in the host authors it, it sits in the terminal set *and* carries
a hand-written exemption out of it, and the conversation layer already derives
the same fact from the event stream. Removing it needs a migration, because it is
persisted on both sides.

**Every state variant has a producer.** `HarnessHealth::Installing` had UI copy
written for it and was emitted by nothing for as long as installing finished
before anything could look. `HostStatus::Revoked` is unreachable on the link
because authentication fails before a `welcome` exists — the host learns it
from close code 4401 instead. Nothing fails when a variant has no producer; it just quietly
never happens.

**A remedy named in an error must be reachable by the person reading it.** A
corrupt adapter cache says `run doctor --repair`, and Desktop exposes no doctor
surface — so the advice is a dead end for every user who can receive it.

## What a coding agent loads

Lemma is the source of truth for what a run's agent is told and can use: its
instructions, its skills (through `lemma_load_skill`) and its tools (Lemma's
MCP server). A coding agent on somebody's Mac also loads its own -- Claude
Code reads `~/.claude`, Codex `~/.codex` and `~/.agents`, OpenCode those and
`~/.config/opencode` -- and left alone they compete with Lemma's: an older
copy of Lemma's own `browser` skill, a hook that rewrites every command, a
plugin that drives the person's own Chrome, a tessl-managed `AGENTS.md` that
sends the agent off to read `../.tessl/RULES.md`. So by default each run
starts its agent with the agent's own switches set to leave out what they
can, and each agent can be given its own setup back.

Claude Code's switches reach everything, and its sign-in is tied to its
folder, so it keeps its folder and leaves the rest out by flag
(`desktop/agent-host/src/acp/session_options.rs`, with the sign-in carried
over by `desktop/agent-host/src/acp/claude_settings.rs`). Codex and OpenCode
run in the person's own config folders: their `~/.codex` and
`~/.config/opencode` -- `AGENTS.md`, skills, hooks, rules, MCP servers -- load
unchanged, as in the person's terminal. Lemma adds only its MCP server, its
`LEMMA_*` environment and its instructions, and turns off an agent's own web
search or fetch when the run has Lemma's.

A bound project's own files -- its `AGENTS.md` or `CLAUDE.md`, its `.claude/`,
`.codex/` or `.opencode/` -- belong to the folder the person chose and load in
either mode.

| Agent | How | Left out | Still loaded |
|---|---|---|---|
| Claude Code | `session/new` and `session/load` `_meta`, read by `claude-agent-acp`: `claudeCode.options` `settingSources: ["project", "local"]`, `strictMcpConfig`, `plugins: []`, `env.CLAUDE_CODE_DISABLE_AUTO_MEMORY`, `mcpServers` holding Lemma's server marked `alwaysLoad: true` (in both modes, so Lemma's MCP tools are in the first prompt rather than found only by Claude Code's tool search, while every other tool it defers stays behind that search; the session's ACP `mcpServers` then leaves the server out, because `claude-agent-acp` lets that entry replace this one without the mark; a Claude Code older than 2.1.121, which has no `alwaysLoad`, gets `env.ENABLE_TOOL_SEARCH=false` instead, which lists every tool), `allowedTools` naming each tool the run publishes as `mcp__<server>__<tool>` (in both modes too, one rule per name in `tool_names` and none for the whole server, and none for a name that is not one plain word: Claude Code's "Don't Ask" permission mode never asks, it denies whatever no rule allows, so without them a run in it could call none of Lemma's tools; where Claude Code asks, the host already says yes to these itself. The SDK's warning that such rules bypass its permission callback is left out of a failed run's error), `disallowedTools` naming `Agent`/`Task` when the run serves `lemma_spawn_subagent` (Lemma's subagents are the ones Lemma can see and deliver), and `settings` (flag settings) carrying only the sign-in keys and the permission rules of `~/.claude/settings.json` | `~/.claude/CLAUDE.md`, skills, agents, commands, output styles, plugins, hooks and settings, including `permissions.additionalDirectories`; the person's MCP servers (`~/.claude.json`) and claude.ai connectors; auto-memory | the sign-in (keychain or `~/.claude/.credentials.json`), and `apiKeyHelper`, `awsAuthRefresh`, `awsCredentialExport`, `gcpAuthRefresh`, `forceLoginMethod`, `forceLoginOrgUUID` and the provider variables of `env` (`ANTHROPIC_*`, `CLAUDE_CODE_USE_*`, `AWS_*`, `GOOGLE_*`, proxies) from its settings; `permissions.allow`, `deny` and `ask` (but not a rule with a path relative to `~/.claude`, which would be read against another folder); Claude Code's bundled skills; `claude-agent-acp` itself still reads `~/.claude/settings.json` for `permissions.defaultMode`, `availableModels` and `modelOverrides` |
| Codex | nothing: the person's own `CODEX_HOME` and setup, unchanged. The overrides, in `CODEX_CONFIG` (merged into the pinned adapter's value): `web_search: "disabled"` when the run has Lemma's own web search, so the agent does not hold two; and Lemma's MCP server as `mcp_servers.<name>` with `tool_timeout_sec` equal to the bridge's call limit, rather than through ACP `mcpServers`, because Codex's default 60-second tool timeout cut off a subagent or named-agent call and ACP has no field for it | -- (Codex's own web search, only when Lemma's is there) | everything: the sign-in, `~/.codex/AGENTS.md`, skills, hooks, `rules/`, the person's MCP servers and the rest of `config.toml`; Lemma's MCP server and instructions on top |
| OpenCode | nothing: the person's own setup, unchanged. The only override is `OPENCODE_CONFIG_CONTENT` `{"permission": {"webfetch": "deny"}}` when the run has Lemma's own page fetch | -- (OpenCode's own `webfetch`, only when Lemma's is there) | everything: `~/.config/opencode` (`AGENTS.md`, skills, `opencode.json`'s MCP servers), and the skills it borrows from `~/.claude` and `~/.agents`; Lemma's MCP server and instructions on top |
| Cursor | nothing | -- | everything (`~/.cursor/cli-config.json`, `~/.cursor/mcp.json`, the account's user rules). `cursor-agent` documents one knob, `CURSOR_CONFIG_DIR`, which moves `cli-config.json` and reportedly the sign-in with it; it offers no switch for rules or MCP servers that spares the login, and until one is verified against a signed-in `cursor-agent` Cursor is left as it is |

**"Use my own skills and settings"** (Claude Code only, off by default,
under Settings → This Mac → Coding agents and beside this computer's Claude
Code on Models) puts `~/.claude` back -- Claude Code with its own settings. It
is not drawn for other agents and has no effect on them: the
set of such agents is `own_settings` in the Agent Host's `config.json`,
changed by `lemma-agent-host own-settings enable|disable <agent>`, locald's
`agent-host.own-settings` and the Tauri command `agent_host_own_settings`,
reported as `own_settings` in `agent-host.status`, and read by each run as it
starts.

Lemma's own tools stay in reach in either mode: Lemma's MCP server is given to
every session (and is the only one Claude Code loads), Claude Code in its
"Don't Ask" permission mode may call the tools Lemma publishes to the run
(the `allowedTools` above), the run's `LEMMA_*` sign-in is in every agent's
environment, and Lemma's `lemma` CLI goes first on its `PATH` (below). `desktop/agent-host/tests/acp_session_options_e2e.rs`
holds the host to all of it for every agent;
`desktop/scripts/check_agent_isolation.py` (local, not CI) runs the real
`claude` in a fake home to check the upstream behaviour this relies on,
including that "Don't Ask" runs a tool its `allowedTools` rule names and
denies one no rule names.

Answering what a person owes works the same as in-process: an Agent Host
run is served `answer_question` over MCP -- a question or a workflow form
waiting on the person, a line in their own channel (the in-process harness
gets it from its open-questions capability),
and what is still open rides in the turn's prompt rather than the system
prompt, which a provider session keeps from its first turn. With host
execution on, the runtime prompt names the release's own `lemma` CLI, which
the host puts first on the agent's `PATH` (`WORKSPACE_HOST_CLI_ROOT`).

Some things apply either way, because Lemma offers the same and its prompt
tells the agent to use Lemma's:

- **Instructions.** Claude Code is given Lemma's in `_meta.systemPrompt.append`
  -- appended to its own system prompt, on every run, since every run starts
  the adapter afresh -- and no longer as a `<system>` block opening the
  prompt, where they read as the person's own words. The other agents still
  receive the block on the turns `system_prompt_delivery` says need it.
- **The browser.** Claude Code's browser integration is off
  (`disallowedTools: ["mcp__claude-in-chrome"]`, `--no-chrome`): the browser
  the person watches is Lemma's. `AskUserQuestion` stays off too, as the
  adapter already makes it; Lemma asks through `lemma_ask_user`.
- **The web.** When the run has `lemma_web_search`, Claude Code's `WebSearch`
  and Codex's web search (`web_search: "disabled"`) are off; when it has
  `lemma_web_fetch`, Claude Code's `WebFetch` and OpenCode's `webfetch`.
- **`lemma`.** A run gets a CLI whose `bin/` goes first on the agent's
  `PATH`, signed in as the run through the `LEMMA_*` environment (with
  `LEMMA_CONVERSATION_ID`). Which one depends on the pairing
  (`src/lemma_cli.rs`). On the local install's pairing it is the one the
  backend ships beside it (`lemma_cli` in the run's MCP configuration, from
  `WORKSPACE_HOST_CLI_ROOT`, which Desktop's host pack sets): the same release
  as its server. Every other pairing is a server elsewhere, and a path it names
  is one on its own machine, so its runs get the CLI the Desktop app carries in
  `Contents/Resources/lemma-cli` (staged by
  `scripts/build_desktop_lemma_cli.py`; only the self-contained `make
  desktop-dmg` build has one), else the one the host downloaded (below), else
  none. Every folder is accepted only by the rule host execution uses
  ([§6](desktop-host-execution.md#6-the-seatbelt-profile)). From source,
  `LEMMA_AGENT_HOST_CLI_ROOT` names the bundled folder instead; debug builds
  only. Claude Code is
  also given `allowedTools` `Bash(<bin>/lemma:*)` and `Bash(lemma:*)`, so the
  CLI never raises a permission request: it is signed in as the run and can
  do only what the run's Lemma tools can, which the host already answers
  without a person. Each rule names that one executable, never a prefix of
  the command text, and Claude Code refuses a compound command unless every
  part is allowed; the bare name is the same binary because its `bin/` is
  first on the agent's `PATH`.

  That holds for **every** harness, not only Claude Code, and in the shells
  the agent runs commands in as well as its own process (`src/acp/shell_path.rs`).
  Harnesses run each command through the person's shell, whose startup files
  run first: a `~/.zshenv` or `~/.bashrc` that prepends `~/.local/bin` put a
  globally installed `lemma` back in front, and Codex's shell snapshot dropped
  the host's entry entirely (found in live QA). So a run with a CLI also gets
  `ZDOTDIR` -- four zsh startup files that each source the person's own file
  of that name and then move the CLI's `bin/` to the front -- and `BASH_ENV`,
  which bash reads after its profile files in every non-interactive shell. The
  variables they read are `LEMMAHOST_*`, which a server's `LEMMA_*` cannot set.
  Other shells (fish, nu) get the process `PATH` only. A run with no CLI gets
  none of this: its `PATH` is the adapter's own.

  Only Claude Code also gets an allow rule. Codex's command approvals live in
  `~/.codex/rules` (execpolicy), not in anything a session can pass; OpenCode's
  `permission.bash` matches wildcards over the command text, so `lemma *`
  would also allow `lemma x; rm -rf ~` -- the prefix-match hole the rules
  above avoid. Those harnesses ask before `lemma` as before.
- **The downloaded `lemma`.** The shipped online app does not carry the CLI
  (about 90 MiB, over `check_online_payload.py`'s gate), so the host fetches
  its own release's the first time a hosted run would otherwise have none
  (`src/lemma_cli/download.rs`), and starts that download when a hosted
  pairing's worker starts, so it is usually ready first.
  - *The artifact.* `release-desktop.yml` builds the CLI with
    `scripts/build_desktop_lemma_cli.py --archive`, signs every Mach-O with
    the app's Developer ID (hardened runtime, timestamp), and attaches
    `lemma-cli-aarch64-apple-darwin.tar.gz` and its manifest
    `lemma-cli-aarch64-apple-darwin.json` (`{version, platform, url, sha256,
    size}`) to the release. Not notarized: the pipeline notarizes the app
    and the DMG, never loose binaries, and a file the host downloads itself
    has no quarantine attribute for Gatekeeper to check. macOS arm64 only,
    as the Desktop release is.
  - *Trust.* The manifest URL is compiled into the host:
    `https://github.com/lemma-work/lemma-platform/releases/download/v<host
    version>/lemma-cli-<platform>.json` for a release build. The nightly
    (`share-desktop-dmg` in `release-local-images.yml`) sets
    `LEMMA_AGENT_HOST_CLI_MANIFEST_URL` at compile time to its own
    `desktop-nightly-*` prerelease and publishes the archive there, versioned
    as the runtime version, which is the host's `CARGO_PKG_VERSION`. Nothing a
    paired server sends changes it. The host refuses a manifest for another
    version or platform and an archive outside the manifest's own release
    folder, fetches with the system `curl` (`-q`, so no `~/.curlrc`;
    HTTPS-only, redirects included), and checks the archive's size and
    SHA-256 before unpacking. The digest proves the archive is the one the
    release's manifest describes; the release itself (GitHub, over TLS) is
    the root of trust. Debug builds download only from
    `LEMMA_AGENT_HOST_CLI_MANIFEST_URL` read at run time, and from nowhere
    without it.
  - *Where.* `<data dir>/cli/<version>/`. The download and unpacking happen
    in `cli/.partial-*`, and the unpacked tree is renamed into place in one
    step, so a half-written CLI is never resolved. The folder is carved out
    of Lemma's denied application data for `lemma_cli_root`
    (`DOWNLOADED_CLI_EXCEPTION`), as the host packs are; nothing else of the
    host's data is. Other versions and leftover partials are removed when
    the host starts and after each install.
  - *Concurrency and failure.* One lock per data directory: twenty runs
    starting together download once. A run waits at most 15 seconds for a
    download in flight and otherwise goes on without a CLI, with a warning in
    the host log; the download carries on for later runs. A failure is
    retried by a later run after a backoff that doubles from 30 seconds to an
    hour.
  - *Version skew.* The CLI is the host's release, not the server's, exactly
    as the bundled one is; a hosted server may be newer or older.
- **The person's own permission rules.** Leaving `~/.claude` out also left
  out the person's `permissions.allow`, so a command they had told Claude
  Code never to ask about asked in every Lemma run. `allow`, `deny` and `ask`
  come back as flag settings (`claude_permission_rules`); `deny` and `ask`
  travel with `allow` because they override it, and carrying the allow alone
  would widen it. Nothing else of the block does: `defaultMode` could be
  `bypassPermissions`, and `additionalDirectories`, hooks and MCP servers
  change what the agent can reach rather than whether it asks.
- **The permission mode a session starts in.** Any option whose id or
  category names a mode, permission, approval or sandbox is policy-bearing
  (`acp/options.rs`). Its values that approve with nothing checking each
  action are removed before the option is published and refused again at
  dispatch: `bypassPermissions`, `acceptEdits`, `fullAccess`,
  `autoapprove`, `yolo`, `unrestricted`, and Codex's `agent-full-access` /
  `danger-full-access`. What is left, the host starts on the mode that asks
  least while still checking:

  | Harness | Starts on | Then | Why |
  |---|---|---|---|
  | Claude Code | `auto` | `default` (Manual), `plan` | `auto` has a classifier model approve routine actions and stop risky ones. `claude-agent-acp` offers it only for a model that supports it (not Haiku); without it the session starts on Manual. |
  | Codex | `agent` | `plan`, `read-only` | Workspace-write sandbox, asking on request. From `codex-acp` 2.x this mode is "Auto review" -- asking only about actions its reviewer judges unsafe; Lemma pins 1.1.7 until 2.x is recorded. |
  | OpenCode | `build` | `plan` | No auto mode over ACP; `opencode.json`'s `permission` decides what asks. |
  | Cursor | `default` / `agent` | `plan`, `ask` | No auto mode over ACP; Cursor's own CLI settings decide what asks. |

  The host writes its choice only when the agent reports a refused value, or
  -- Claude Code only -- Manual while `auto` is on offer: the person's own
  `defaultMode`, an older adapter's start, and every conversation resumed from
  before `auto` was allowed all report Manual. Any other mode the agent
  reports (`plan`, `dontAsk`) was someone's choice and stays. A mode the
  profile selects is written after the host's, so choosing Manual in Lemma
  gets Manual. A model switch can move the mode (Claude Code leaves `auto` for
  `acceptEdits` on a model that cannot run it), so the check runs again on
  the options the agent reports after the model is set, before the profile's
  selections. A write can also succeed and land elsewhere: Claude Code keeps
  `auto` on its list for such a model and answers a write of `auto` by moving
  to `acceptEdits`. So after the last write the host reads the mode the agent
  reports. While that mode is refused, the host tries the next value it
  prefers that it has not yet written. If none sticks, the turn is refused
  rather than run in that mode.

`desktop/agent-host/tests/acp_session_options_e2e.rs` holds the driver to
delivering each of these, against a scripted agent that records what it is
sent and the environment it starts in.

## Resilience to agent updates

The coding agents the host drives, and their ACP adapters, release on their
own schedule -- some weekly. The rule that keeps an agent update from breaking
Lemma:

**Strict on our protocol, tolerant on agent-originated content.** The
host↔backend envelope -- frame types, event types, run states, harness
health, auth, lease epochs, the run spec -- is ours and is held exactly; an
unknown value there is a bug on one side of the wire, and refusing it keeps
the two in step. What an *agent* writes -- `session/update` kinds, tool-call
kinds and statuses, content blocks, plan entries, permission option kinds,
configuration options and their types, stop reasons, usage counts, `_meta`,
version strings -- may grow at any time. Something new there is skipped,
passed through or noted, and never the reason the parts Lemma knows stop
working.

In practice:

- **The host settles agent output before typing it.**
  `desktop/agent-host/src/acp/tolerance.rs` is the first handler on every
  agent connection. An unknown update kind or content block is skipped; an
  unknown tool status or tool content entry is removed; an unknown plan
  priority or status is read as the plainest one; `session/prompt` is read
  field by field, so a new stop reason ends the turn by name. Each unknown is
  logged once per kind, by its name, never with the content around it.
- **An unknown permission option is never consent.** It is removed from the
  request, not mapped to a known kind, so it is neither shown nor selected; a
  request offering nothing else is answered `cancelled`. An unknown tool kind
  on a permission request is removed too, rather than read as ACP's `other`,
  which the scoped-tool check trusts. The backend likewise never selects a
  kind it does not know (`agent_host_permissions.option_for`).
- **One option does not cost the harness.** An option of a type Lemma cannot
  offer (only `select` and `boolean` are), or one it cannot read, is dropped
  from the snapshot (`AgentHostHarnessSnapshot`) and logged by type; the rest
  publish. A selection for an option that has disappeared is dropped when the
  run is dispatched (`carry_agent_host_selections`).
- **Display text is cut, not refused.** A version banner or label longer than
  its column is shortened; identifiers a selection names (`id`, `category`)
  are not, since shortening one names a different option.
- **A floor, not a pin.** `minimum_upstream_version` refuses an agent older
  than the one Lemma was certified against; a newer one runs. The adapter
  itself stays pinned by version and integrity in
  `agent-adapters.lock.json`, and the security checks -- credentials, the
  seatbelt policy, the policy-bearing option filter -- do not loosen.

`desktop/agent-host/tests/future_agent.rs` replays every recorded transcript
with unknown fields injected at every level, unknown update kinds, tool
content, content blocks, permission option kinds, configuration option types
and `_meta`, and holds the known parts to the same reviewed events;
`app/modules/agent/tests/unit/test_agent_host_agent_updates.py` does the same
for the backend. A change that makes either stricter about agent content has to
say why here.

## The link

The host talks to Lemma over **one WebSocket per paired workspace**, opened by
the host to `wss://<api>/agent-host/link`. It is still outbound only, so the
machine needs no inbound port. Everything travels on it: commands down, events,
checkpoints and harnesses up, and the Lemma MCP tool calls the agent makes --
everything but bulk bytes, which go over HTTP beside it
([Bulk bytes](#bulk-bytes)).

It replaced a 25-second HTTP long-poll plus one POST per streamed event. The
poll was cheap: about 2.4 requests a minute, woken early by a Redis poke. The
event uploads were not. While an agent streamed, every chunk, tool update and
usage report was its own authenticated POST: roughly 1,200 to 3,600 a minute
against a local backend and 400 to 750 over the internet. Each cost a database
session, a host-secret hash lookup and a Redis script. The link authenticates
once, subscribes to the host's wake-up channel once, and pushes in both
directions the moment there is something to say. A cancel no longer waits for
the next poll, and a checkpoint no longer waits for the current one to return.

### Frames

Every frame is a JSON text message:

```json
{ "type": "events", "id": "17", "body": { … } }
{ "type": "events_ok", "re": "17", "body": { … } }
```

`id` names a request that expects an answer. `re` on the answer points back at
it. Pushes carry neither. The frames are defined once in
`desktop/agent-host/src/link/protocol.rs` and once in
`lemma-backend/app/modules/agent/agent_host/domain/link.py`, and both are held
to `desktop/agent-host/tests/fixtures/wire_contract.json`.

| Direction | `type` | Body | Answered by |
|---|---|---|---|
| host → Lemma | `pair` | `pairing_code`, `display_name`, `hello`, `reenable` (default false) | `paired` (`host_id`, `user_id`, `host_secret`), then close |
| host → Lemma | `hello` | `hello`, `capacity`, `host_execution`, `staged_bodies` | `welcome` (`host_id`, `user_id`, `protocol_version`, `heartbeat_ms`, `server_time`, `idempotent_tool_calls`) |
| host → Lemma | `control` | `capacity`, `acknowledged_command_ids`, `checkpoints`, `rejections`, `host_execution` | `control_ok` (`commands`, `refused`) |
| host → Lemma | `events` | one run's contiguous batch | `events_ok` (`ack`) or `error` |
| host → Lemma | `harnesses` | `harnesses` | `harnesses_ok` (`items`) |
| host → Lemma | `mcp` | `run_id`, `conversation_id`, `token`, `method`, `params`, `request_id` (`tools/call`) | `mcp_ok` (`result`) or `error` |
| host → Lemma | `interaction_wait` | `run_id`, `conversation_id`, `token`, `tool_call_id` | `interaction_ok` (`answer`), once decided |
| host → Lemma | `revoke` | nothing | `revoked`, then close |
| Lemma → host | `commands` | `commands` | the next `control` acknowledges them |
| Lemma → host | `reconnect` | `after_ms` | the host reconnects after that delay |
| Lemma → host | `op` (with `id`) | `workspace`, `method`, `params`, `deadline_ms` | host `op_ok` (`result`) or `error` (`OP_FAILED`, `detail.kind`) |
| either | `error` | `code`, `message`, `retryable`, `detail` (optional) | nothing |

`op` is the one request Lemma makes of the host: a host-execution operation,
answered with `re` set to its `id`. Lemma's ids and the host's are separate
namespaces; each side matches `re` only against requests it sent. The host
runs each `op` in a task of its own, at most `MAX_CONCURRENT_OPS` (64) at once,
so a `process.read` long-waiting for output never holds up the reader, the
heartbeat, or another op. An op with no answer by its `deadline_ms` is answered
`timeout` by the host itself. A link opened without host execution (pairing,
revocation, a platform without Seatbelt) answers every `op` with
`exec_server_unavailable`. The methods, parameters and failure kinds are in
[Host execution on Desktop](desktop-host-execution.md#4-the-op-frames).

`host_execution` is `{enabled, platform, available}`: whether the machine's user turned
host execution on, `macos`/`linux`/`windows`, and whether this machine can
confine commands (macOS with `/usr/bin/sandbox-exec`). Only the pairing with
the Lemma installed on this computer -- plain HTTP to loopback, the one
pairing that may use it (`TargetConfig::is_local_install`) -- has an op
handler or ever reports `enabled`; every other pairing (a hosted workspace, a
teammate's shared install) answers `op` as a host without host execution, and
the switch is that local pairing's own (`host_execution` on the target in
`config.json`). It rides on every
`control` as well as `hello`, so turning it on or off reaches Lemma within
seconds without a reconnect. Lemma routes a run of the host's paired user to it only when
both booleans are true.

`capacity` is `{max_runs, active_runs, available_runs}`. One pool of run
slots serves every pairing on the computer, sized when the host starts: 20 by
default, or what the person chose, 1 to 128 (`MAX_SUPPORTED_RUNS`, Lemma's own
ceiling), with `lemma-agent-host max-runs [N]`. That is `max_runs` in
`config.json`, with `max_runs_chosen` recording that the person set it, and a
new value applies when the host next starts. Older builds wrote their default
of 2 into every config; a 2 nobody chose is lifted to the current default when
the config is read. A draining or paused pairing reports `available_runs` 0.
A start beyond the free slots waits in Lemma's queue.

`harnesses` publishes each agent's probe, `config_options` among it. Those
are what `session/new` reported, so the options beside the model are the
machine's default model's. Each value of the model option may also carry
`lemma_options`: that model's own options, read by choosing it on the probe's
session, the model option itself left out. Absent means the same as the top
level -- which is also what a model the probe could not read, or one past the
first 32, is published as. The harness revision ignores `current_value` at
both levels.

The first frame on a connection is `pair` (no `Authorization` header) or
`hello` (with `Authorization: Bearer <host secret>`). Anything else first is a
protocol violation.

### Close codes

| Code | Meaning | Host does |
|---|---|---|
| 1000 | done: after `paired` or `revoked` | nothing further |
| 1012 | Lemma is restarting (after `reconnect`) | reconnects after `after_ms` |
| 4400 | protocol violation | reconnects with backoff, and logs it |
| 4401 | `AGENT_HOST_REVOKED_OR_MISSING` | counts toward dropping the pairing (three in a row) |
| 4403 | malformed or missing credential; also a refused `pair` (`installation_revoked` for a removed computer) | reconnects with backoff, never disables the pairing |
| 4408 | no frame from the host for `heartbeat_ms × 3` | reconnects |
| 4409 | superseded by a newer connection for this host | stops this connection. A link that lasted a minute or more was a hand-over and is reopened at once; one superseded sooner is another host holding the same credential, so each consecutive one waits longer (0.5 s doubling to 5 minutes) instead of taking the link back for ever |
| 4426 | the host's protocol is too old | reports `upgrade required` and stops; Desktop's updater takes over |

### Bulk bytes

The API reads no websocket message past 1 MiB (`WS_MAX_BYTES`,
`app/core/server_limits.py`) and closes the socket with 1009 on a larger one
-- every run's frames with it, and the next connection would be sent the same
frame again. So bulk bytes never ride the link. They go over two HTTP routes
beside it, authenticated exactly as the link is (`Authorization: Bearer <host
secret>`), outside the OpenAPI schema like the link
(`agent_host_transfer_controller.py`; `link/transfer.rs` on the host):

| Route | What | Refused with |
|---|---|---|
| `GET /agent-host/transfers/{id}` | a `file.write` chunk Lemma staged for this host's op, or a part of a frame Lemma staged rather than sent (below) | 404 not this host's, unknown or expired; 409 an op's chunk already fetched |
| `PUT /agent-host/transfers/{id}` | a `file.read` chunk, into the slot the op named; SHA-256 in `x-lemma-sha256` | 404; 409 already delivered; 413 past the slot's `max_bytes`; 422 digest |
| `PUT /agent-host/runs/{run_id}/blobs/{sha256}` | an image a run's event names, before the event is sent | 404 a run this host does not hold; 413 past 5 MiB; 422 digest |

Any route answers 401 to a missing, unknown or revoked secret. A transfer is
one op's, used once, and lives until a minute past the op's deadline; the bytes
wait in Redis, which already carried them inside the op messages before. A
blob is kept as long as the run's event stream (24 hours), since the event
naming it is read from there, and putting it again on a replay is harmless.

The event names an uploaded image in place of its data: `{"type": "image",
"mimeType": …, "lemma_blob": {"sha256", "size"}}` (or a resource's
`resource.lemma_blob` in place of `blob`). Lemma saves it to pod files as it
did the inline image. The host only changes the copy it sends: the journal
keeps the agent's event, so a replay uploads again rather than naming a blob
that may have expired.

**The other direction.** Nothing Lemma sends a host passes 1 MiB either. The
host would read a larger frame, but the link is the machine's only socket, and
one frame of several megabytes holds up every answer queued behind it
(`agent_host_link_outbound.py`):

| Frame | Worst case before | Now |
|---|---|---|
| `mcp_ok` | a tool result with images: 5 MiB of image, about 6.7 MiB base64, plus its text | a result past 512 KiB is staged; the answer is `{"result": {"lemma_staged": {id, size, sha256}}}` |
| `commands`, `control_ok` | every command due at once, a START_RUN's prompt and system prompt unbounded | a payload past 512 KiB is staged as `{"payload": {"lemma_staged": …}}`; commands are packed into as many frames as they need (960 KiB each), the rest of a `control_ok` following as `commands` pushes |
| `op` | a `file.write` chunk inline (1 MiB, 1.33 MiB base64) | file data is a transfer; a host without transfers gets 512 KiB chunks inline |
| `harnesses_ok`, `interaction_ok` | echoes of what the host sent; a person's answer | bounded by the guard |
| `welcome`, `paired`, `events_ok`, `revoked`, `reconnect`, `error` | small and fixed | unchanged |

A staged part is fetched from `GET /agent-host/transfers/{id}` and checked
against the size and SHA-256 its reference names, then put back before anyone
reads the frame (`LinkHandle::mcp`, `TargetWorker::resolve_staged_payloads`).
Unlike an op's chunk it can be fetched again until it expires (ten minutes for
a tool result, a minute past a command's own expiry), because the frame naming
it may be sent again. A command whose payload cannot be fetched yet is left
unacknowledged for Lemma to send again; one that cannot be fetched at all is
refused like any payload the host cannot read. A host says it fetches staged
parts with `staged_bodies: true` on `hello`.

And one guard every outbound frame passes, `LinkWriter.send_frame`: a frame
still past `WS_MAX_BYTES` is not sent, and logs
`agent.agent_host_link.frame_too_large`. An answer becomes an `error` with code
`FRAME_TOO_LARGE` for that one request, never retryable; a push or an `op` is
failed back to the code that sent it (an op as `too_large`). The link stays
open either way.

What still rides the link from the host is bounded on the host:

- an `events` frame by bytes as well as count: a batch closes before 512 KiB
  (`EVENT_BATCH_MAX_BYTES`), and an event still past that once its
  attachments are out has its longest strings cut, marked as cut, rather than
  the run's transcript lost to a refused batch (`runtime/event_payloads.rs`);
- an `op` answer and any request: a frame past 1 MiB is refused before it is
  sent -- `FRAME_TOO_LARGE`, a rejection of that one request -- and an op
  answer that large becomes a `too_large` failure.

A Desktop released before staged bodies sends no `staged_bodies`. Lemma sends
it no staged part: a tool result past 512 KiB loses its images, last first,
until it fits, with a text block telling the agent how many were left out and
that updating Desktop delivers them; a command too large for a frame is not
sent to it at all (`agent.agent_host_link.command_too_large`), so its run waits
until the dispatch deadline fails it. Everything smaller reaches it as before.

A Desktop released before transfers also sends images inline.
Its batches of 256 events can pass 1 MiB, and then its link closes with 1009
and the same batch is sent again on every reconnect: event delivery from that
computer stalls behind it until Desktop is updated. Its file reads and writes still work, because
its link session moves the data for it, and its process output is bounded where
the process starts ([Host execution on
Desktop](desktop-host-execution.md#4-the-op-frames)).

### Heartbeat and liveness

The host sends a `control` frame at least every `heartbeat_ms` (20 seconds)
and immediately whenever it has something new to report: an acknowledgement, a
checkpoint or a rejection. `control` is the heartbeat, for the same reason the
poll was. It carries the non-terminal checkpoint of every run in flight, and
that checkpoint is what renews the run's 90-second lease. 20 seconds keeps the
lease renewed four times over, and keeps the socket well inside Cloudflare's
100-second idle limit.

### Delivery

Nothing here is new durability. The link moved the transport and kept every
guarantee:

- **Commands** stay in Postgres and are handed out with `FOR UPDATE SKIP
  LOCKED`. Any API replica holding a host's socket can push them, so there is no
  routing table and no sticky session. A replica pushes when it is poked on the
  host's channel, when it applies a `control` frame, and every 5 seconds as the
  floor for a lost poke. The host de-duplicates by `command_id`
  (`command_receipts`) and acknowledges on its next `control`.
- **Events** keep their per-run `sequence`. The host keeps them in its SQLite
  outbox until `events_ok` acknowledges them, and replays from there after a
  reconnect. Lemma's stream de-duplicates by sequence. Delivery drains: one
  pass reads at most 1,024 events, and a pass that was cut off, or that
  rewound a refused run for replay, is followed by another without waiting for
  a new event. Connecting kicks delivery once, so a run that finished while
  the host was offline is delivered in full, terminal event included.
- **Worker restarts.** The worker reading a run's stream records on the run's
  lease the last entry whose messages it has persisted
  (`consumed_stream_id`), at a point where nothing it read is still waiting to
  become a message. A worker that reclaims the run after a deploy resumes
  there, with the tool calls already on the record restored, instead of
  dispatching again and re-reading the stream from its start
  (`agent_host/harness/stream_resume.py`). The stream is trimmed only below
  that cursor, never by length, and each event's payload is capped at 8 MiB
  at intake.
- **Locks on the host row.** One host runs many runs at once, so a run start,
  a credential refresh and the host's `control` frame all lock its
  `agent_hosts` row together. Every command insert takes `FOR KEY SHARE` on it
  through the foreign key, often while holding a run's lease, and the
  `control` frame locks leases after its heartbeat write. So nothing that can
  hold or wait for a lease locks the host row with `FOR UPDATE`: admission
  takes `FOR SHARE`, which still holds a revoke off until the run is queued,
  and the heartbeat and revoke take `FOR NO KEY UPDATE` (`HostRowLock`).
  `test_agent_host_concurrent_admission_e2e.py` starts twenty runs on one host
  alongside its traffic. A run start or a `control` frame that Postgres still
  picks as a deadlock victim is retried once, and a failure that escapes is
  reported as the database being busy, not as the teammate's model settings.
- **A run is always ended.** A run task that stops without writing the
  run's final state -- a journal write it could not make, a panic -- would
  leave the run heartbeating as live for ever, and its turn in Lemma never
  ending. Reaping the task ends it the way restart recovery does:
  `DISPATCH_UNKNOWN` once the prompt may have reached the agent -- unless
  the agent had taken it and the run was being stopped, which is `CANCELLED`
  -- and `FAILED` before, with a terminal event and checkpoint like any other. Nor does a journal or `config.json` error in the
  worker's bookkeeping end the worker, which would abort every run on the
  pairing: it is logged and tried again, and an unreadable config leaves the
  last settings read in force.
- **Control updates** are idempotent and stale ones are ignored.
  `control_ok.refused` names any update Lemma could not parse, and it is the
  only way one is refused. Lemma applies each update separately, so one bad
  update never blocks the rest. The host's old bisection of a refused poll is
  gone with the poll.
- **The guarantee is tested by breaking it.** `test_agent_host_chaos_e2e.py`
  kills the backend and closes the link while a batch is appended but not yet
  acknowledged, and kills the host mid-turn. Every run is held to contiguous
  sequences, one terminal event, one persisted answer and one provider prompt.
- **MCP tool calls** are re-authorized on every call against the run's own
  token, exactly as the HTTP endpoint did, and a `run_id` they name must be a
  run of the `conversation_id` they name, or the call is `UNAUTHORIZED`.
- **A tool call executes at most once.** The host mints a `request_id`
  (`^[A-Za-z0-9_-]{1,64}$`) for each `tools/call` and sends the same one on
  every retry of that call, on any link. Lemma claims `(run_id, request_id)` in
  Redis (`SET NX`); the first arrival executes the call in a task the link does
  not own, so a socket that drops mid-call does not cancel it, and its outcome
  -- the MCP result, or the failure -- is kept for ten minutes (a result over
  256 KiB is not kept: a retry is told the call finished). A duplicate that
  arrives while it runs waits for that outcome; one that arrives after is
  answered from it. The executing replica keeps a heartbeat beside the claim,
  so a duplicate of a call whose replica died is told at once that it may have
  run, rather than waiting for an outcome nobody will record. Nothing is
  executed twice
  (`agent_host_link_tool_calls.py`). `welcome` says so with
  `idempotent_tool_calls: true`, and a host resends a `tools/call` after a drop
  only to a server that said it. A call without a `request_id`, from an older
  host, runs as it arrives and goes with its link.
- **Only a refusal before dispatch is retryable.** Authorizing the call and
  taking its claim can fail with `retryable: true` (an auth lookup that could
  not answer, a full link). Once the call is dispatched, every failure is
  `retryable: false`, `INTERNAL` and `UNAVAILABLE` included: the tool may
  already have acted.
- **Parked interactions.** A parked `ask_user` is waited on with
  `interaction_wait`, which Lemma answers when the person decides. Waits have
  their own slots on the link, apart from tool calls, so a queue of questions
  never stalls the runs still working. A wait whose run has ended is answered
  `TERMINAL_RUN`, not held for its full half hour. The bridge no longer polls
  every 2 seconds.
- **The parked window.** A parked question, approval or ACP permission request
  holds a run that is still RUNNING, and the worker job reading it. Pauses
  never expire, so past `AGENT_HOST_PARKED_WINDOW_SECONDS` (10 minutes) the
  worker marks the run (`suspended_while_parked`) and sends the ordinary
  `CANCEL_RUN`; the host ends the ACP turn as it does for Stop, and the
  terminal it reports is read as WAITING (`agent_host/harness/parked_window.py`).
  Nothing on the wire changed: the bridge's wait ends with its run and hands
  the agent the unchanged "waiting" result, never a denial, and the host
  resolves a held permission request as the cancelled turn's. The pause stays
  listed, and deciding it resumes a new run that carries the decision. A
  permission request cannot be answered in the turn that asked, so its
  decision tells the resumed agent that nothing ran and to do it again if it
  is still needed -- the host asks once more. An answer inside the window is
  delivered into the turn, as before.
- **Steering.** A message the person sends while a run is working reaches a
  harness that published the `steering` capability as a `STEER_RUN` command,
  fenced on the run's lease epoch like every run command. The run's turn sends
  it to the agent with ACP's `_session/steering` extension and reports a
  `steer_result` event; see
  [Steering](agent-host-events.md#steering). Nothing about it is required for
  correctness: a lost command or result leaves the message queued in Lemma, and
  the follow-up turn delivers it when the current one ends.
- **What a resumed turn carries.** A turn that loads its provider session is
  sent only what that session has not seen (`agent_host/harness/turn_messages.py`): its
  own messages -- the one that started it, any steered into it, the tool
  return a resume answers -- and what was written into the conversation in no
  run since the start of the session's last landed prompt: a reminder or a
  report delivered to the chat, another chat a contact merge folded in. No turn
  holds those, so nothing else would send them. They are taken from the history
  the in-process harness reads (`domain/runtime_history.py`), so they keep
  its bounds (`MAX_UNATTACHED_MESSAGES`, `MAX_FOLDED_MESSAGES`), the notices
  that frame a folded chat, and nothing a stranger's run may not read. A
  session with no landed prompt on record, or one older than the history, is
  sent all of it. A message held for a person never reaches a host: it is
  written only where somebody outside the pod is answered, and those runs stay
  in process. `test_agent_host_between_turns.py` holds the selection, and
  `test_agent_host_process_e2e.py` resumes a scripted agent's session through
  the real host.
- **The host's MCP relay** (`mcp_relay.rs`) is a loopback port every account
  on the Mac can reach, so a connection must present the relay token on its
  first line within 5 seconds and in at most 64 KiB, later lines are bounded
  at 8 MiB without being read whole first, and at most 128 connections are
  held -- one per run, at the most runs a host may take. It serves only runs the journal says are still going, and ends a
  parked wait itself when its run does. An answer too large for the bridge
  goes as an error saying so, not as a line the bridge would hang up on. The
  bridge (`mcp_bridge`) sends the token first on each connection, marks a
  connection gone the moment its reader ends -- a request never waits on a
  relay that already hung up -- waits out an endpoint file left by a relay
  that has restarted, passes an agent's `notifications/cancelled` on to the
  relay as a `cancel`, and gives up on a listing after 2 minutes and a call
  after 30.
- **Clock skew.** `welcome` carries `server_time` (UTC). Command expiry is
  stamped by Lemma's clock, so the host corrects by the difference rather than
  refusing every command when its own clock is off, and judges a run's
  deadline the same way. A `CANCEL_RUN` is never refused as expired: stopping
  late is still stopping.
- **Sleep.** A Mac that sleeps stops the heartbeat a run's lease hangs on, and
  the run is given up once the lease and its recovery grace pass. While any
  run holds a slot the host keeps the Mac awake with `caffeinate -i -s -w
  <host pid>` (`runtime/awake.rs`), released when the last run ends and gone
  with the host if it dies. `-s` covers a closed lid on power; on battery with
  the lid closed macOS sleeps regardless.
- **Removing a computer sticks, and ends its work.** Revoking sets
  `revoked_at` and, in the same transaction, fails every unfinished run lease
  on the host with `HOST_REVOKED` (the run ends with that sentence) and cancels
  its queued and delivered commands; nothing waits for a machine that can no
  longer connect. The row stays as a tombstone: a `pair` for that user and
  installation is refused with `installation_revoked` ("This computer was
  removed from this account. Connect it again from Lemma to turn it back on.")
  and the code is left unused, so the host's automatic connection cannot undo
  a removal. Only a `pair` with `reenable: true`, sent when the person asks
  from the app, brings it back.

**A connection closes with its last owner.** The socket's reader and writer
tasks belong to the handles that talk on it: when the last handle is dropped
-- a refused handshake, a session abandoned after a timed-out request -- the
writer sends a close frame and both tasks end, bounded by a two-second grace.
The worker also closes a lost session's link explicitly, so a request still
waiting on it fails at once and retries on the next link.

**Newest connection wins.** A host that reconnects after a network drop can
leave a half-open socket behind on some replica. Every accepted `hello` claims
the host's next `link_generation` in the database, in the transaction that
authenticates it, so handshakes racing on two replicas come away ordered. Once
subscribed to the host's channel, the connection reads the current generation
and closes with 4409 if it is already greater than its own; otherwise it
publishes a `superseded` notice carrying its generation, and every connection
holding a smaller one closes with 4409. Commands therefore go out on one socket
at a time.

The generation decides, not which notice arrived. When "newer" meant "any other
connection id", two handshakes that both subscribed before either announced
each heard the other and both closed. The read after subscribing covers the
opposite order: a newer `hello` whose notice went out before this connection
was listening has already claimed its generation, so the read sees it.

**Draining.** An API replica that is shutting down sends `reconnect` with a
random `after_ms` of up to 5 seconds and closes with 1012, so a deploy does not
reconnect every host at the same instant.

### Timing

Two clocks decide how long "install an agent, use it in a chat" takes:

- `DISK_SCAN_INTERVAL`: how often the supervisor asks whether the agents on this
  machine changed. It is affordable because detection is a handful of `stat`
  calls, not a probe.
- `heartbeat_ms`: the longest the host goes without telling Lemma it is alive.

`HARNESS_REFRESH_INTERVAL` is the safety net behind the scan, not the mechanism.

There is no longer a clock hiding inside the transport. With the poll, anything
the worker loop had to do sooner than 25 seconds needed its own arm in the
`select!`, because the loop spent nearly all of its time waiting on a held
request. The link's reader, writer and worker are separate tasks joined by
channels, so work happens when it is due.

### Starting several runs at once

Every run spawns its own adapter process. Conversations started together would
otherwise cold-start that many copies of one agent at the same moment, and the
burst itself made them miss their setup deadlines. So a run waits for a
start-up slot for its agent before its process is spawned and gives it back
once its session is configured, before the prompt goes out
(`acp/start_gate.rs`). Codex gets one slot, because concurrent Codex sessions
opening side by side time out inside Codex; every other agent gets a few. A
queued run stays `ACCEPTED`, Stop reaches it in the queue, and the setup
deadlines (`SETUP_REQUEST_TIMEOUT`, per request) start counting only once it has
a slot. The run's own deadline bounds the whole wait.

A start that fails before the prompt with a timeout — the host's setup deadline
or a timeout the agent reports itself — is tried once more in a fresh process.
Sign-in and configuration failures are not retried. A start that times out
twice ends the run as `FAILED` with a message saying the agent did not start in
time, not that it is broken.

### Retired HTTP routes

Desktop 0.8.0 and earlier run a protocol-2 host, which speaks HTTP and never
opens the link, so it cannot be sent 4426. Its old routes answer with the one
refusal it already understands and serve nothing else
(`agent_host_legacy_controller.py`):

- `POST /agent-host/poll` returns 200 with a poll response naming protocol 3.
  The old host fails the poll on the version, shows the computer offline with
  "target requested Agent Host protocol 3 is unsupported", and retries every
  30 seconds. It keeps its pairing, so updating Desktop is all it takes to
  reconnect. The first such poll marks the host `UPGRADE_REQUIRED`, which the
  workspace shows as "Update needed", and logs
  `agent.agent_host_legacy.upgrade_required` once.
- Pairing, event upload, harness publication, self-revocation, and the
  `/agent-runtime/conversations/...` MCP mount return
  `410 {"detail": {"code": "AGENT_HOST_UPGRADE_REQUIRED", ...}}`. The old host
  treats that as a request rejection and stops instead of retrying. A person
  pairing an old app sees the message.

A `401 AGENT_HOST_REVOKED_OR_MISSING` would stop the old host faster, but it
drops its pairing after three refusals, and the person would have to pair again
after updating.

**Removal.** Delete the controller, its `/agent-runtime/conversations` entry in
`SELF_AUTHENTICATED` (`app/core/auth_exemptions.py`), and this section no
earlier than 2027-03-25 (six months after protocol 3 shipped on 2026-09-25),
and only after
`agent.agent_host_legacy.upgrade_required` has not been logged for 30 days.
