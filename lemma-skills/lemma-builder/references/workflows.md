# Workflows

Workflows are resumable playbooks that orchestrate **functions, agents, and humans**
in one graph. This is the pod's process layer and its human-agent collaboration
layer: FORM nodes are assigned to pod members, so a single run can move work between
deterministic code, LLM judgment, and human decisions — with durable state and
history throughout. Where an agent *decides at runtime* who to call, a workflow is the
**fixed graph you control**: deterministic order, durable run context, retries.

Reach for a workflow when humans need to **see progress, approve, or be assigned
steps**, or when code + agents + humans interleave in a durable, observable sequence
(pod-model heuristics #2, #5) — not for a lone function call. And keep the graph
minimal: one `AGENT` node should do a whole cohesive judgment and return rich
`output_schema`, never be the first link of an agent→agent chain (heuristic #1).

> Grounds in `pod-model.md` (the automation layer — the process tier above functions
> and agents). This is the build + CLI view; the `lemma-user` skill is the operator
> view of starting runs and clearing form queues.

## The model, for workflows

A workflow is a graph; a **run** is one execution with a durable context. The pod-model
rules that matter here are about *whose identity each step runs under* and *how that
scopes data*:

- **Every run has one delegated identity.** Who that is depends on how the run
  started:
  - `workflows run` — the human who called it.
  - A **`TIME`** or **`WEBHOOK`** schedule — the schedule's configured user.
  - A **`DATASTORE`** schedule on an **RLS** table — the **owner of the row that
    changed**, not the schedule's creator (unless the schedule sets
    `run_as: "SCHEDULE_OWNER"`).
  - A **`DATASTORE`** schedule on a **shared** table, a batched bulk-write fire, or
    a row nobody in the pod owns — the schedule's creator.

  **`FUNCTION` and `AGENT` nodes run as that identity** — they are workloads
  delegated to the run owner, exactly like a directly invoked function or agent.
  So on an RLS table a node reads only the **run owner's** rows and stamps writes
  with **their** id; `/me` is the run owner's tree; a connector call goes through
  the run owner's connected account. A `FUNCTION`/`AGENT` node never sees more
  rows than the run owner would.

  Plan RLS around both directions of that: a workflow that must read *all*
  members' rows needs **shared** tables (see `tables.md`) — but a workflow that
  should run *as each member, over their own rows* wants an **RLS** table plus a
  `DATASTORE` trigger, which is the per-user agentic pattern in
  `app-recipes/rls-table.md`.
- **Zero access by default still applies — per node's workload.** A `FUNCTION` node's
  function and an `AGENT` node's agent each need their **own** name-based grants for
  the tables/files/connectors they touch; the workflow does not lend them access. A
  missing grant surfaces as `MISSING_WORKLOAD_RESOURCE_GRANT` on that node. Grant
  every callee, then wire it into the graph.
- **And the run owner is the ceiling.** Each node does the intersection of the
  callee's grants and *the run owner's own access* — so a run started by a `VIEWER`
  (or a `DATASTORE` fire on a row owned by one) fails the write nodes with
  `DELEGATION_EXCEEDS_INVOKER` no matter how the callee is granted. When a workflow
  must write on behalf of people who only read, start it from a schedule owned by
  someone who can write, or a FORM step that hands the write to a member who can.
- **`FORM` nodes are the human tier.** A FORM is assigned to a specific **pod member**
  and waits for *their* submission — gated by pod membership/role, not by workload
  grants. This is how a run hands a decision to a person.

So routing/data flow is governed by JMESPath over the run context (below), but *who
can read/write what* at each node is still the delegated-identity + zero-default-grant
model from `pod-model.md`.

> Scaffold a working FORM→END graph with `lemma workflows init intake`, then extend
> it. Run `lemma workflows validate ./my-pod/workflows/intake` (entry node, edge
> endpoints, END, agent/function targets) before importing.

## Core Concepts

- **Definition**: named graph — `nodes`, `edges`, `start`, description. Graphs are validated at save time (single entry node, no dangling edges/rule targets, reachable nodes, compilable expressions); invalid graphs are rejected with the full issue list.
- **Run**: one execution. Carries status, current node, run context, step history, and `active_wait` (what it's waiting on) whenever it is suspended — on a person (`WAITING`) or on platform work (still `RUNNING`).
- **Cap concurrency** with `max_concurrent_runs` (1–1000; unset is no limit) on the workflow. A run started past it waits its turn as a `QUEUED` wait instead of failing.
- **Name the runs** with `run_title` on the workflow: up to four JMESPath expressions over the run context, joined with ` · ` — `"run_title": ["intake.candidate_name", "intake.role"]`. Every run list and the in-progress board show it, so set it on any workflow whose runs take days or pass between people; without it they all read "Waiting on a person". It is evaluated on every read, so a part filled in by a later form appears once that form is answered, and editing it retitles runs already in flight.
- **Runs have no arbitrary start input object.** `workflows run` creates the run; if the entry node is a FORM, `--data` submits that entry form. Trigger payloads (schedule/event/datastore) are injected by the platform under `start.*`.
- **Run context** (what every expression resolves against):
  - `<node_id>.<field>` — output of any executed node (form fields, agent output, function result)
  - `start.payload.*`, `start.metadata.*`, `start.llm_output.*` — trigger data, only on triggered runs (manual runs have no `start`)
  - `loop.item`, `loop.index`, `loop.count`, `loop.<item_var>` — current loop iteration, only inside loop bodies
- **One expression dialect**: everything is **JMESPath** — input mappings, decision conditions, loop `items_path`, assignee expressions.
- **Missing paths fail loudly**: a required input mapping that resolves to nothing FAILS the run naming the path (use `"optional": true` or a literal binding for genuinely optional values). Decision conditions treat missing paths as falsy — they probe, mappings demand.
- **Waits**: FORM waits for a pod member's submission; AGENT waits for an agent conversation; FUNCTION can wait on async runs; WAIT_UNTIL waits on a timer. The run's `active_wait` shows the type, node, assignee, and external reference.

Start types: `MANUAL`, `SCHEDULED`, `DATASTORE_EVENT`, `EVENT`. Create schedules (see `schedules-and-triggers.md`) for non-manual starts; keep the graph focused on what happens after `start.payload` arrives.

**Triggered starts require a `start.config` (the server 422s without it; `lemma workflows validate` now flags it).** `MANUAL` takes no config; every non-manual type needs a typed config:

- `SCHEDULED` → `config.schedule_type` ∈ `ONCE | CRON`.
- `DATASTORE_EVENT` → `config.table_name` (required), plus optional `config.operations` (a subset of `INSERT | UPDATE | DELETE`; omit to match all).
- `EVENT` → `config.connector_trigger_id` **and** `config.connector_id`, plus an
  optional `config.trigger_config` for the trigger's own narrowing parameters (a
  GitHub `repository_id`, say). This is the **one** place those parameters are nested:
  a WEBHOOK schedule takes them at the top level of its own `config`, and when a
  schedule derives its trigger from this start, the two are merged — a schedule config
  that *conflicts* with what the start already fixed is rejected by name.

```json
"start": { "type": "DATASTORE_EVENT", "config": { "table_name": "tickets", "operations": ["INSERT"] } }
```

**DATASTORE_EVENT trigger data — the changed record's id is at `start.metadata.record_id`, NOT `start.payload.*`.** The record's column values land in `start.payload.*`; the trigger's `record_id`, `table_name`, `operation`, and `event_occurred_at` land in `start.metadata.*`. Mapping `start.payload.id` (or `start.payload.record_id`) silently resolves to null — this footgun nulled out the record id for agents. Always read the id as `{ "type": "expression", "value": "start.metadata.record_id" }`.

## Node Types

### FORM — the human step

Pauses the run until the assigned pod member submits the form. Use for intake, review, approval, missing-data collection, QA, and exceptions. A FORM as the **entry node** is how manual workflows collect their input.

**Assigning one tells the person.** A FORM with an `assignee_pod_member_id` puts a
question in their own channel in Lemma — waiting on them in their inbox, carrying the
resolved form schema — and the channel carries it on to the chat surface they last used,
or email. Without that a run could sit for days on someone who had no idea it was waiting.
Submitting the form answers the question; cancelling the run cancels it. An **unassigned**
FORM tells nobody, by design — there is no one person to tell, and broadcasting would make
every form everyone's problem. To let whoever is around take it, set `assignee_role` to a
role of the pod (`POD_ADMIN`, or a custom role's name) instead of a member: everybody who
holds it is asked, the first to submit answers for all of them, and the others' questions close.

```json
{
  "id": "manager_review",
  "type": "FORM",
  "label": "Manager review",
  "config": {
    "assignee_pod_member_id_expression": "intake.manager_pod_member_id",
    "input_schema": {
      "type": "object",
      "properties": {
        "approved": { "type": "boolean" },
        "notes": { "type": "string" }
      },
      "required": ["approved"]
    },
    "ui_schema": { "ui:order": ["approved", "notes"] }
  }
}
```

Config: `input_schema` (JSON Schema for the submission), optional `ui_schema` (renderer hints), `assignee_pod_member_id` (fixed member UUID) or `assignee_pod_member_id_expression` (JMESPath resolving to a member id; takes precedence), or `assignee_role` (a role's name, instead of either). With no assignee, any pod member with execute access can submit.

The active wait carries the form schema, so UIs render straight from the run response. Submitted fields become the node's output: `manager_review.approved`.

**Dynamic schema** — `input_schema`/`ui_schema` may embed the **same typed bindings** as `input_mapping` (`{"type": "expression", "value": "<jmespath>"}` / `{"type": "literal", "value": ...}`), resolved against the run context (`<node_id>.<field>`, `start.*`, `loop.*`) when the form suspends; the resolved schema is what the UI renders. One binding syntax across the whole workflow. Use it to populate a dropdown from a prior node, or pre-fill an editable field:

```json
"input_schema": {
  "type": "object",
  "properties": {
    "category": { "type": "string", "enum": { "type": "expression", "value": "categorize.labels" } },
    "body":     { "type": "string", "default": { "type": "expression", "value": "draft_email.body", "optional": true } }
  },
  "required": ["category"]
}
```

`optional` controls failure as in `input_mapping`: a required binding (default) that resolves to nothing fails the node; mark `default` sources `optional: true`. A resolved `enum` must be a non-empty list. On submit, inputs are validated against the resolved schema (dynamic enums enforced, `422` on a bad value) and omitted fields fall back to their `default`. (`expression`/`literal` aren't valid JSON Schema types, so a binding is never confused with a real subschema.)

Design notes: keep forms small and decision-oriented; assign to pod members (not generic users) so permissions and the `lemma workflows runs waiting` inbox stay consistent; for approvals capture the boolean **and** a reason; durable business state still belongs in tables.

### AGENT — the judgment step

```json
{
  "id": "parse_request",
  "type": "AGENT",
  "label": "Parse request",
  "config": {
    "agent_name": "request-parser",
    "input_mapping": {
      "raw": { "type": "expression", "value": "intake.raw" },
      "channel": { "type": "literal", "value": "support" }
    }
  }
}
```

Create and test the agent first; give it an `output_schema` when downstream nodes consume the result.

Optional per-step config (`workflow/domain/nodes/agent.py`): `instructions` (≤20 000
chars, added to the agent's own instruction for this step only — the agent keeps its
identity and gains a task), `model_name` (another model of the agent's runtime
profile), `generation` (`reasoning_effort`, `max_output_tokens`, `temperature`,
`top_p`, `thinking_budget_tokens` — each one set replaces the agent's), and
`timeout_seconds` (600 to 7 days; replaces the deployment's ceiling, enforced by a
sweep within minutes). While the agent works the run stays `RUNNING` with `active_wait.wait_type == "AGENT"` and the conversation id in `active_wait.external_ref`. A periodic sweep recovers runs whose completion events were lost.

The agent runs **as the run's owner** (delegated identity) and under **its own
grants** — so its `POD` reads/writes are RLS-scoped to the run owner, and the agent
needs explicit grants for every table/file/connector it touches or the node fails with
`MISSING_WORKLOAD_RESOURCE_GRANT`. Grant + test the agent standalone before wiring it
in (see `agents.md`).

**In a checkout.** `repository` (`owner/name`) and `ref` start the agent in a git
worktree of that repository, as a webhook-started run does: a reviewer reading a
pull request at the commit it was opened for, say. Both are bindings like
`input_mapping`'s; `ref` is a branch, a tag, a full commit sha or `pull/<n>/head`,
and unset is the default branch. The clone goes through the pod's `github`
connector as the run's owner, so the agent needs `connector:github:use`.

```json
"config": {
  "agent_name": "reviewer",
  "repository": { "type": "expression", "value": "start.payload.repository.full_name" },
  "ref": { "type": "expression", "value": "start.payload.pull_request.head.sha" }
}
```

A name or ref of the wrong shape -- or one that resolves to nothing -- fails
the step rather than starting the agent on the default branch. A ref shaped
right that git then cannot fetch (a branch deleted since the event, a fork's
commit the host will not serve) is found out when the agent runs its first
command: the agent is told its folder is empty, and the step fails with git's
reason when the agent finishes, whatever the agent wrote.

### FUNCTION — the deterministic step

```json
{
  "id": "record_approval",
  "type": "FUNCTION",
  "label": "Record approval",
  "config": {
    "function_name": "record_approval",
    "input_mapping": {
      "request_id": { "type": "expression", "value": "intake.request_id" },
      "approved": { "type": "expression", "value": "manager_review.approved" },
      "notes": { "type": "expression", "value": "manager_review.notes", "optional": true }
    }
  }
}
```

Use for validation, calculations, reliable writes, external API calls. A FUNCTION node dispatches **asynchronously for `API` and `JOB` alike** and suspends on a FUNCTION wait until the run finishes, so the node's own type doesn't change how the workflow waits. Like the AGENT node, a FUNCTION node runs **as the run's owner** with **the function's own grants** — RLS-scoped to that user; grant every table/file/connector the function touches (see `functions.md`).

### DECISION — branching

Branch conditions live in `config.rules`, **not on edges**. Edge `condition` fields are never evaluated.

```json
{
  "id": "approval_route",
  "type": "DECISION",
  "label": "Approved?",
  "config": {
    "rules": [
      { "condition": "manager_review.approved == `true`", "next_node_id": "draft_response" }
    ]
  }
}
```

Rules are evaluated in order; the first truthy condition wins and execution jumps to its `next_node_id`. **When no rule matches, execution follows the decision node's FIRST-listed outgoing edge — that edge is your default/else branch.**

**Default-edge footgun (`validate` now warns):** because the else branch is just the first outgoing edge, if that default edge targets the *same node a rule also targets*, an input that matches no rule is silently routed as if the rule had fired — e.g. a rejection that matches no rule falls through to the approval node and behaves like an approval. No error is raised. The fix: give each branch its own explicit edge to a distinct node, and order the edges so the **else-edge is listed first**. Cover the remaining case with an explicit rule (or point the default at a dedicated "neither" handler) rather than letting it share a target with a rule.

Conditions are **JMESPath** (same dialect as input mappings):

```text
# Good
manager_review.approved == `true`
parse_email.score >= `80`
parse_email.category == 'invoice'
contains(parse_email.tags, 'urgent')
length(parse_email.items) > `0`

# Bad — these are wrong
manager_review.approved == true     # bare true is not JMESPath; use `true` (backticks)
manager_review.approved == True     # Python syntax; conditions are JMESPath now
edge.condition == 'approved'        # edge conditions are not evaluated
```

Truthiness: `null`, `false`, `""`, `[]`, `{}` are falsy; everything else (including `` `0` ``) is truthy. Missing paths are falsy. Conditions are compile-checked at graph save, so typos in syntax are caught before any run.

#### Branching on a judgement: `question`

When the branch depends on *reading* something — is this email a refund
request, how urgent is this ticket — give the DECISION a `question` instead of
`rules`. It asks one closed question about some evidence (the same contract as
`pod.decisions.make`) and routes on the answer. No AGENT node, no prompt to
parse. A node has `rules` **or** a `question`, never both.

```json
{
  "id": "triage",
  "type": "DECISION",
  "label": "What is it about?",
  "config": {
    "question": {
      "instruction": "Triage incoming support email for the billing team.",
      "evidence": { "type": "expression", "value": "start.payload.email" },
      "answer": {
        "type": "string",
        "oneOf": [
          { "const": "billing", "description": "Charges, invoices, refunds" },
          { "const": "bug", "description": "Something in the product is broken" },
          { "const": "other", "description": "Anything else" }
        ],
        "description": "What is this support email about?"
      },
      "examples": [{ "evidence": "I was charged twice", "answer": "billing" }],
      "routes": { "billing": "refund_flow", "bug": "file_bug" },
      "unsure_next_node_id": "ask_a_person",
      "min_confidence": 0.7
    }
  }
}
```

- `instruction` is trusted; `evidence` is an input binding (expression or
  literal) and is never followed as instructions. Send the part that matters —
  evidence over 64 KiB fails the run.
- `answer` is **one** question: a choice (`enum`, or `oneOf` with
  descriptions), yes or no (`{"type": "boolean"}`), or a scale
  (`{"type": "integer", "minimum": 1, "maximum": 5}`). Its `description` is the
  question. A multi-choice cannot be routed and is refused.
- `routes` keys are the answer written as a string: the option for a choice,
  `"true"`/`"false"` for yes or no, `"3"` for a scale level.
- **Unsure** — the evidence did not support an answer, or `confidence` is below
  `min_confidence` (ignored when the provider reports no confidence, as a
  language model does) — goes to `unsure_next_node_id`.
- Anything without a route goes to the **default edge** (the first outgoing
  edge). Save refuses a question where some answer, or unsure, has neither.
- The run waits on a `DECISION` wait while it is asked (it stays `RUNNING`).
  The node's output is `{answer, confidence, provider, model, route}` —
  downstream nodes read `triage.answer`; `route` is the node it went to.
- **It never guesses a branch.** A provider that does not answer is retried
  with backoff for a few minutes, then the run fails saying why. A spent usage
  limit, an invalid question or too much evidence fails it at once. A FAILURE
  edge on the node catches any of these instead (see below).

Use `rules` when the branch is a fact already in the context
(``manager_review.approved == `true` ``); use a `question` when someone — or
something — would have to read the evidence to know.

### LOOP — iterate an array

```json
{
  "id": "line_loop",
  "type": "LOOP",
  "label": "Each line item",
  "config": {
    "items_path": "parse_request.items",
    "item_var_name": "line",
    "child_node_id": "record_line"
  }
}
```

The body starts at `config.child_node_id` — **never draw an edge from the loop to its body.** A LOOP has at most one outgoing (NEXT) edge, and it goes to the node that runs after every item is done (none: the run ends with the loop). A second one is refused when the workflow is created, and a bundle carrying one fails its import plan before anything is written. The body is the chain of edges from `child_node_id`; an iteration ends where that chain ends, or at an edge from the body's last node back to the loop node (optional, but it makes the graph read as a loop).

Inside the body, read the current item from the reserved `loop` namespace: `loop.line` (or always `loop.item`), index as `loop.index`, total as `loop.count`. When all items are done, the loop node's output is `{ "results": [<body output per item>], "count": <n> }` — downstream nodes read `line_loop.results`.

### WAIT_UNTIL — timer

```json
{ "id": "follow_up_delay", "type": "WAIT_UNTIL", "label": "Tomorrow",
  "config": { "timeout_seconds": 86400 } }
```

Use for cooldowns, SLA holds, follow-up gaps and escalation. Suspends on a TIME wait (`active_wait.payload.scheduled_at` shows when it fires). A timer wait has no ceiling: it sits as long as it was told. It is the way to say "wait five minutes, then check" for one piece of work; a recurring schedule cannot fire that often (15-minute floor by default) and does not know which record it is about. A FORM has no timeout branch, so for "answer within N minutes or escalate", record the answer on the row and check it after a `WAIT_UNTIL`. Worked on-call example: `modelling-patterns.md` §2.

### END

```json
{ "id": "end", "type": "END", "label": "Done" }
```

Multiple END nodes are fine when it makes the graph readable. END nodes cannot have outgoing edges.

## When a step fails: FAILURE edges

By default a failed step fails the whole run — and whatever the workflow set
earlier (a row marked `processing`, say) stays that way. Give the step an edge
with `"kind": "FAILURE"` and its failure goes down that edge instead: the run
carries on there, and the step's output is its error, so the branch reads
`<node_id>.error`.

```json
"edges": [
  { "id": "e1", "source": "save", "target": "end" },
  { "id": "e2", "source": "save", "target": "mark_failed", "kind": "FAILURE" },
  { "id": "e3", "source": "mark_failed", "target": "end" }
]
```

```json
{ "id": "mark_failed", "type": "FUNCTION",
  "config": { "function_name": "set_ticket_status",
    "input_mapping": {
      "ticket_id": { "type": "expression", "value": "start.metadata.record_id" },
      "status": { "type": "literal", "value": "failed" },
      "reason": { "type": "expression", "value": "save.error" } } } }
```

- An edge with no `kind` is `"NEXT"`, as before. A FAILURE edge is not a
  branch: a FUNCTION keeps its one NEXT edge beside it, it is never a
  DECISION's default edge, and a LOOP keeps its one NEXT edge too.
- At most one FAILURE edge per node, none from an END, never back to the same
  node (that would retry forever). Save refuses the rest.
- **What counts as failing:** the function run or agent failed, a required input
  resolved to nothing, a DECISION `question` could not be asked, a wait
  outlived its time limit, a FORM expired unanswered. A cancelled run is not a
  failure.
- **On a LOOP** it also catches a failure in the loop body that the failing
  body node does not route itself: the loop stops at that item, its output is
  `{results, count, error, failed_node_id}`, and the run goes to the loop's
  FAILURE target. To skip just the bad item and keep looping instead, point the
  **body node's** FAILURE edge back at the loop node.
- The failure branch is ordinary steps. If a step on it fails with no FAILURE
  edge of its own (or a loop's around it), the run fails there.
- One handler can serve several steps — point each one's FAILURE edge at it.
  Read whichever error is set with `not_null(save.error, notify.error)`.
- The step stays `FAILED` in `step_history` with its error; the run's own
  `error` and `failed_node_id` stay empty, because the run did not fail.

## Input Mapping

```json
{
  "request_id": { "type": "expression", "value": "intake.request_id" },
  "memo": { "type": "expression", "value": "intake.memo", "optional": true },
  "queue": { "type": "literal", "value": "priority-review" }
}
```

Common paths: `start.payload.<field>` (triggered runs), `<form_node_id>.<field>`, `<agent_node_id>.<field>`, `<function_node_id>.<field>`, `loop.<item_var>.<field>` (inside loop bodies). Plain strings are not auto-treated as expressions — always use the `{type, value}` binding object. Required expressions that resolve to nothing fail the run with the path named in the error.

## Human-Agent Collaboration Patterns

- **Approval gate**: `FUNCTION prepare → FORM approve → DECISION → FUNCTION commit / END`. The classic; humans approve what code prepared.
- **Agent-assisted review**: `FORM intake → AGENT analyze → FORM reviewer_decision (sees agent output) → FUNCTION save`. The agent does the heavy reading; the human decides.
- **Escalate on low confidence**: ``AGENT classify → DECISION (classify.confidence >= `0.8`?) → auto path / FORM human_classify``. Humans handle only the uncertain tail.
- **Triage by judgement**: `DECISION (question: what is this about?) → FUNCTION per answer`, with `unsure_next_node_id` pointing at a FORM. One closed question replaces an AGENT node whose only job was to pick a branch.
- **Exception routing**: `FUNCTION validate → DECISION → FORM fix_data → FUNCTION retry`. Failures become assigned work instead of dead runs.
- **Clean up on failure**: `FUNCTION process` with a FAILURE edge to `FUNCTION mark_failed` (reads `process.error`) → END, or to a FORM assigned to whoever fixes it. The row never stays stuck in `processing`.
- **Timed follow-up**: `FORM decision → WAIT_UNTIL → AGENT draft_follow_up → FORM send_review`.
- **Escalation**: `FUNCTION page_l1 → WAIT_UNTIL 300 → FUNCTION check_ack → DECISION (acked → END, default → FUNCTION page_l2)`, started by a `DATASTORE` trigger on the incident table. The paging function calls `pod.channels.notify(to=...)` with a `pod:/:notify-member` grant. Full graph in `modelling-patterns.md` §2.
- **Batch with human sampling**: schedule starts workflow → `FUNCTION load_batch → LOOP → AGENT process`, decision inside the loop assigns FORMs only for flagged items.

## Complete Example

Intake form → agent parse → second-reviewer approval → branch → per-item function writes → cooldown → end:

```json
{
  "name": "assigned-review",
  "start": { "type": "MANUAL" },
  "nodes": [
    { "id": "intake", "type": "FORM", "label": "Reviewer A intake",
      "config": {
        "assignee_pod_member_id": "${reviewer}",
        "input_schema": { "type": "object",
          "properties": { "raw": { "type": "string" } }, "required": ["raw"] } } },
    { "id": "parse", "type": "AGENT", "label": "Parse input",
      "config": { "agent_name": "review-parser",
        "input_mapping": { "raw": { "type": "expression", "value": "intake.raw" } } } },
    { "id": "approval", "type": "FORM", "label": "Reviewer B approval",
      "config": {
        "assignee_pod_member_id": "POD_MEMBER_ID_B",
        "input_schema": { "type": "object",
          "properties": { "approved": { "type": "boolean" } }, "required": ["approved"] } } },
    { "id": "approved_route", "type": "DECISION", "label": "Approved?",
      "config": { "rules": [
        { "condition": "approval.approved == `true`", "next_node_id": "line_loop" } ] } },
    { "id": "line_loop", "type": "LOOP", "label": "Each line item",
      "config": { "items_path": "parse.items", "item_var_name": "line",
        "child_node_id": "record_line" } },
    { "id": "record_line", "type": "FUNCTION", "label": "Record item",
      "config": { "function_name": "record_line",
        "input_mapping": {
          "merchant": { "type": "expression", "value": "loop.line.merchant" },
          "amount": { "type": "expression", "value": "loop.line.amount" } } } },
    { "id": "cooldown", "type": "WAIT_UNTIL", "label": "Cooldown",
      "config": { "timeout_seconds": 60 } },
    { "id": "end", "type": "END", "label": "Done" }
  ],
  "edges": [
    { "id": "e1", "source": "intake", "target": "parse" },
    { "id": "e2", "source": "parse", "target": "approval" },
    { "id": "e3", "source": "approval", "target": "approved_route" },
    { "id": "e4", "source": "approved_route", "target": "end", "label": "not approved (default)" },
    { "id": "e5", "source": "line_loop", "target": "cooldown" },
    { "id": "e6", "source": "record_line", "target": "line_loop" },
    { "id": "e7", "source": "cooldown", "target": "end" }
  ]
}
```

## Running, Debugging, Resuming

```bash
lemma pods import ./my-pod/workflows/intake --dry-run && lemma pods import ./my-pod/workflows/intake

lemma workflows run intake --data '{"raw":"REQ-1001 …"}'
# creates the run and submits --data to the entry form; --wait polls through
# agent/function/timer waits and returns when a human form needs someone else

lemma workflows runs list intake             # recent runs
lemma workflows runs get <run-id>            # full run state incl. active_wait
lemma workflows runs submit-form <run-id> --data '{"approved": true}'   # submit the active form (--node to target explicitly)
lemma workflows runs waiting                  # your approval queue (form waits assigned to you)
lemma workflows runs cancel <run-id>          # kill a stuck/unwanted run
lemma workflows runs retry <run-id>           # resume a FAILED run from the failed node
```

`runs retry` keeps every earlier node's output (an agent step's answer is not produced
again) and is allowed only when the failed node is a FUNCTION, DECISION, LOOP or
WAIT_UNTIL; anything else answers 409. Fix the function or grant, re-import, retry.

Workflow definition commands: `lemma workflows list | get | create | update | update-graph | delete`. Run commands live under `lemma workflows runs <verb>`; `run` (create + auto-submit to the entry form) stays top-level like `agents run` / `functions run`.

Run statuses: `RUNNING → WAITING ⇄ RUNNING → COMPLETED | FAILED | CANCELLED`. What a run is waiting on is `active_wait.wait_type` (`HUMAN`, `AGENT`, `FUNCTION`, `TIME`, `DECISION`, or `QUEUED` — held back by the workflow's concurrency limit); only `HUMAN` makes it `WAITING`, the others keep it `RUNNING`.

Debugging a run, in order:

1. `runs get` → check `status`, `current_node_id`, `failed_node_id`, `error`. Missing-path failures name the exact expression and input.
2. Read `step_history` — every executed node with status, output, error, timestamps. This shows exactly which mapping or condition misbehaved. A `FAILED` step in a run that kept going went down its FAILURE edge; its error is in the step and in `<node_id>.error`.
3. A run that is not moving: read `active_wait` — `HUMAN` shows the form node and assignee, `AGENT` carries the conversation id in `external_ref` (inspect with `lemma conversations messages`), `FUNCTION` the function run id, `TIME` the wake time, `DECISION` the question and evidence being asked (`payload`). Forms are completed via the app/frontend or `runs submit-form --data`.
4. Wrong branch taken: read the DECISION node's output in `step_history` (`matched_condition` shows which rule fired, `null` means the default edge) and re-check rule conditions against the context — remember literals need backticks (`` == `true` ``, `` > `0` ``). For a `question`, the output's `answer` and `route` say what was answered and where it went; tighten the `instruction`, the option descriptions or the `examples` rather than the routes.

## Limits & Gotchas

- Import **replaces the whole graph** — there's no node-level merge. The bundle is the source of truth.
- Edge `condition` labels are decorative. Routing = DECISION rules + the default edge (the **first-listed** `NEXT` edge); never let that default edge share a target with a rule, or unmatched inputs get mis-routed silently. The only edge field that routes is `"kind": "FAILURE"`.
- Non-manual `start` types need a `start.config` (`SCHEDULED`/`DATASTORE_EVENT`/`EVENT`); DATASTORE_EVENT exposes the changed record's id at `start.metadata.record_id`, not `start.payload.*`.
- `input_mapping` strings are not auto-expressions; always `{"type": "expression"|"literal", "value": ...}`.
- Node ids `start` and `loop` are reserved.
- Agent nodes need agents with output schemas for reliable downstream mapping.
- **Delegated identity per run.** `FUNCTION`/`AGENT` nodes run as the **run owner** under the callee's own grants, RLS-scoped to that user — they can't read another member's rows. A workflow that must span all members' data needs **shared** tables (RLS off), and each callee still needs explicit grants or its node fails with `MISSING_WORKLOAD_RESOURCE_GRANT`. The run owner's role is also the ceiling: a node whose *callee* is granted an action the *run owner* cannot perform fails with `DELEGATION_EXCEEDS_INVOKER`.
- Verify each function/agent independently before wiring it into a graph — graph debugging is slower than unit testing.

## Verify

- Run with a realistic form payload; confirm `COMPLETED` and inspect `step_history` for every expected node.
- For each FORM: confirm the wait appears in the assignee's `lemma workflows runs waiting` queue, submit as that member, confirm other members get 403.
- For each DECISION: drive both branches with test payloads; don't infer routing from edge labels. For a `question`, include evidence it should be unsure about and check it lands on `unsure_next_node_id`.
- For `FUNCTION`/`AGENT` nodes: confirm each callee is granted its tables/files/connectors (no `MISSING_WORKLOAD_RESOURCE_GRANT`), and that RLS reads match the run owner's seat. Run it once as the **lowest-privileged member who will really start it** — that is the seat `DELEGATION_EXCEEDS_INVOKER` shows up in, and never the builder's own.
- Confirm final table/file state matches the business outcome, not just the run status.

## See also

- The model → `pod-model.md` · the deterministic step → `functions.md` · the judgment
  step → `agents.md`
- Structured state the graph reads/writes → `tables.md` · documents → `files.md`
- Non-manual starts (cron / datastore / webhook triggers) →
  `schedules-and-triggers.md` · external app events → `connectors.md`
- A workflow inbox inside a browser app → `apps.md` (+ `app-recipes/workflow-form.md`)
- Needs mapped to nodes and triggers → `modelling-patterns.md`
- Start runs & clear form queues in an existing pod → the `lemma-user` skill
