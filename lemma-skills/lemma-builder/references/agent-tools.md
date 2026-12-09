# Agent interaction, voice & approval tools

These are the tools an agent calls **at runtime to interact with the user** — ask a
question, show something, request approval for a privileged action, speak, or listen.
They are distinct from the builder-facing Toolsets table in `agents.md`: that table says
*which* toolsets to enable on an agent; this doc says *how those tools behave* and how a
UI handles their round-trip.

Three toolsets carry them, and only one of them is a decision:

| Toolset | Tools | On by default? |
| --- | --- | --- |
| `USER_INTERACTION` | `ask_user`, `display_resource`, `request_approval` | **always on** — withholding `request_approval` doesn't make an agent safer, it removes the seam where a human gets to say no |
| `WAIT` | `wait_for` | **always on**, sub-agents included |
| `SPEECH` | `say`, `listen`, `list_voices` | **declared** — put `"SPEECH"` in the agent's `toolsets` |

(Only the pod's default assistant hides some of these behind `search_tools`; an agent
you build has every tool it holds in view.)

Every tool returns at least `{ success, message?, error? }` (errors are non-fatal — a
failed tool returns `success:false` with `error`, it does not crash the run); the
tool-specific fields are listed per tool below.

> Grant-checked actions are still scoped to the resources the agent holds grants for,
> and to what the invoking person could do themselves (`agents.md` → Workload grants).
> A **sub-agent** keeps `USER_INTERACTION` and `WAIT`; it is refused `MESSAGING` and
> `SUBAGENTS`.

---

## How they reach the user (the surface matrix)

The same tool call renders differently depending on where the conversation runs. The
agent does not branch on this — it calls the tool the same way everywhere; the backend
delivers it per surface.

| Tool | Web app / custom app | Slack | Teams | Telegram / WhatsApp | Email (Resend) |
| --- | --- | --- | --- | --- | --- |
| `ask_user` | card rendered from the tool call | **native tappable options** (Block Kit) | **native** (Adaptive Card) | **native** (inline keyboard / reply buttons) | question goes into the one reply; the person **answers by replying** and the run resumes |
| `request_approval` | approval card | **native Approve / Deny** (+ Approve-for-session when the call carries permissions) | **native** | **native** | in the one reply; an emailed decision resolves it |
| `display_resource` (FILE) | rendered from the tool result | native attachment, link over the size cap | **always a link** — Teams has no outbound file upload | native attachment, link over the cap | **attached to the one reply**, download link over the cap |
| `display_resource` (WIDGET) | embedded iframe | link to the served widget | link | link | **not carried** — the tool says so; write the link into the reply yourself |
| `display_resource` (TABLE/AGENT/…) | inline resource view | link/summary | link/summary | link/summary | **not carried** — same |
| `say` | audio player | **native voice note** (MP3) | MP3 audio | **native voice note** (OGG voice bubble) | not available — don't call it |
| `wait_for` | conversation reads as waiting until it resolves | same — nothing is asked of the user | same | same | works, but see the 24h cap below |

Native rendering is **first, with a formatted-text fallback**: a platform with no native
support — or a native render that fails — gets a formatted prompt rather than nothing.

Ground truth: `agent_surfaces/platforms/platform_capabilities.py` (per-platform
capabilities) and `agent/infrastructure/tools/user_interaction/tools.py`
(`_maybe_deliver_to_surface`).

**Email delivers exactly one message per turn** (`DeliveryCardinality.ONE`). Everything
the agent produces this turn is composed into a single reply and sent when the turn ends,
so a file becomes an *attachment on that reply* rather than a second send, nothing written
mid-turn goes out separately, and a question is a whole round trip through somebody's
inbox — ask when the answer changes what you do, otherwise decide and say what you
assumed. A resource that cannot ride along (a widget, a table view) comes back with the
tool telling the model so, instead of a cheerful "ready for display" nobody sees.

## The pause / resume model

