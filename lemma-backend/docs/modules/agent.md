# Agent module

## Purpose

`app/modules/agent` owns agent definitions, conversations/messages, model runs,
runtime profiles, Agent Host dispatch, tool assembly, approvals, realtime
streaming, MCP access, widgets, and usage handoff. It is the central execution
module; external delivery belongs to [agent surfaces](agent_surfaces.md), and
sandbox lifecycle belongs to [workspace](workspace.md).

## Runtime contributions

| Contribution | Behavior |
| --- | --- |
| API routers | Agent CRUD/permissions, conversations/messages/SSE, runtime profiles, Agent Host pairing/dispatch, tools, widgets |
| Work kinds | `agent.turn` (`interactive`) and `agent.turn.automation` (`automation`), one per run and one at a time per conversation, written with the run; `agent.title`; `agent.approval.execute`, written with an approval decision; `agent.wait.fire`, `agent.wait.poll` and `agent.wait.resolve_child` for paused turns; `agent.followup`, `agent.subagent_result` and `pod_ask.deliver`, written in a finished run's transaction; `agent.pause_questions` after a run ends (its pause questions brought in line, its batch of questions to people sealed) and `agent.asked_question_closed` as one closes, which write `agent.replies_arrived` once the run has finished and nothing it asked still waits; `agent.pause_expired` when a paused question's time ran out (resumed as nobody answering, never approved) |
| Facts emitted | `AgentRunFinished` in every run's terminal transaction; workflow, schedule, surfaces and the parent's wait subscribe |
| Periodic work | `agent.host_dispatch_reconcile` (5 min), `agent.host_retained_state_cleanup` (daily) |
| After-commit projection | Drops a cached memory-brief section when the file behind it is written, from the committed `datastore.file.*` events |
| Mounted MCP apps | Conversation and pod tool servers are assembled by the backend root using agent services |

Everything that must follow a run's end is a work item or a fact written in the
transaction that ends it, so a crash between the end and its follow-ups cannot
lose one. Each step of a turn (a tool call, its return, the answer) commits
fenced by the turn's claim, so a worker that lost the turn's lease cannot add a
second answer, and a resumed turn whose answer had committed ends on it without
asking the model again. Lemma's database being unreachable mid-turn interrupts
the turn, which resumes; it is never recorded as the model failing. Transient
token/status frames go out through one publisher, `infrastructure/live.py`
(the `LiveEvents` port, on the core realtime-channel port's Redis Pub/Sub
adapter); the SSE stream, the web app's live socket and a visitor's page each
subscribe to that one publish and encode its frames (`domain/live_events.py`)
for their own wire. Each SSE connection leases one subscription connection and
releases it on completion, failure, or cancellation.

