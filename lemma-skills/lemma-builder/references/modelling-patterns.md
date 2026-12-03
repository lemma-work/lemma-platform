# Modelling Patterns

How to turn a need ("page the on-call", "number the invoices", "the bot opens the
pull request") into the primitives Lemma actually has. Each section names the
primitive, shows a short worked example, and lists the gotchas. Start with the
decision table at the end when you only need the answer.

> Grounds in `pod-model.md`. The depth for each primitive is in its own reference;
> this file links there rather than repeating it.

## 1. Reacting to an event, or to the clock

Work starts in one of three ways:

| Something happened | Primitive | Target |
| --- | --- | --- |
| A row was created, changed or deleted | `DATASTORE` schedule (a table trigger) | a workflow or an agent |
| An outside app fired an event (new mail, a pull request) | `WEBHOOK` schedule on a pod connector's trigger | a workflow or an agent |
| A time came round | `TIME` schedule: `cron`, or a one-shot `scheduled_at` | a workflow or an agent |

A schedule never targets a function. To run a function on an event or the clock,
put it in a workflow (`FUNCTION` node) and point the schedule at the workflow.

```json
{ "name": "nightly-close", "schedule_type": "TIME",
  "config": { "cron": "0 2 * * *", "timezone": "Europe/Berlin" },
  "workflow_name": "nightly-close", "is_active": true }
```

Gotchas:

- **Recurring schedules have a floor.** A cron that fires more often than the
  plan allows is refused with `SCHEDULE_TOO_FREQUENT` ("cannot run more
  frequently than every 15 minutes" on the default). The floor comes from the
  organization's plan; without one it is 15 minutes. Gaps are measured in the
  schedule's own time zone.
- **A one-shot `scheduled_at` has no floor**, but it must be in the future. It
  fires once and the schedule goes inactive.
- **Making a schedule needs `schedule.create` on the pod.** Members from
  `POD_USER` up hold it. A named agent or a function cannot be granted it: the
  pod grant target takes only `notify_self`, `notify_member` and the assistant.
  The pod's own assistant, acting for a person, can create one with that
  person's access. So a design where "the function schedules a follow-up for
  each record" does not work; model the delay inside a workflow (section 2).
- A cron schedule fires for the pod, not for one record. It has no memory of
  which record it was about.

Depth: `schedules-and-triggers.md` (identity of a fired run, `when` blocks,
payloads, filters).

## 2. Waiting, escalating and asking people

A workflow run is durable state for one piece of work. It can pause on a timer, on
a person, or on a judgement, and pick up where it left off.

| Node | Use it for |
| --- | --- |
| `WAIT_UNTIL` (`config.timeout_seconds`) | "wait N seconds, then carry on". A timer wait has no ceiling: it sits as long as it was told |
| `FORM` | a person's input or approval. Assigning it to a member puts the question in their inbox |
| `DECISION` with `rules` | branch on a fact already in the run (``check.acked == `true` ``) |
| `DECISION` with a `question` | branch on a judgement about some evidence |
| `LOOP` | the same steps for each item of a list |

### Worked example: on-call escalation

*"When an incident is logged, page the level 1 on-call. If nobody acknowledges in
five minutes, page level 2."*

Tables (shared, so the trigger runs as the schedule's owner and every responder
sees every incident):

- `incidents`: `title`, `severity` (ENUM), `status` (ENUM `open`/`acked`/`resolved`),
  `acked_by` (USER), `number` (TEXT, `sequence` `{"prefix": "INC-", "pad": 4}`).
- `oncall`: `level` (INTEGER), `member_user_id` (USER).

Function `page_oncall(incident_id, level)`: reads the incident and the `oncall` row
for that level, calls `pod.channels.notify(to=member_user_id, text=...)`, and
returns `{"paged": "<user id>"}`. Grants: `incidents:read`, `oncall:read`,
`pod:/:notify-member`.

Function `check_ack(incident_id)`: returns `{"acked": status == "acked"}`. Grant:
`incidents:read`.

The person acknowledges by setting `status` to `acked` from the app (or
`lemma records update incidents <id> --data '{"status": "acked"}'`).

```json
{
  "name": "incident-escalation",
  "start": { "type": "DATASTORE_EVENT",
             "config": { "table_name": "incidents", "operations": ["INSERT"] } },
  "nodes": [
    { "id": "page_l1", "type": "FUNCTION", "config": { "function_name": "page_oncall",
      "input_mapping": {
        "incident_id": { "type": "expression", "value": "start.metadata.record_id" },
        "level": { "type": "literal", "value": 1 } } } },
    { "id": "wait_l1", "type": "WAIT_UNTIL", "config": { "timeout_seconds": 300 } },
    { "id": "check_l1", "type": "FUNCTION", "config": { "function_name": "check_ack",
      "input_mapping": {
        "incident_id": { "type": "expression", "value": "start.metadata.record_id" } } } },
    { "id": "acked_l1", "type": "DECISION", "config": { "rules": [
      { "condition": "check_l1.acked == `true`", "next_node_id": "end" } ] } },
    { "id": "page_l2", "type": "FUNCTION", "config": { "function_name": "page_oncall",
      "input_mapping": {
        "incident_id": { "type": "expression", "value": "start.metadata.record_id" },
        "level": { "type": "literal", "value": 2 } } } },
    { "id": "end", "type": "END" }
  ],
  "edges": [
    { "id": "e1", "source": "page_l1", "target": "wait_l1" },
    { "id": "e2", "source": "wait_l1", "target": "check_l1" },
    { "id": "e3", "source": "check_l1", "target": "acked_l1" },
    { "id": "e4", "source": "acked_l1", "target": "page_l2", "label": "not acked (default)" },
    { "id": "e5", "source": "acked_l1", "target": "end" },
    { "id": "e6", "source": "page_l2", "target": "end" }
  ]
}
```

And the trigger that starts it:

```json
{ "name": "incident-escalation", "schedule_type": "DATASTORE",
  "config": { "table_name": "incidents", "operations": ["INSERT"] },
  "workflow_name": "incident-escalation", "is_active": true }
```

The DECISION's default branch is its **first-listed** edge (`e4`), so "not acked"
goes to level 2 and the rule sends "acked" to the end. Add a third level by
repeating wait, check and decide.

Why not a polling schedule? A cron every minute is refused by the floor, and one
every 15 minutes pages 15 minutes late. It also fires for the whole pod, so it
has to work out again which incidents are due. A run per incident knows its
incident, waits exactly five minutes and stops when it is done. A one-shot
schedule per incident would need `schedule.create`, which the paging function
cannot hold.

Gotchas:

- A `FORM` waits for one submission and has no "or after five minutes" branch.
  For "answer within N minutes, or escalate", record the answer on the row and
  check it after a `WAIT_UNTIL`, as above.
- A `FORM` wait is not forever: a form left unanswered past its ceiling fails
  the step. Give it a FAILURE edge when that matters.
- A trigger on `UPDATE` of the same table the workflow writes can loop. Start on
  `INSERT`, or guard with a `when` block such as `{"status": {"to": "open"}}`.
- An agent's own `wait_for` caps at 24 hours and resumes one conversation. Use it
  inside an agent's turn, not to model a business process.

Depth: `workflows.md` (every node, FAILURE edges), `agents.md` (`wait_for`,
`channel_post`).

## 3. Telling people something

| Need | Call | Grant on a function or agent |
| --- | --- | --- |
| Tell the person the run acts for | `pod.channels.notify_me(text)` | `pod:/:notify-self` |
| Tell one named member | `pod.channels.notify(to=member, text)` | `pod:/:notify-member` |
| Post in a group channel, with mentions | `pod.channels.post(channel_id, text, mentions=[...])` | `channel:<channel uuid>:post` |
| An agent reaching someone mid-task | its `channel_post` tool (always on) | none |

```python
sent = ctx.pod.channels.notify(to=member_user_id, text=f"{number}: {title}. Ack in the app.")
later = ctx.pod.channels.notice(member_user_id, sent.message_id)
for delivery in later.deliveries:
    print(delivery.platform, delivery.status)
```

- `to` is a pod member id, a user id or an email address.
- A notice is a line in the member's own channel, pushed to the app they last
  used. Each delivery has a `status`: `PENDING`, `SENT`, `FAILED` (to be tried
  again), `SKIPPED` (a rule said no) or `DEAD` (given up). Read it back with
  `notice(to, message_id)`; the first reply may not list every push yet.
- **Rate limits.** 20 lines a minute per person per pod, shared by notices,
  notes to self and a workload's posts. A named function or agent also has 10
  notices to members a minute, whoever it runs for. Past either: 429
  `TOO_MANY_NOTICES` with `Retry-After`. `remaining_this_minute` on the reply
  says how many are left.
- Mentions are `{"kind": "MEMBER" | "AGENT" | "CONTACT", "id": "<id>"}`. The kind
  is read in any case. A mentioned agent answers.
- A channel grant names the channel by id, so it only applies in the pod that
  channel lives in. Find the id with `lemma channels list --kind GROUP`.
- The person the run acts for must be able to write in channels themselves. A
  viewer's runs are refused, and a run with no person behind it (a contact's
  call, a form) can do none of these.

Depth: `authorization-model.md` ("Telling people something").

## 4. Numbering things

Use a numbered column (`sequence`) for numbers people read:

```json
{ "name": "number", "type": "TEXT", "sequence": { "prefix": "INV-", "pad": 5 } }
{ "name": "seq", "type": "INTEGER", "sequence": { "scope_column": "project" } }
```

- Leave the column out of a create and the next number is filled in, inside the
  insert. Concurrent inserts never share one; a failed insert can leave a gap.
- A number written by hand is kept and the counter moves past it.
- `scope_column` counts each value separately (`1, 2, 3` per project). Do not add
  `unique: true` to a scoped column.
- A `SERIAL` column is always `auto`, and its sequence covers the whole table.
  It suits an internal running number, not one with a prefix.
- The `id` column is a time-sortable UUID. You do not need a number to sort by
  age.

Reserved names: `created_at` and `updated_at` on every table, and `user_id` on a
table with row-level security (it is the row owner). Declaring one is refused
with a suggested name. A column for "the member this row is about" is
`member_user_id` (type `USER`); `assignee` or `reviewer` work as well.

Depth: `tables.md`.

## 5. Writing functions that behave

- **Files.** Each run gets its own scratch directory and starts in it. A relative
  path (`open("out.csv", "w")`) and `tempfile` both land there, and it is deleted
  when the run ends. Keep anything worth keeping in pod files or a table.
- **Deadlines.** `ctx.deadline` says when the run is stopped and
  `ctx.remaining_seconds()` how long is left. Defaults are 2 minutes for an
  `API` function and 10 for a `JOB`; a deployment may change them. A few seconds
  before the deadline the run is cancelled. Check the time in loops and save
  progress.
- **Result size.** A result is capped at 8 MiB of JSON. Return ids and paths, not
  data.
- **Long or heavy work** (a build, a long script, Docker) belongs on a pod
  machine: `ctx.machines.run("pod:builder", "...")`, with a `machine.use` grant
  on that machine (`"resource_type": "machine"`).
- **Reading a connector before using it.** `pod.connectors.get("crm")` answers
  `status`, `can_use` and `can_read`; `pod.connectors.list()` lists them. A
  `connector:<slug>:read` grant is enough for that and for the connector's
  read-only operations; anything that changes the outside app needs
  `connector:<slug>:use`.

Depth: `functions.md`.

## 6. Acting as a bot on GitHub

Declare the pod's `github` connector in `APP` mode. Its calls act as the
organization's GitHub App, not as any person, so they keep working when people
leave.

```json
{ "connector": "github", "mode": "APP", "purpose": "Opens and reviews pull requests" }
```

(`connectors/github/github.json`, or `lemma connectors pod-update github --mode APP`.)

- The App's installation on the GitHub organization must be **bound and
  proven**: an admin of that GitHub organization, who manages connectors in
  Lemma, connects their GitHub account and chooses the installation. Until then
  calls are refused with `APP_INSTALLATION_UNPROVEN`.
- Proof needs the App's `members: read` permission. If an owner of the GitHub
  organization has not accepted it, binding is refused with
  `GITHUB_INSTALLATION_MISSING_PERMISSION`; accept it on GitHub (Settings, GitHub
  Apps, review request) and bind again.
- A call on an App connector names its repository owner (`owner`, `org` or
  `repository` as `owner/name`); with several installations and none named,
  `APP_INSTALLATION_AMBIGUOUS`.
- On a pod machine, git and `gh` use an App token for the repositories you name:

  ```bash
  lemma machine exec --git-credentials github:write --repo acme/api \
      --git-permission pull_requests --git-permission checks:read \
      pod:builder 'gh pr create --fill'
  ```

  `:read` is the default. A write token carries `contents` and `pull_requests`.
  `--git-permission` adds one of `pull_requests`, `checks`, `statuses`,
  `issues`, `actions`, `deployments` (write unless `:read`, and write needs
  `github:write`). The token lasts an hour.
- A connector that runs as a person's account is refused on a pod machine
  (`GIT_CREDENTIALS_ACCOUNT_ON_POD_MACHINE`), by design: everyone who can use the
  machine could read the token. Use the App connector there, or the person's own
  machine.

Depth: `connectors.md` ("GitHub is a first-class connector").

## 7. Installing and upgrading bundles

Two ways in, with different rules:

| | Server install (web import, GitHub install, `POST …/bundle/imports`) | `lemma pods import` |
| --- | --- | --- |
| A part the pod already has | kept as it is (`adopted`) | rewritten from the bundle |
| A function or agent the bundle made and nobody edited | rewritten on upgrade | rewritten |
| One the bundle made and someone edited | kept, and the plan says why | rewritten, after naming it |
| An app the bundle made | redeployed when its source changed | rebuilt when `source/` is present |
| Grants | written only to parts this install made | replaced on every function and agent it writes |

- **Upgrade** is an import of a bundle (by its `pod.json` name) the pod already
  has. Parts the new version dropped are removed only when the bundle made
  them, they are unchanged, and no other installed bundle records them. Tables
  go only on request.
- **A failed install is finished, not orphaned.** Trying the same import again
  (the install page's "Try again") resumes from the failed step. A fresh import
  of the same bundle also finishes what the stopped one made, grants and seed
  rows included.
- **Adopted parts never receive bundle grants.** If an older import kept a part
  as the pod's own when the bundle had made it, hand it back with
  `lemma pods installed claim <key> --all` (or `--part KIND:name`), then import
  again.
- **Every grant must name something that exists when the import runs**: in
  the bundle itself (its tables are made before any grant), or already in the
  pod. A grant on a table, function, agent or workflow that is in neither is
  refused before anything is written, by both paths. Nothing waits for a table
  made later: when one bundle grants on a table another brings, install that
  bundle first (or create the table, then import). Only an optional connector
  the organization has not installed yet waits for its grant.
- Look and undo: `lemma pods installed [<key>]`, `lemma pods uninstall <key>
  --dry-run`, then `--yes` (tables kept unless `--drop-data`).

Depth: `cli-and-bundles.md` ("Import / Export Semantics").

## 8. Decision table

| I need … | Use … | Not … |
| --- | --- | --- |
| work to start when a row is added or changes | `DATASTORE` schedule → workflow or agent | a cron that scans the table |
| work to start on an outside event | `WEBHOOK` schedule on a pod connector trigger | polling the app on a cron |
| a report every morning | `TIME` cron schedule → agent or workflow | a schedule pointing at a function (not possible) |
| to run a function on a timer | a workflow with a `FUNCTION` node, on a `TIME` schedule | a schedule targeting the function |
| "do X, wait 5 minutes, check, then Y" | one workflow run: `FUNCTION` → `WAIT_UNTIL` → `FUNCTION` → `DECISION` | a polling cron (15-minute floor), or a function making schedules (cannot) |
| a person to approve or fill something in | `FORM` node assigned to a member | an agent asking in chat and hoping |
| "answer within N minutes or escalate" | answer recorded on the row, checked after `WAIT_UNTIL` | a `FORM` (it has no timeout branch) |
| the same steps per item | `LOOP` node | one workflow run per item started by hand |
| to tell the person a run is for | `notify_me` + `pod:/:notify-self` | `channel.write` (never grantable) |
| to tell one named member | `notify(to=...)` + `pod:/:notify-member` | a group channel nobody watches |
| to post in a team channel | `post(channel_id, ...)` + `channel:<uuid>:post` | a pod-wide grant (none exists) |
| invoice or ticket numbers | `sequence` column with `prefix` and `pad` | `max(n) + 1` in a function |
| a column naming a member | `member_user_id` (`USER`) | `user_id` on an RLS table (reserved) |
| scratch files in a function | relative paths or `tempfile` | a fixed path that outlives the run |
| work longer than a function's deadline | a pod machine (`ctx.machines.run`) | a bigger loop in a `JOB` |
| to check a connector before calling it | `pod.connectors.get(slug)` + `connector:<slug>:read` | calling and catching the error |
| a GitHub bot that outlives its builder | `github` connector in `APP` mode | a person's token on a pod machine |
| the UI to update when a row changes | `datastore.watchChanges` in the app | a schedule |
| a shipped pod someone else installs | server install, then upgrades | asking them to run `lemma pods import` |

## See also

- The model → `pod-model.md` · design method → `pod-design.md`
- Triggers → `schedules-and-triggers.md` · graphs → `workflows.md`
- Data → `tables.md` · code → `functions.md` · grants → `authorization-model.md`
- Outside apps and GitHub → `connectors.md` · bundles → `cli-and-bundles.md`