`ask_user`, `request_approval`, and `wait_for` are **pausing** tools. When the agent calls
one, the in-process run ends cleanly and the **conversation flips to `WAITING`** (the
pending tool call is persisted). When it resolves, the backend synthesizes the tool's
return value and starts a **fresh run** that resumes from history — the agent sees the
result as that tool's return and continues.

What differs is *who resolves it*. `ask_user` and `request_approval` wait on a person, so
they stay `WAITING` until someone answers. `wait_for` resolves itself — when its timer
elapses, when the process it names exits, or when the child run it names finishes — and
needs nobody. Both take the same path back into the run.

A **remote harness** (an agent running on Agent Host rather than in-process) reaches
these tools over MCP and cannot end its own turn from inside a tool call. It doesn't need
to: the call is **parked**, not refused — it returns `success:true` with a
`parked_tool_call_id`, and the harness bridge holds the MCP response open until the
person answers on whichever surface they're using. There is no prose fallback to design
around any more; the question still renders as a real interaction card with its options
and native buttons.

`display_resource`, `say`, and `listen` do **not** pause — they return immediately.

`channel_post` does **not** pause either, and that catches people out, because it
*looks* like asking a question. It reaches a pod member who is **not** in this
conversation and returns straight away; their answer never arrives as a tool return. It
comes back by a different route — they answer the line in their inbox in Lemma, or tell
their own agent, which records it with `answer_question` under their own permissions.

So an agent that needs answers sends every message it needs (with `wants_answer`), says
who it is waiting on, and **ends the turn**. It must not `wait_for` them and must not
poll: when the **last** outstanding answer is recorded, the backend starts a *fresh turn*
in the asking conversation on its own, and the agent reads what everyone said with
`channel_read(asked_by_me=True)` there. (Waiting for the last rather than the first is
deliberate — an agent that asked four people would otherwise replay the whole
conversation four times to learn "three still pending" three times over.)

An agent already in a `wait_for` for something else is not left asleep: an arriving
answer resolves the pause and wakes the run early with `woke_because='ANSWERED'`.
Ending the turn is still the default, because every wake replays the whole
conversation and a turn that simply ended does not. Compare:

| | Who it reaches | Pauses the run | Where the answer lands |
| --- | --- | --- | --- |
| `ask_user` | the person already in this conversation | yes | back in this run, as the tool's return |
| `channel_post` | any pod member, wherever they are | **no** | on the line in their channel — a new turn starts once the last one is answered, read with `channel_read(asked_by_me=True)` |

`to` takes a **pod member id, user id, or email address** — a human name does not
resolve. Without `wants_answer` it is news: nothing comes back.

It is a line in the person's own channel in Lemma; how they hear of it — a push to the
chat app or email they chose — is the channel's to decide, not the agent's.
`list_pod_members` reports each member's `reachable_on` for information. `wants_answer`
asks one person, so it is refused together with `channel_id`.

`MESSAGING` is on for every top-level agent (and refused to sub-agents); holding it is
the whole grant. Being always on is not the same as being used: an agent that should
chase people needs its instruction to say so. Every
delivered message names both the agent and the human whose authority the run carries — the
recipient sees the pod's bot and extends it the trust they extend to Lemma, so an
unattributed message would be a phishing primitive.

---

## `ask_user`

Ask one or more multiple-choice questions and wait for the answers. Use it for a choice
among known options. For free-form or multi-field input, ask clearly in prose and end
the turn so the user's next message can answer.

**Request**

```jsonc
{
  "questions": [
    {
      "header": "Environment",            // short label; also the answer key
      "question": "Which environment should I deploy to?",
      "options": [
        { "label": "Staging", "description": "safe, resets nightly", "recommended": true, "icon": "🧪" },
        { "label": "Production", "description": "live traffic", "icon": "🚀" }
      ],
      "multi_select": false               // optional, default false
    }
  ]
}
```

- 2–4 `options` per question. The client **always** adds an "Other" free-form choice —
  do not add one yourself.
- `recommended: true` highlights your suggested option.
- `icon` is an optional single emoji shown before the option's label. Omit it when no
  glyph genuinely fits.

