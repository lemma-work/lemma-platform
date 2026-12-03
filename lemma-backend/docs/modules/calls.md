# Calls module

## Purpose

`app/modules/calls` holds live voice calls between a person and a pod agent.
A call is held in a conversation -- the chat it was started from, or a new one
when it was started from nowhere -- so the call, the agent's work and the
transcript are one chat. A separate voice model does the talking; behind it,
a **coordinator** decides what each finished turn becomes and what the team's
results become on the way back (see [Coordinators](#coordinators)). By
default that is the conversation's agent: it hears what the person says as
messages, hands work to sub-agents, decides what the voice says, and shows
things on the call's **canvas**. The module owns the socket, the voice and the
turn; everything the agents do is the agent module's ordinary runs.

The module owns no tables. A call's record is its conversation, marked in the
conversation's metadata (`agent/domain/calls.py`): the mark says which call it
is, whether a socket holds it right now (`live`), when the conversation became
a call (`since`), and how long it has been held over all its connections. Its
sub-agents carry the mark too, at any depth; its canvas is the canvas tool
calls across all of them since the conversation became a call; its transcript
is written into the conversation as the call goes.

## Runtime contributions and API

| Route | Behavior |
| --- | --- |
| `GET /pods/{pod_id}/calls/config` | Which voice engines this server has keys for, the configured default first |
| `POST /pods/{pod_id}/calls` | Open a call: in `conversation_id` (the caller's own chat, picked up again if a call was held there before), or in a new conversation with `agent_name` or the pod's default agent, its model pinned when `CALL_COORDINATOR_MODEL` is set. Refused (422) when the caller cannot run the model the coordinator would run on, with the reason a turn would give |
| `WS /pods/{pod_id}/calls/{call_id}/socket` | Hold the call (below). Authenticates itself like the pod live socket; only the person who owns the conversation may hold it |

## The socket

Binary frames carry audio: the caller's microphone up (16 kHz, 16-bit mono
PCM), the voice down at the rate the `ready` frame names. Text frames are JSON.

| Direction | Frame | Meaning |
| --- | --- | --- |
| up | `start` | First frame: `teammate`, `pod`, `context` (the pod and the chat, for the voice), optional `engine`, `coordinator` (`agent` / `decision`), `muted` |
| up | `mute`, `text`, `end` | Mute the microphone; a typed turn; hang up |
| up | `canvas.focus` | The person paged to an item; the voice is told what they see |
| up | `canvas.render_failed` | An item could not draw; the coordinator is told, once per item and never for one replayed from before, so it can show a corrected one |
| down | `ready` | The voice is connected: `engine`, `coordinator`, `sample_rate` |
| down | `transcript` | `speaker` (`caller` / `voice`), `text`, `final` |
| down | `clear` | The caller cut in: drop queued audio |
| down | `canvas.item` | Something shown on the canvas: the tool call that showed it, from the coordinator or a sub-agent; `replay` on reconnect |
| down | `work` | Whether anyone in the call -- the coordinator or a sub-agent -- has a run going |
| down | `notice` | Something the person should see: a request the team cannot take, a run that failed |
| down | `ended` | The call ended, with a reason when it was not the caller |

Close codes: 4401 unauthenticated, 4403 no pod access, 4404 not this person's
call, 4429 too many calls at once (`CALLS_PER_USER`, across replicas) or the
call's time used up, 4503 the voice engine could not start or the person's
budget is spent.

## How a call runs

```mermaid
flowchart LR
  C[Caller socket] <--> S[CallSession]
  S <--> E{{Voice engine}}
  S -- finished turn --> K{Coordinator}
  K -- agent: gate, then a turn --> A[(The chat: coordinator run)]
  A -- delegate / steer --> W[(Tasks: sub-agents)]
  K -- decision: route to a task --> W
  A & W -- tool calls and run state on their streams --> S
  S -- facts, the task board, relays --> E
```

- **Voice engines** (`infrastructure/engines/`) turn a provider into one event
  vocabulary (`domain/voice.py`): `gemini_live` (Gemini Live over its
  WebSocket, resumed across its connection limit, with notes kept across a
  reconnect; a Gemini API key, or Vertex AI as the server's service account),
  `openai_realtime` (OpenAI's realtime model, the mini one by default), and
  `cascade` (Deepgram Flux speech-to-text, which also decides when a turn
  ended, a Lemma model through the agent module's runtime, and Deepgram Aura
  text-to-speech).
- **The coordinator** (`services/coordinator.py`) takes each finished turn
  and each finished task's report; see [Coordinators](#coordinators). Turns it
  keeps from the team ride along with the next turn that reaches it, labelled
  as what they are: said on the call, not sent to the team.
- **The task board** (`domain/board.py`) lists each task the team was given --
  what it is (its brief's first line), whether it is working, the start of its
  report -- and the voice is told it whenever it changes, so "is it done?" and
  "what did it find?" are answered at voice latency. The coordinator's routing
  reads it too, so a status question it answers stays with the voice. A task is
  a sub-agent the coordinator delegated (`services/tasks.py` reads the
  `delegate` call and return) or a worker the call opened; a sub-agent's own
  sub-agents are not tasks of the call. When nothing in the call runs, no task
  is shown working, whatever frames were lost.
- **What the voice is told** (`services/narration.py`) is only what the call
  has established: a request was passed on (and only then may the voice say it
  is in hand), the team is working or nothing is running, a run failed and
  why, a run finished without relaying anything (with its last words), what is
  on the screen. A request the team cannot take is said once, shown on the
  screen and written into the conversation.
- **Relays and the canvas** are read off the conversations' own event streams
  (`services/agents.py`): `relay_to_voice` from the coordinator, and
  `display_resource` from anyone in the call. A relay is either known to the
  voice at once or queued on the floor (`domain/floor.py`) until both sides
  pause; an urgent one waits for the caller at most 20 seconds. The module
  never relies on a provider's own "when idle" scheduling.

## Coordinators

What stands between the voice and the work, chosen per call by the `start`
frame's `coordinator`, else `CALL_COORDINATOR`. Both keep the voice to
talking: it never decides to start work and never calls a tool.

**`agent`** (`services/agent_coordinator.py`, the default):

- **The gate** (`services/gate.py`) asks one interactive decision per finished
  turn: conversation for the voice alone, or work for the team. Anything short
  of a confident "conversation" is work. It stays a yes/no question on purpose:
  which work a turn belongs to is the coordinator agent's call, made with the
  whole call in view.
- **Turns** are messages in the call's conversation, so a turn that arrives
  mid-run steers that run.
- **The coordinator's brief** goes in the run's context while the call is live
  (`agent/domain/calls.coordinator_brief`), and its `relay_to_voice` tool is
  attached only then: a chat a call happened in reads as itself again once the
  call ends. It is told to relay a status for every turn, and to route rather
  than work: every request that needs a tool goes to a sub-agent with
  `delegate(wait="none")`, so its run slot frees at once and later turns are
  not held behind it.
- **A lone short report** is said without it. When a sub-agent's report is
  delivered into a live call's coordinator, nothing else in the call is
  working, and the report fits a spoken headline (`MAX_VOICED_CHARS`), the
  delivery marks it (`VOICED_KEY`) and leads it with a note that the person
  already heard it; the call says it at the next pause, and the coordinator
  relays only what it leaves out. Decided once, at delivery
  (`agent/services/subagent_result_delivery`), so the call and the coordinator
  never both say it.

**`decision`** (`services/decision_coordinator.py`): no agent in the middle.

- Each turn is one decision with two questions (`services/decision_questions.py`):
  what it is (`voice`, `existing` task, `new` task, `clarify`) and which task.
  A new task is a worker conversation under the call's (`open_call_worker`),
  followed before it is given the request; work for a task is a message in its
  conversation (`speak_into_worker`). Workers report to nobody: the call reads
  their results off their streams.
- When a task reports, a second decision says whether it is said at the next
  pause, only known to the voice, or dropped as nothing new. A failure is said
  at once without asking.
- Unsure answers lean the way that loses nothing: not confidently
  conversation is work; work with no confident task is asked about when it
  could go to more than one, and a new task when there is none; a report with
  no confident verdict is known to the voice; a decision that cannot be had
  opens a task, or says the report.

What the second gives up is an editor: reports reach the voice as each task
wrote them, and "that" or "the other one" is resolved by a one-shot decision
rather than an agent that read the call. What it gains is a model step each
way. It is there to compare the two on real calls.

## Connections

A call outlives its connections. One holds it at a time (`services/lease.py`,
Redis): a reconnect -- a dropped network, a second tab -- takes the call, the
old session ends, and the new one waits briefly for the old to write its
transcript before reading the call back. On connect the session subscribes
first, then reads back what a gap could have lost: the canvas (replayed, and
the voice told what the screen shows), relays sent while nobody listened, and
whether anything is still running. The voice is briefed with what was said on
the call before. The call's time limit and the person's budget hold across
connections.

A session's loops are supervised: one that fails ends the call with a reason,
its own tasks are finished or cancelled before it is over, and every step of
winding down runs whatever the step before did. A call nothing was said in is
archived when it ends.

## The canvas

The canvas is not a tool of its own. Everything any run in the call shows with
`display_resource` -- the coordinator's and every sub-agent's -- is on it, in the
order it was shown, so an item reads the same on the call screen, in the
conversation afterwards and on any surface.

- Visuals given as data use the widget library's `show` widgets
  (`/skills/lemma-widget/library/show/`): `diagram` (Mermaid), `chart` (a
  Vega-Lite spec), `note` (markdown) and `image` (an https URL).
- The voice is told about an item by its `fallback`, the plain-text line every
  surface that cannot render gets.
- A widget that cannot draw reports it through the widget kit (`lemma.fail`,
  and any uncaught error) as a `lemma-widget-error` message to its frame; the
  call screen sends it up the socket, and the coordinator is told once per item.

## Configuration

`CallsSettings` in `config.py`; see [configuration](../../../docs/configuration.md#calls).

## Tests and operations

Unit tests cover the floor, PCM conversion, the cascade's turn (drafting
early, barge-in, what the talker is told it said) against scripted Deepgram
and model stand-ins, Gemini's frames, the agents' stream reading (working
across sub-agents, failed and silent runs, tasks and their reports, reports
the call says itself), the gate, the task board, the decision coordinator's
routing and report verdicts, and the session end to end against a scripted
caller, voice, agents and coordinator (what the voice is told, the
transcript as the call goes, a failing loop, a call held elsewhere). E2e tests
open calls over HTTP against a real database: in a chat, refused in another
person's chat or a sub-agent's, refused on a runtime the caller cannot run,
and what a resumed call reads back. The agent module's
`test_call_reports_and_workers_e2e.py` covers which delivered reports a call
says itself, and the workers a decision-coordinated call opens.

`calls.socket.ended.observed` carries the caller's audio seconds, caller turns
and voice lines, so a call that "stopped answering" says whether audio stopped
arriving or turns stopped being heard.