Migration `0056_agent_surface_bundle_work` arms every active wait. A turn that
was running on the old transport, and a conversation paused on an approval that
was decided but not yet executed, are failed with a message asking the person
to continue; nothing is replayed
([cutover](../operators/reliability.md#cutover-from-the-old-transport-design-13)).

## Main data model

| Table | Meaning |
| --- | --- |
| `agents` | Named prompt, schemas, toolsets, runtime selection, visibility |
| `agent_runtime_profiles` | Organization/user/system model provider configuration and encrypted credentials |
| `agent_host_pairings` | Single-use pairing codes a user authorizes; consuming one deletes the row, so presence is the whole validity check and a replayed code looks like one that never existed |
| `agent_hosts`, `agent_host_harnesses` | Paired Agent Host installations and their harness snapshots |
| `agent_host_commands`, `agent_host_run_leases` | Durable command handout and the single dispatch fence per run |
| `agent_host_sessions` | One row per conversation: the provider session an Agent Host conversation talks to (session, harness, host, the run that bound it), the host's working directory, the instructions digest delivered, the instructions and prompt still pending, and how far into the conversation the session has been sent (`agent_host/control/session_memory`). Was the conversation's `agent_host_provider_session_id` metadata key until migration 0066 |
| `agent_host_run_records` | One row per run: what it decided once and every later context build reads back -- where its commands execute, whether its agent's own shell replaces Lemma's command tools, and the final answer its tool recorded (`agent_host/control/run_records`). Were the run's `execution`, `host_native_commands` and `final_answer` metadata keys until migration 0066 |
| `agent_conversations` | Pod thread, the agent it belongs to (the pod's assistant is a row like any other), parent/subagent and workspace metadata |
| `agent_messages` | User/assistant/tool messages and structured parts: the projection the UI, surfaces, search and the Agent Host read. `run_step_seq` names the run-log step a message came from; nothing reads this table to build model input |
| `agent_runs` | One execution attempt: its kind (`RunKind`, set once by the entry point that started it), status, usage, errors, stop state, harness metadata |
| `agent_run_steps` | The verbatim run log (`domain/run_log`): one row per step the conversation's model history gained, in `seq` order, with its kind (step, compaction, notice, resume, held, folded) and the pydantic-ai messages it added, stored as TEXT so replay hands back the bytes that were sent. Model input is replayed from the latest compaction row onward |
| `agent_pauses` | One row per pausing tool call — the `Pause` aggregate (`domain/pauses`): its kind (question, approval, sign-in, budget, Agent Host permission, wait), status, deadline, resolution, the typed host request or budget, a wait's type, token, wake time and spec, and the one-shot execution claim of an approved tool; a partial unique index allows one PENDING wait per conversation |
| `agent_conversation_waits`, `agent_approval_decisions` | No longer written: kept one release after `agent_pauses` absorbed them (migration 0066) |
| `agent_feedback` | Feedback a run leaves through its tools |

### Repositories

Conversations, runs, messages and pauses are read and written through
`infrastructure/db`, one concrete repository per aggregate, each built from the
unit of work it shares a transaction with:

| Repository | Owns |
| --- | --- |
| `conversations.Conversations` | The conversation row, its status and row lock, the history list, titling's opening texts, the sub-agent tree, and (for now) the metadata key/value writes |
| `runs.Runs` | Starting a run, ending it exactly once (`finish_agent_run`), and the reads about one run |
| `messages.Messages` | Appending a message and reading the transcript |
| `queued_messages.QueuedMessages` | Messages sent while a run was working: counting, claiming, steering, withdrawing |
| `history_reads.HistoryReads` | The runs and run-less messages a prompt is built from |
| `pauses.Pauses` | Every pause: opened with its call, one `pending()` read of what a conversation or run is waiting on, endings written fenced on the status they were read with, the execution claim, and the pending-interactions inbox |
| `calls.Calls` | A call's conversations (by the `call` mark each carries, at any depth), its canvas since the conversation became a call, its earlier connections' transcripts and the relays sent while nobody listened; `contracts/calls` holds the call in a chat and marks it live or not |

There is no port in front of them: each has one implementation, and their
tests run against Postgres. Every turn transaction takes the conversation's row
lock before its run's, the order `Runs.finish_agent_run` documents.

### Use cases

What a person, a work item or another module does to a conversation is a use
case under `application/`: one class per verb, with one public async method,
constructed with exactly the repositories, helpers and other use cases it
calls, and built from a unit of work by its own `build(uow)`. Controllers get
the request-scoped ones from `api/dependencies.py`; work handlers, contracts and
other use cases build the one they need. None is reached through another
object, and none inherits from another.

| Use case | Does |
| --- | --- |
| `conversations/start.StartConversation` | Open a conversation: its agent and the right to run it (`authorize_opening` checks that alone), its kind, where it works -- a GitHub repository the person names is checked through the `ProjectRepositories` port first -- and the server-only facts |
| `conversations/update.UpdateConversation` | Change title, instructions, runtime, client tags, archived |
| `conversations/read.ConversationReads` | The query side: list, get, messages, runs, the pending-interactions inbox, and the oldest open pause of each kind |
| `turns/send_message.SendMessage` | Find or open the conversation, authorize the sender, then admit the message (`typed_in_lemma` only from Lemma's composer) |
| `turns/admit.AdmitMessage` | Under the conversation lock: join the live run, wait behind a pause, or start a run with its turn |
| `turns/follow_up.StartQueuedFollowUp` | The turn owed for what was said while a run ran, or the resume of a pause answered before its run finished pausing |
| `turns/stop.StopConversation` | Stop the run in flight, or close the pause it left, without resuming |
| `turns/withdraw.WithdrawQueuedMessage` | Take back a message no run has read |
| `turns/retry.RetryFailedRun` | A fresh run in place of a failed one |
| `pauses/decide.DecidePause` | A person deciding in Lemma: authorize, resolve, retire the platform's cards |
| `pauses/resolve.ResolvePause` | Record a decision once, queue an approved tool's execution, or reconcile |
| `pauses/reconcile.ReconcileDecision` | Write a decided pause's return exactly once, then resume |
| `pauses/resume.ResumeRun` | Write a pause's return and start the run that replays it, at most once |
| `pauses/supersede.SupersedeStalePauses` | Deny what the person moved past and cancel a wait typed past, in the caller's transaction |
| `agents/manage_runtime_profiles.RuntimeProfileCreation` | Create a model-provider or Agent Host runtime profile (discovery first, then the row) |
| `agents/edit_runtime_profile.AgentRuntimeProfileEditor` | Update, archive and restore a runtime profile |
| `agents/choose_organization_default.OrganizationDefaultService` | Set or clear the model an organization's teammates run on |
| `agents/check_provider.check_saved_provider_connection` | The Models page's "Test connection": list the models, send one message |
| `background/title.ConversationTitleService` | Title a conversation after its first run (first-message title unless a title model is configured) |
| `background/memory_pass.MemoryPass` | After a turn, keep what the person said that is worth remembering |

Each commits where the step it absorbed always did; `StartConversation`,
`UpdateConversation` and `SupersedeStalePauses` ride the caller's transaction.
The steps several share and that do not stand alone -- appending a pause's
return, starting a resume run (`services/pause_resume`), building
the return (`services/conversation_resume_return`), stopping one run
(`services/run_stop`), the access checks (`services/conversation_access`) -- are
in `services/`; what a message carries and the typed-reply vocabulary are pure
and in `domain/` (`turn_admission`, `interaction_reply`).

## Layout

| Layer | What is there |
| --- | --- |
| `domain/` | Pure: entities and value types, the run's resolved runtime (`resolved_runtime`) and the pure steps of runtime resolution (`runtime_choice`), history assembly (`runtime_history`), a provider PATCH (`runtime_provider_patch`), the live frames (`live_events`), a background call's terms (`background`), prompt assembly (the `prompt/` package), and the ports (`ports.py`: `Harness`, `ModelProvider`, `LiveEvents`, `ProjectRepositories`) |
| `application/` | The use cases above; each opens and commits its own unit of work |
| `services/` | Shared steps that never commit on their own. The "one of each": `runtime_resolution.resolve_runtime(request, purpose=...)` is the one chain every model choice goes through (a turn, a title, the memory pass, the vision delegate, compaction); `background_model.BackgroundModel` resolves, builds, meters and runs every non-turn model call through the `ModelProvider` port; `run_session.RunSession` loads what a run works against once (conversation, agent, run, history, runtime, grants) and builds the tools' context for the runner, the resume path, the Agent Host MCP call (`agent_host/relayed_session`, with the runtime and grants cached per lease by grant generation) and the pod MCP server (`pod_tool_context`); the run's briefs are the `context_brief/` package |
| `infrastructure/` | Repositories (`db/`), model construction and vendor quirks (`providers/`, the only place besides the harness that imports pydantic-ai or a vendor SDK), the in-process harness on pydantic-ai (`harness/lemma/`), the harness registry (`harness/registry.py`), the live publisher (`live.py`) and the MCP wire format (`mcp.py`, `mcp_content.py`) |
| `agent_host/` | The Agent Host, a sub-package with its own skeleton: `domain/` (wire models, link frames, permissions, readiness, selections), `link/` (the server's half of the link WebSocket: `session` the connection's lifecycle, `requests` what each request frame means, `wire` the plumbing), `control/` (pairing, dispatch, admission, recovery, host execution, and its two tables), `harness/` (`RemoteHarness`), `mcp.py` (the conversation's tools over the link) and `controllers/`. `api.py` is the only file the rest of the backend imports (`tests/unit/test_agent_host_boundary`) |

Nothing under `services/` or `application/` imports pydantic-ai or a model
vendor SDK; the MCP serving services still import the `mcp` SDK until their own
adapter is consolidated.

## API groups

| Routes | What they do |
| --- | --- |
| `/pods/{pod_id}/agents` | Agent CRUD plus resource permission replacement |
| `/pods/{pod_id}/conversations` | Create/list/read/update, messages, approvals, send, stream, stop; `/repositories` lists the GitHub repositories one can be opened in; `/{id}/runs/{run_id}` reads one run back with the model tokens it used; `/{id}/changes` reads what a repository conversation has changed in its checkout, read-only and without waking its machine (`application/conversations/changes`) |
| `/organizations/{org}/agent-runtime/profiles` | Discover/create model runtime profiles |
| `/me/runtime/agent-hosts...`, `/agent-host/link`, `/agent-host/transfers/{id}`, `/agent-host/runs/{run_id}/blobs/{sha256}` | Agent Host pairing and management; the host's link WebSocket (commands, events, harnesses, Lemma MCP), and the host-authenticated HTTP routes its bulk bytes take instead (file chunks, event images) |
| `/tools/*` | Server-side web search and feedback endpoints used by runtimes |
| `/public/widgets/serve...`, `/pods/{pod}/widgets...` | Render/submit a tool widget and mint an authenticated embed URL |

Starting the pod's own assistant (a conversation with no `agent_name`, or
`pod_default`) is authorized against the pod, not its row
(`services/conversation_access.py`): the row's id is the pod's, and an
AGENT-typed check would hand the resource-owner shortcut to whoever made the
pod. A named function or agent starts it with the pod's `agent.execute`
granted to it (`{"resource_type": "pod", "resource_name": "/"}` -- the grant a
pod link holds), still bounded by the person it runs as. A grant written as
`agent:pod_default:execute` is stored as that same grant
(`core/authorization/assistant_grants.py`). A conversation an automation
starts is titled by the schedule's name when a schedule started it, else by
the agent's display name, so the assistant's reads "Workflow run: Lem", not its
stored id.

## Run lifecycle

```mermaid
stateDiagram-v2
    [*] --> QUEUED: user message committed
    QUEUED --> RUNNING: process_agent_run claims run
    RUNNING --> WAITING_FOR_INPUT: ask-user or approval tool
    WAITING_FOR_INPUT --> QUEUED: answer/decision resumes conversation
    RUNNING --> COMPLETED: final output persisted
    RUNNING --> FAILED: model/tool/runtime error
    QUEUED --> STOPPED: stop before execution
    RUNNING --> STOPPED: cooperative stop
```

The runner loads the run's session (`RunSession.load`), resolves its runtime
through the one chain and its harness (the in-process one in
`infrastructure/harness/lemma`, Agent Host, or a test harness), builds only the
allowed toolsets, creates short UoWs for
message/status transitions, performs model/tool I/O outside them, publishes
realtime frames, and records usage. Tool calls receive a delegated workload
context; destructive operations require a standing grant or session approval.
Agent Host runs are fenced by a per-run lease row, so a host that reconnects
cannot double-dispatch a run already in flight.

Every harness's events pass one place before anything reads them
(`run_event_pump._split_message_event`): reasoning a model wrote into its text
becomes a thought (`core/text/thinking_tags`, which also catches a block the
prompt opened and only `</think>` closes, and on the live stream withdraws what
it showed with a `stream_reset`), and an approval the agent asks for is
preceded by its `message` to the person (`domain/approval_message`), so a run
that stops for one never ends on a half sentence. A provider's tool call ids
are not trusted to be unique: a response is executed and stored with one call
per id (`domain/tool_call_ids`), and a call reusing an id the conversation
already holds is stored under a new one, its return following it
(`RunMessageWriter._unique_call_id`).

Subagents are child conversations with inherited workspace context and reduced
toolsets. Widgets are tool outputs stored in conversation context and served
through signed, purpose-bound embed access.

### A conversation in a GitHub repository

Create takes `repository` (`owner/name`). It is checked as the person opening
the conversation, through the pod's `github` connector -- the account, and the
sandbox rule for a shared one, that the clone will use
(`tools/workspace_cli/github_credential`) -- and then against that account's
installation: it must be on the repository's owner, and then cover every
repository there, or the repository is private (an App's user token reads one
only where the App is installed), or the installation's selection lists it
(`connectors.contracts.github.installation_repository`). Each refusal keeps its
own code; GitHub not answering is a 503, never a pass, and a selection too long
to walk is `GITHUB_REPOSITORY_UNCHECKED`, not "not installed". The listing
shows at most a picker's worth and says `complete: false` past it.
The repository is stored as GitHub spells it, and the conversation's directory
is a worktree of it of its own, `~/lemma/worktrees/{owner}/{repo}/{slug}` on
branch `lemma/{slug}` (`domain/workspace_location`, `domain/project_repo`). A
sub-agent inherits its parent's worktree; a run a webhook started, which is not
stamped at creation, gets one keyed by its conversation id.

Create also takes `ref`, where that branch starts: a branch, a tag, a commit or
`pull/<n>/head` -- the same ref a webhook run gets from its event, so "fix this
pull request" and "build on that branch" open from a person's request as well.
It is held to `project_repo.is_checkout_ref` (no leading `-`, no `..`) and
refused without a `repository`; left out, the worktree starts from the default
branch.

Before the agent's first shell or Python call, the sandbox clones the
repository once per person, at `~/lemma/repos/{owner}/{repo}`, with the
person's token -- or fetches it if it is already there -- and then adds this
conversation's worktree from `origin/<ref>` or `origin/HEAD`
(`tools/workspace_cli/github_project`). A worktree whose directory was lost is
made again on its surviving branch. A failed clone, a failed worktree and a
failed fetch each tell the agent once.

A pull request (`pull/123/head`) is fetched by name into
`origin/pull/123/head`, since a clone does not fetch `refs/pull`, and checked
out from there. A run on a shared pod machine already starts in a directory of
its own (`~/lemma/runs/{agent}/{run}`), and the project goes there instead: a
detached worktree of the same clone, cleared with the run directory by the
machine rather than by the sweep below.

So the clone's objects and `origin/*` are shared, and nothing else is: no
conversation works in another's tree or on another's branch. Conversations from
before worktrees recorded the clone itself as their directory and keep working
there, with the old prompt that tells them it is shared.

A worktree goes when its conversations are finished with it
(`domain/worktree_sweep`): every conversation working in it -- the root and the
sub-agents that share it -- is archived and an hour quiet, or two weeks quiet
whether archived or not, and none has a run going. The hour outlasts the
checkout marker, so a conversation brought back from the archive makes its
worktree again rather than trusting a marker. The sweep
(`tools/workspace_cli/worktree_sweep`) reads the person's conversations across
pods in one workspace, in a short unit of work of its own, and runs after a
repository conversation's checkout -- never waking a sleeping sandbox -- at most
once a day per sandbox. It starts `git worktree remove` in the sandbox and is
not waited on. Without `--force`, git keeps a tree with changes or untracked
files, to be tried again the next day; ignored files (`node_modules`, build
output) go with a clean tree. The branch is never deleted: commits that never
reached GitHub stay in the clone, and a conversation that runs again gets its
worktree made again on its branch. A worktree whose conversations were deleted
with their pod is not swept.

### A run's tokens

`GET /pods/{pod}/conversations/{id}/runs/{run_id}` answers one run of a
conversation the caller may read: status, output, error, and `usage` -- input
tokens (cache reads included), output tokens, cache reads and writes, and the
models, summed over every row the usage ledger holds for the run
(`usage/contracts/run_usage`). A run working through the in-process harness
has a row per request as it streams; an Agent Host run one when it reports at
the end. The conversation's title and the memory kept after the run are left
out (`services/background_model.AFTER_THE_RUN_SOURCES`): they land later, and
the same run would read differently twice. Tokens only -- what they cost is the
organization's bill, read through the usage routes. A sub-agent's run is its
own run, in its own conversation. `last_run_id` on a conversation read names
the latest run; a send's answer names its run as `agent_run_id`.

## Prompt context

Prompts combine a compact pod resource map, the agent's role, reply guidance,
and fragments for its enabled toolsets. Resource authoring details live in
skills. Agent and conversation instructions follow
the static guidance; runtime context and the task list follow those to preserve
the cached prefix. In-process capabilities and Agent Host use the same fragments.

A message answering a line in a channel keeps which lines of the channel it
was handed as background, never what they said, and a member's line written
into a contact's conversation is a mark naming its line, never its words
(`contact_conversations.append_follow_up`). Both are read from the channel's
timeline as the run's history is put together
(`services/channel_background.with_channel_background`, from
`runtime_history.assemble_runtime_history` and for messages steered into a
run), so an edit, a deletion or a forgotten contact reaches every later
prompt; the visitor's page and an export read a follow-up the same way. Only
the runs carried whole get their background -- an older run is reduced to its
requests and answer -- so the read is bounded and moves in elision's blocks.
Every run of a person's conversation is answered one way
(`services/run_answers`, `agent.channel_reply` on `AgentRunFinished`): at the
place of the lines whose words it read, each recorded in
`channel_line_answers` as a turn took it up -- in Lemma under the oldest of
them, on a platform as the agent's line with a delivery there
(`agent_surfaces/contracts/egress.post_answer_at_place`). A run that read
no line answers where its conversation last took one up.

A message the person sends while a run is finishing is steered into it
(`harness/lemma/pending_user_messages`), and the run goes on to answer that
too -- if it is of the run's kind: a note or not alike, and said at the place
the run was asked or at none (`domain/run_places`). Each thread of a group in
Lemma is a place of its own (`lemma:<thread>`, kept on the message's and the
run's metadata), so a line in another thread waits as a platform's message
said elsewhere does. One said elsewhere waits
for the follow-up turn that claims it, which is asked where it was said, and
that turn reads it after the answer of the run it waited for
(`harness/lemma/history_replay`), not above it. The answer it had already
written is then not the run's final answer --
its output is still the last -- but it was an answer: the pydantic-ai node
loop marks it `answered_before_steer` when the request that sent the run on
carries the person's words rather than a retry (`domain/steered_answers`).
`contracts/run_replies` reads up to five of them, and each is a line of its own
ahead of the final answer, in Lemma and on a platform (`run:{run}:{n}`, the
final answer staying `run:{run}`). Such a line rides none of the run's files,
finishes no live stream, and is not sent at all where the run's Slack stream
already shows it.

Three kinds of message belong to no run and still reach the model, placed by
sequence among the runs around them: notifications; what somebody outside
the pod said while a person had them, with whatever they were told instead
(`domain/held_turns`); and what a contact merge copied in from the person's
conversation that lost its seat (`contracts/folded_history`). None is carried
from after the turn being answered, nor, once older runs are cut from the
history, from before what remains of it
(`runtime_history.unattached_message_window`). The copies sit where the merge
put them, after what the kept conversation held then, so each stretch of them
is opened by a notice saying it is another chat's, and closed by one when
anything follows it (a closing notice after everything else would read as the
turn to answer). A copied message is read with no sending time, since its own
is the merge's. They have
their own bound, the newest `MAX_FOLDED_MESSAGES`, apart from the newest
`MAX_UNATTACHED_MESSAGES` of the other two, and the opening notice says when
it left some out (`domain/folded_turns`).

The functions the assistant's map lists leave out any kept from it
(`assistant_invoke` false, see [function](function.md)); it is refused one it
runs by name all the same, so the list and the refusal agree.

Table summaries include primary keys, column types and write constraints,
foreign keys, RLS, and visibility. Column descriptions are available through
table inspection rather than repeated in every prompt. Omission counts mark
truncated inventories and schemas.

The rendered brief is cached in Redis, keyed by the pod's inventory token as
well as the agent, user and brief shape. A model that appears in the brief
declares `__pod_inventory__`, and any committed change to one of its rows
replaces its pod's token (`app/core/infrastructure/db/pod_inventory.py`), so
a table an agent has just created is in the next run's brief rather than one a
TTL later.

### Memory

The four `AGENTS.md` indexes reach every memory-enabled run's brief
(`services/context_brief/memory.py`); how memory is laid out, written and kept
is [agent-memory.md](../../../docs/architecture/agent-memory.md). The brief,
the memory prompts and the file tools' descriptions call the shared scope
"this Lemma", never "pod", because the model repeats them to people.

In a chat other people read, a run leaves out what is kept under the asker's
`/me` unless they allow it (`memory_in_shared_chats`, `PUT
/users/me/shared-chat-memory`): the brief carries only the shared indexes and
the file and memory tools refuse `/me`. The setting is the person's, for every
pod. The shell can still read those files with `lemma files`.

A plugin keeps a block between `<!-- plugin:<slug> -->` and
`<!-- /plugin:<slug> -->` in `/memory/AGENTS.md` and `/me/AGENTS.md`, written
by its own function through the file API. The agent's writes to those two
files -- `pod_write_file` and `pod_edit_file`, and so the memory pass, which
calls the same tool -- are refused unless every complete block in the file now
is in the new text byte for byte (moving it is fine) and no new block appears
(`domain/plugin_memory_blocks.check_blocks_kept`). An opening marker with no
closing one is not a block and locks nothing. The plugin's own writes do not
pass through these tools, so its set-up can still add, replace and remove its
block; nor do `lemma files write` from a workspace or the file API, which this
does not guard.

## Key dependencies

- Pod/identity: tenant, membership, authorization, delegation.
- Datastore/connectors/function: agent-callable resources.
- Workspace: shell, Python, browser, file, and long-lived process sessions.
- Usage: reserve and record model cost.
- Agent surfaces: surface context and platform tools; this dependency is
  currently bidirectional.

## Tests and operations

The test suite covers tool assembly, messages, approvals, cancellation,
runtime profiles, Agent Host dispatch, MCP, widgets, usage, subagents, and
mocked/real harness paths. This module carries the largest orchestration classes
in the backend; their size and cross-module coupling are held flat by the
`make architecture` ratchet rather than reduced.