**Response** — `{ success, message?, error?, answers }`. `answers` is keyed by each
question's `header`; each value is the chosen `label`(s) or the custom "Other" text:

```jsonc
{ "success": true, "answers": { "Environment": "Staging" } }
```

---

## `display_resource`

Show a user-facing resource or a rich interaction instead of prose. One tool, many
`type`s.

**Request**

| Field | Type | Applies to | Notes |
| --- | --- | --- | --- |
| `type` | enum | all | `BROWSER`, `FILE`, `TABLE`, `AGENT`, `FUNCTION`, `WORKFLOW`, `APP`, `SCHEDULE`, `WIDGET` |
| `name` | string? | resource types | unique pod resource name; omit to show all of that type |
| `path` | string? | FILE, WIDGET | full pod-visible path (e.g. `/me/reports/q3.pdf`); never a path on the machine (`/tmp`, `/home/user`, `/Users`). For a WIDGET, the pod file holding its HTML — the preferred form, since correcting the widget is then an edit to that file |
| `public_url` | string? | WIDGET | absolute http(s) URL to embed/open |
| `content` | string? | WIDGET | inline HTML fragment: raw markup, body-level tags only, frozen in this call; a standalone SVG is a pod file shown with `type=FILE` |
| `data` | any? | WIDGET | JSON the widget reads as `lemma.data` (with `path`/`content`, not `public_url`; ≤64 KB — one record's worth, not a table) |
| `loading_messages` | string[]? | WIDGET | ≤4, shown while the widget renders |
| `fallback` | string? | WIDGET | 1–2 plain-text lines (≤600 chars) for chat apps that cannot draw it — write one for every widget |
| `filters` | RecordFilter[]? | TABLE | `[{ field, op, value }]` — record-API shape |
| `query` | string? | TABLE | read-only SQL, RLS-disabled tables only; mutually exclusive with `filters` |

Validity (enforced in the tool body, returned as `success:false`/`error`, not a hard
failure): BROWSER takes only `type`; `path` is FILE/WIDGET-only; `public_url`/`content`/
`data`/`loading_messages` are WIDGET-only; a WIDGET needs **exactly one** of
`path`/`content`/`public_url`; `filters`/`query` are TABLE-only and not both; `filters` needs
`name`.

**Per-type, in one line each:**

- `BROWSER` — returns the short-lived URL of the same browser the agent drives with
  browser CLI commands (`type` only).
- `FILE` — show a pod file (`path`). Copy deliverables from the machine first
  (`sync_files`, or `lemma files upload`).
- `TABLE` — show a datastore table; `name` + optional `filters` (omit `name` to list all
  tables).
- `AGENT`/`FUNCTION`/`WORKFLOW`/`APP`/`SCHEDULE` — show that pod resource (or all of the
  type). Use this after creating/updating a resource instead of only saying you did.
- `WIDGET` — the default for an answer with structure or visual hierarchy beyond
  short prose: several values/records, statuses, steps, comparisons, a timeline,
  compact table, preview, or chart. Write its HTML with `pod_write_file`
  (`/me/c/<date>/<name>.html`) and display that `path`. The page already carries the
  widget tokens and `window.lemma`; load `lemma-widget` for a design of its own.
  A widget's buttons act as the person viewing it, after this run is over.
  Inline widgets are lightweight plain HTML/CSS/JS or SVG and are display-only; use
  a Vite app when the UI needs React, routing, or substantial application state.

**Response** — `{ success, message?, error?, app?, url?, expires_at? }` (`url`/
`expires_at` populate for displayed apps).

---

## `request_approval`

A higher-order gate: ask the user to approve running a tool you lack permission for, then
run it **with the user's authority**. Call it when one of your calls fails with a
permission error (403) or when an action plainly needs the user's say-so (deleting data,
sending email, a privileged command).

**Arguments** (flat, not a nested request object):

| Arg | Type | Notes |
| --- | --- | --- |
| `tool_name` | string | the tool to run on approval (must be one you already have), e.g. `exec_command`, `execute_python`, `pod_write_record` |
| `args` | object | the **complete** arguments for that tool — state everything, don't rely on prior context |
| `title` | string | concise card title |
| `reason` | string? | why this needs approval |
| `message` | string? | the whole reply shown above the card: what was done, what this does, why |
| `payload` | object? | extra structured detail for rendering/audit |
| `permission_ids` | string[]? | copied from the refused call's `approval.permission_ids`, for display only — what an approval allows comes from the refusal the server recorded |

**Response** — `{ success, message?, error?, decision, executed, result, response }`:

- `decision` — `APPROVE_ONCE`, `APPROVE_FOR_SESSION`, or `DENY`.
- `executed` — `true` only when approved and the wrapped tool ran.
- `result` — the wrapped tool's result (run as the user; for CLI/python in a fresh
  session on the machine, minted with the user's token in the same working directory).
- On `DENY`, nothing runs (`executed:false`).

Pausing tool (conversation → `WAITING`), same resume flow as `ask_user`.

---

## `wait_for`

Suspends the current turn and picks it up when there is a reason to, in the same
conversation with the same history. Gate: the `WAIT` toolset. It is the **only** way an
agent waits — there is no sleep, and polling a tool in a loop is the thing it replaces.

Name exactly one target:

```jsonc
{
  "reason": "waiting for the nightly build",      // shown to the user while waiting
  "seconds": 900,                                 // a plain gap; under 30 is rejected, over 86400 clamped
  "process_id": "abc",                            // ...or an exec_command process
  "subagent_run_id": "01f0...",                   // ...or a delegate child run (subagent_run_ids: up to 16)
  "max_seconds": 3600,                            // ceiling for the latter two (default 15 min)
  "note_to_self": "post the result to #eng"       // handed back verbatim on wake
}
```

A process wait keeps its machine awake, because the running process is what holds it.
Across a plain `seconds` wait nothing is holding it, so the machine may be paused —
background processes stop, though files in `~` survive.

**No record waits.** Waking on a row changing is deliberately not offered — see the
trigger-or-wait rule in `schedules-and-triggers.md`.

**Waking proves nothing succeeded.** `woke_because` says which of `TIMER`,
`TARGET_FINISHED`, `DEADLINE`, `TARGET_GONE`, `TARGET_NEEDS_INPUT`,
`TARGET_UNREADABLE`, `ANSWERED` or `CANCELLED` ended the wait. A process
that finished may have failed, and a timer elapsing says nothing at all:
that is all it means. An agent that treats a wake as confirmation will act on something
that never occurred — prompt it to re-check.

Four constraints worth designing around:

- **Duration should come from the wait, not from habit.** Each wake replays the entire
  conversation, so a poll loop is the expensive way to wait. One sleep sized to the job
  beats several short ones. Below 30s the call is rejected rather than clamped — asking
  for a few seconds means the agent has mistaken this for `sleep()`.
- **The machine may not survive a `seconds` wait.** Nothing holds it, so it can be
  paused during the sleep: files in the home directory persist, but background
  processes, `/tmp` and the shell's cwd are gone on wake. Anything another run or a
  person needs belongs in the pod. (A `process_id` wait keeps it: the running process
  holds it.)
- **24 hours, hard.** Partly because each wake replays the whole conversation, and partly
  because `reply_window_hours` is real — an agent that sleeps past a platform's reply
  window (WhatsApp's 24h rule) cannot deliver its own result on the surface it was asked
  on.
- **Sub-agents have it too.** A child running a long build or test suite waits on it
  durably; the parent's own wait on that child is a row, not a held tool call.

Don't use it to wait on a person — ask them and end the turn; their reply starts a fresh
run on its own.

---

## `say` / `listen` (speech)

`say` speaks a reply; `listen` transcribes a voice note. **Text is the default reply
modality** — only `say` when a spoken reply is genuinely wanted (e.g. the user sent a
voice note and expects one back).

**`say`** — request `{ text, output_file_path?, language?, voice? }` → `{ success, message?, error?,
audio_file_path }`. `text` is at most 2000 characters. Pass `language` (BCP-47) whenever
the text is not English. `voice` is a full voice name from `list_voices`
(`aura-2-andromeda-en`); omit it and one is chosen for `language`. `output_file_path`
defaults to `/me/speech/<id>.<ogg|mp3>`, the format chosen for where it is going. Delivery is
automatic: a native voice note on chat surfaces (OGG voice bubble on Telegram/WhatsApp,
MP3 audio on Slack/others) and an audio player on the web app; the audio is also saved to
the pod datastore.

**`listen`** — request `{ file_path, language? }` → `{ success, message?, error?,
transcript, detected_language?, duration_seconds? }`. `file_path` is a pod path (e.g.
`/me/telegram/voice.ogg`) or a path on the machine. Common formats (OGG/Opus, MP3,
M4A/AAC, WAV, FLAC, WebM) work directly. A voice note the person sends on a chat surface
is **already transcribed** before it reaches the agent — `listen` is for audio the agent
went and found, not for that.

**Behavior rules (the agent must follow these):**

- After `say`, the spoken audio **is** the reply. Do not also write the same words as a
  text message (that duplicates it); a separate text line is fine only if it says
  something *different* (a caption, a link). Assume the user receives and can play it.
- After `listen`, the transcript is for the agent's understanding — act on it. Do **not**
  paste, echo, or rewrite the transcript back ("You said: …").

(These are enforced in the SPEECH capability prompt + the `say`/`listen` tool
descriptions, so any agent with the toolset gets them.)

---

## Building a custom renderer

The current `<lemma-agent-thread>` web component covers the message list, composer,
streaming state, and final reply, but renders tool activity generically. React hooks
(`useConversationMessages`) expose the raw message stream; they do not supply rich
`ask_user`/`request_approval` cards or widget embeds. Build those interaction views in
the product frontend or a custom renderer using this contract:

**1. Read the message stream.** A single assistant turn emits several `role:"assistant"`
messages split by `kind`: `thinking`, `tool_call`, `tool_return`, `notification`, `text`
(the user-facing answer is the `text` message with `metadata.is_final_answer === true` —
see the "one gotcha" in `app-recipes/agent-chat.md`). Each interaction tool appears as a
`tool_call` message (tool name + args, matching the request schemas above) paired with a
`tool_return` message (the response object above). Render from those.

- `display_resource` → render from the `tool_return` (e.g. a FILE card from the resolved
  path, a TABLE view, or — for WIDGET — an embedded iframe, below).
- `say` → render an `<audio>` player from `audio_file_path` (resolve it to a playable URL
  via the SDK files API / file-URL tool). Playback is user-initiated.

**2. Render pending interactions while the conversation is `WAITING`.** When `ask_user` or
`request_approval` pauses, list the pending calls and submit the user's decision:

```http
GET  /pods/{pod_id}/conversations/{conversation_id}/approvals
        # operation agent.conversation.approval.list
        # → pending request_approval AND ask_user tool calls (as messages)

POST /pods/{pod_id}/conversations/{conversation_id}/approvals/{approval_id}/decision
        # operation agent.conversation.approval.resolve
        # body: { "decision": "APPROVE_ONCE" | "APPROVE_FOR_SESSION" | "DENY",
        #         "response": { ... } }     # ask_user answers go under response.answers
        # → records the decision and starts a fresh run that resumes the agent
```

For `ask_user`, put the chosen answers in `response.answers` (keyed by question header).
For an approved `request_approval`, the wrapped tool runs as the user during resume.

**3. Embed widgets.** Mint a short-lived embed URL and load it in an iframe:

```http
POST /pods/{pod_id}/widgets/{conversation_id}/{tool_call_id}/embed-token
        # operation widget.embed_token → { "url": "https://api…/public/widgets/serve/…?token=…" }
```

---

## See also

- Which toolsets to enable + grants → `agents.md`
- How chat/email delivery works per platform → `surfaces.md`
- Authoring widgets → `lemma-widget/SKILL.md`
- Agent chat UI + raw message shape → `app-recipes/agent-chat.md`
