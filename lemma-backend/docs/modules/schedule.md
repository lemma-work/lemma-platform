# Schedule module

## Purpose

`app/modules/schedule` turns time, webhooks and datastore changes into
normalized `schedule.fired` events. Targets are agents (the pod's own assistant
included) or workflows, exactly one per schedule; target modules decide how to
execute the fire.

## Runtime contributions

| Contribution | Behavior |
| --- | --- |
| API routers | Pod schedule CRUD and public webhook ingress/verification |
| Work kinds | `schedule.fire` and `schedule.arm` (a TIME schedule's next occurrence, one item per schedule), `schedule.filter` (judge an event against the filter, off-request), `schedule.start_target`, `schedule.paused_notice`, `schedule.drop_trigger` and `schedule.member_resubscribe` (members' own subscriptions), `schedule.pod_deleted`, `schedule.trigger_defaults` |
| Fact subscriptions | `AgentRunFinished` -> `schedule.agent_finished`; `WorkflowRunFinished` and `WorkflowStartRefused` -> `schedule.workflow_finished` / `schedule.workflow_refused`; `schedule.outcome` records the run's result |
| Change-log subscriber | DATASTORE triggers read their pod's record change log by cursor |
| Periodic work | `schedule.runs_prune` (hourly), `schedule.mcp_listening_reconcile` (15 min) |

## Data and schedule types

`schedules` stores target, active state, type-specific config, an optional
instruction, optional filter instruction/schema, and external scheduler
metadata. The target is two columns, `agent_id` and `workflow_id`, kept
exclusive by `ck_schedules_single_target`. The pod's default assistant is named
through `agent_id` like any other agent: its `agents` row carries the pod's own
id, so a foreign key reaches it and the target needs no third arm. On the wire
that target reads as `agent_name: "POD_DEFAULT"`, the selector the API takes
rather than the row's internal name. `instruction` says what the target should *do* when the
schedule fires and reaches an agent as its run's conversation instructions;
`filter_instruction` decides whether to fire at all. A schedule targeting the
default assistant must carry an instruction, because that assistant has no
standing one to fall back on. `schedule_runs` is the
durable idempotency/delivery ledger keyed by schedule plus source event; it
records the run's single user owner, attempts, target run, payload, and terminal
outcome. RLS datastore events assign that ownership to the row owner; other
schedule sources assign it to the schedule owner. A table without row security
has no row owner, so its changes run as the schedule's owner: work that has to
see one member's own rows belongs in a table with row security, whose rows are
that member's. The three types are TIME
(cron, or once with `scheduled_at`), WEBHOOK and DATASTORE.

A run starts nothing when the person it runs as cannot act: they are not in the
pod, or their account is deactivated or deleted (`services/target_start.py`;
closing an account leaves its memberships in place, so both are asked). The run
settles as skipped with the reason. When that person is the schedule's owner the
schedule is turned off too, as `SCHEDULE_OWNER_LEFT_POD` (`STEWARD_LEFT` for a
team's) or `SCHEDULE_OWNER_INACTIVE`, and the pod's administrators are told; it
stays off until somebody turns it back on. A `PER_MEMBER` schedule stays on:
only that member's enrolment ends, and what it subscribed to is dropped.

`GET /pods/{pod_id}/events` lists what a schedule can start on, in the MCP
Events descriptor shape (`domain/event_catalog.py`): `time`, `record.*`, and the
events of every MCP server the caller connected, each with the schedule type
that serves it.

A DATASTORE schedule can narrow what fires it with `when` conditions over the
written row (`app/core/domain/record_conditions.py`, shared with live subscriptions: equals, not equals, in, not in,
changed, written, from, to). They are checked before any LLM filter, so a row
that fails them costs no model call.

A TIME schedule's config carries `cron` or `scheduled_at`, and optionally
`timezone` — an IANA name the wall-clock times are read in. The key absent
means UTC, which is what every schedule written before zones existed meant, so
absence and a stored `"UTC"` behave identically and no config needs rewriting.
Across a daylight-saving transition a schedule fires once: on a spring-forward
day a skipped wall-clock time fires at the instant it would have been (reading
locally as an hour later), and on a fall-back day the repeated hour fires on its
first, pre-transition occurrence. The zone is resolved once, in
`domain/cron.py`, and every arm point reaches it through
`due_schedule_claimer.next_cursor_for`; `schedules.next_fire_at` is always a UTC
instant. Zone names are checked against `zoneinfo.available_timezones()` rather
than by constructing a `ZoneInfo`, which succeeds for a miscased name on a
case-insensitive filesystem. Every schedule response carries `next_fire_at`
(UTC) and `next_fire_at_local` (that instant in the schedule's zone), and the
CLI prints both after `schedules create`, so nobody has to create a test
schedule and wait to learn which zone a cron is read in.

The poller owns the concrete time job set: `next_fire_at` is the whole index,
claimed with `FOR UPDATE SKIP LOCKED` and advanced in the claiming transaction.

`trigger_skips` records what a DATASTORE trigger let pass without firing --
the changes of a bulk write or import it skips, or fires past its daily
ceiling -- one row per delivered page and reason with a count, so a bulk write
of thousands of rows is a handful of rows; `GET .../schedules/{id}/skips`
pages them for run history. `trigger_batches` holds each window a `batch`-mode
trigger planned before firing it, so a replay after a crash fires that same
window rather than a differently cut one.

## API groups

| Routes | What they do |
| --- | --- |
| `/pods/{pod_id}/schedules` | Create/list/get/update/delete logical schedules |
| `GET /pods/{pod_id}/schedules/{id}/runs` | A schedule's runs, newest first, with `status` and `skipped` filters |
| `POST /pods/{pod_id}/schedules/{id}/runs` | Start one run of a TIME schedule now, outside its timing (`schedule.run.create`; see [Runs started by hand](#runs-started-by-hand)) |
| `POST /pods/{pod_id}/schedules/{id}/runs/{run_id}/retry` | Run a failed or dead-lettered run again, as the person asking |
| `GET /pods/{pod_id}/schedules/{id}/enrolments` | A PER_MEMBER schedule's enrolments: all of them for whoever may change it, otherwise the caller's own |
| `PUT`/`DELETE /pods/{pod_id}/schedules/{id}/enrolments/me` | Turn a PER_MEMBER schedule on or off for yourself; `pod_account_id` picks which of your accounts a WEBHOOK one listens through |
| `POST /webhooks/{source}` | Verify a delivery against its source plugin, normalize it, match schedules, and publish or enqueue filtering |
| `GET /webhooks/{source}/verify` | Provider challenge/verification path |

## Webhook sources

`POST /webhooks/{source}` takes its source from the URL, so the *sender* picks
it. The registry in `app/modules/schedule/contracts/webhook_source.py` is the
allow-list that makes that safe: a source with no plugin is refused before
anything reaches matching, a run, or an agent's first message. Plugins live in
`app/modules/connectors/infrastructure/webhook_sources/` — `composio`,
`github` and `mcp` today. A known source's body is read under a 1 MiB ceiling
(`MAX_WEBHOOK_BODY_BYTES`, GitHub included) before any plugin sees it; a larger
one answers 413 as soon as it crosses, and is never verified or matched.

`mcp` is a connected MCP server's events. Every subscription has its own
secret, so the delivery names the subscription in the callback URL's query
(`?subscription=`, carried as `WebhookDelivery.query`) and the plugin verifies
against that one secret. The server proves the callback with a signed
challenge before it answers `events/subscribe`; the plugin returns it as
`VerifiedDelivery.reply`, which the endpoint echoes without matching anything.
An occurrence routes by `{"provider_trigger_id": <our subscription id>}`, the
same key a Composio trigger uses, and a digest of its `eventId` makes the
`source_event_id`. The plugin also names the account whose secret verified the
delivery (`NormalizedWebhook.account_id`), and only that account's schedules
fire.

**Events another module heard.** Slack's three triggers (`slack_channel_message`,
`slack_thread_reply`, `slack_app_mention`) have no source here: a Slack app has
one event URL, and it is the agent surfaces' endpoint, where the pod's bot
hears its channels. Once a message there is verified and logged as a line of
its channel, agent surfaces hands it to `contracts/heard_events.fire_heard_event`
as a `NormalizedWebhook` that names the pods it is for (`pod_ids`) -- those
that connected the channel to a bot that heard it -- and only their schedules
fire, on the caller's transaction. A call naming no pods is refused. The
routing key is `{source: slack, event, team_id, channel_id}` (`thread_ts` too
for a thread reply), written by `_slack_binding` from the trigger and the
author's config, which must name those ids; nothing is subscribed. The
channel must be one the pod's bot hears -- routed on one of its Slack surfaces
in that workspace (`agent_surfaces/contracts/slack_channels`) -- or the
schedule is refused at create, since it would otherwise be stored and never
fire with nothing to say why. The
`source_event_id` is a digest of the message's workspace, channel and `ts`, so
a Slack retry and a second bot hearing the same message are one fire, and a
message an app posted never arrives (`bot_id` is dropped as the request is
classified), so a schedule that posts to the channel it watches does not start
itself.

**Routing keys only provisioning writes.** `provider_trigger_id` and
`installation_id` (`PROVISIONED_CONFIG_KEYS`) are dropped from whatever config
an author sends, on create and on update, and a match on either keeps only
schedules bound to an account. Matching searches every tenant's schedules, so a
schedule that could type one in would receive someone else's events.

Each plugin does two things, and they are separate because they fail
differently. `verify` proves the delivery came from the source and parses it; a
failure there is an attack or a misconfiguration, and answers 403. `normalize`
turns it into a routing key and a payload, or returns `None` to acknowledge and
do nothing — which is the ordinary case for an event nothing is subscribed to,
and must answer 2xx, because a provider that collects non-2xx responses retries
them and then disables the hook.

Matching is JSONB containment, `schedules.config @> criteria`. The direction
matters: every key in the routing key must be present in every schedule that
could match, so an *optional* narrowing key — only this repository, only these
actions — cannot live in it. Those are a second pass, `NormalizedWebhook.refine`,
which keeps the knowledge of what they mean with the source that defined them.

`source_event_id` is derived from the event's content, not from the provider's
delivery id: providers issue a new delivery id when they retry, and
`uq_schedule_run_source_event` is what stops one event running a schedule twice.

## Provisioning

Creating a webhook schedule that names a connector trigger — or, with
`config.source` `mcp`, a connected MCP server's event — asks
`ExternalScheduleWriter` to provision it (`ScheduleEntity.listens_through_account`
says which do). There are three outcomes and they are
now distinguishable, which they were not:

- a provider subscription is created, and its id is stored;
- nothing needs creating, and the source supplies the routing key it can derive
  instead — a GitHub App has one webhook URL and its installation decides the
  repositories, so there is no remote subscription;
- nothing knows how to do either, which raises. It used to return `None` and
  look like success: the row was written, nothing was subscribed, and the
  schedule could never fire. Slack's three triggers were inert for years for
  exactly that reason.

Provisioning runs before the row is written, with the request's connection
handed back (an MCP server proves our callback while we wait); a row that then
fails to write drops the subscription. Only the schedule's author may change
what their account listens for, and a schedule that listens through an account
cannot be edited into one that does not. An MCP schedule is unsubscribed after
its delete commits.

`McpListeningReconciler` (every 15 minutes) unsubscribes what no schedule
holds, and turns a schedule off -- emailing its author why, clearing its
routing key -- when its author has left the pod or the server has stopped
renewing its subscription. Turning it back on subscribes afresh, by its author
only. Schedule responses carry `listening` for an MCP schedule: listening,
retrying, lapsed or pending, with the server's last error.

### Declared defaults

A trigger's `config_schema` may declare a `default`, and it is applied when the
schedule is created for any key the author left out. Without that it would be
decoration: the form prefills it, and a schedule created through the API or the
CLI with an empty config gets nothing. `workflow_run` is the case that shows
why — GitHub delivers `requested`, `in_progress` and `completed` for one CI run,
so the API path would wake an agent three times where the UI path woke it once.
An author who wrote `actions: []` meant it, and is not overridden.

## Trigger and run flow

```mermaid
flowchart LR
    T["Cron / once (in the schedule's zone)"] --> N["Normalized schedule event"]
    H["Webhook"] --> M["Match source + metadata"] --> N
    D["Datastore event"] --> Q["Match table + operation"] --> N
    N --> F{"Filter?"}
    F -- no --> E["schedule.start_target item"]
    F -- yes --> J["decision: should_proceed?"]
    J -- yes --> E
    J -- no or can't tell --> K["FILTERED run, with the answers"]
    J -- provider down --> R["retry, then DEAD_LETTERED"]
    E --> A["agent target"]
    E --> W["workflow target"]
```

The service mirrors provider-backed webhook schedules into the connector through
an adapter. Editing such a schedule's config makes a new subscription from it
before the row is written and drops the old one after the commit
(`services/trigger_resubscription.py`); keys provisioning wrote into the config
(`provider_trigger_id`, a GitHub routing key) survive an edit that left them out. Each fire claims one durable schedule run;
PostgreSQL deduplicates target dispatch and tracks retry/dead-letter state.
`DISPATCHED` means the target run was created, not that the target completed.
Consecutive-failure policy is durable on the schedule row. The streak is
recounted from the run ledger on every outcome, back to `failures_reset_at`:
a person reactivating the schedule sets it, so the failures that paused it do
not count again and one more failure cannot switch it straight back off. A
deactivation event is staged in the same transaction as that state change —
including the poller's own retirements, so no schedule goes inactive silently.
A schedule whose target was deleted keeps its row (`workflow_id` and `agent_id`
are `SET NULL`) and records each firing as failed saying the target is missing.
Every item a fire needs is written in the transaction that claims it.

### Runs started by hand

`POST .../schedules/{id}/runs` fires a TIME schedule once, now, through
`fire_trigger` like a timer's occurrence (`services/manual_run.py`): in the
request's transaction it checks the daily ceiling and `max_concurrent_runs`,
reserves the run under `manual:<uuid>`, and writes the `schedule.start_target`
item that starts the target. The timer's own cursor and fire item are left
alone. The run carries the config's `payload`, as an occurrence does, and its
metadata says `manual: true` and `started_by_user_id`; no column records it.

It runs as the person asking, never as the owner, as a retried run does:
they need `schedule.update` on the schedule and execute on its target, and the
start job asks the latter again when it starts. Its filter, on a TIME schedule
saved with one before they were refused, is not asked -- the person is the
decision it would make, and could edit it away with the same authority.

| Refusal | When |
| --- | --- |
| 422 `SCHEDULE_RUN_NEEDS_EVENT` | A WEBHOOK or DATASTORE schedule: its run carries the delivery or changed record that fired it, and a run by hand has none |
| 409 `SCHEDULE_INACTIVE` | Paused, by a person or by the platform -- a failure streak or the ceiling is a stop a run by hand must not walk around |
| 409 `SCHEDULE_TARGET_MISSING` | Its agent or workflow was deleted |
| 409 `SCHEDULE_AT_CAPACITY` | `max_concurrent_runs` runs already in flight; the skipped run is committed, as a timer's is |
| 409 `SCHEDULE_FIRE_CAP_REACHED` | Past the daily ceiling; the pause, the skip and the owner's notice are committed, as a timer's are. Not 429, which clients replay as if nothing had happened |

### Filters

A `filter_instruction` is asked through `decisions.contracts.decide` as a closed
question -- `should_proceed`, a yes or no -- together with any closed questions
the schedule's `filter_output_schema` declares (free-text and open-ended fields
are left out and logged). The answers become the fire's `llm_output`, with a
`_decision` block naming the provider, the model, whether it could not tell, and
each answer's confidence. Every filter is judged in a `schedule.filter` work
item, whichever way its event arrived: a webhook event straight from the
webhook handler, a table change from the change-log delivery once its `when`
conditions match, carrying the changed row's owner so the fire runs as them.
No request or delivery waits on a model, and both paths get the outcomes below.

The provider is the deployment's (`DECISION_PROVIDER`); without the chosen
provider's key it is the deployment's own model, so filters need nothing beyond
a configured model.

| Outcome | Recorded as |
| --- | --- |
| Yes | `schedule.fired`, then the usual run |
| No, or could not tell | a `FILTERED` run carrying the answers; `last_fire_status` `FILTERED` |
| Provider unavailable or rate-limited | retried with backoff (up to six tries), then `DEAD_LETTERED` as `ScheduleFilterUnavailable` -- never `FAILED`, which run recovery would send past the filter |
| Spend limit, event too large, no provider, invalid questions | `DEAD_LETTERED` at once (`ScheduleFilterQuotaExhausted`, `ScheduleFilterEventTooLarge`, `ScheduleFilterNotConfigured`, `ScheduleFilterInvalid`) |
| Interrupted after the question was asked (a crash, a lost lease, Lemma's database unreachable while the verdict was recorded) | asked once more -- the question has no effect until its verdict commits, so the only cost of asking again is a second billed call; interrupted again, `DEAD_LETTERED` as `ScheduleFilterInterrupted` |

A redelivered event that already has a run is not judged again. (Two
deliveries racing each other can both be judged, and billed, within the length
of one decision; only one run is kept.) The failure breaker passes over
`FILTERED` runs and over `ScheduleFilterUnavailable`,
`ScheduleFilterNotConfigured` and `ScheduleFilterInterrupted` dead letters: a
skip is not a failure, and a provider outage, an interruption or a deployment
with no provider is the operator's to fix, not the schedule's -- counting either would switch off every filtered schedule at
once. A spent budget, an event too large to judge and an invalid filter are the
pod's or the schedule's, and are counted. The run list takes `status` and `skipped` filters; partial indexes
on `status <> 'FILTERED'` keep the breaker's streak and a history without skips
from walking past them. A `TIME` schedule refuses a new filter -- no event ever
reaches it -- while one saved before stays editable and can be cleared.

## Whose an automation is

`schedules.kind` says whose an automation is (`domain/kinds.py`;
`services/schedule_kinds.py` holds the rules):

| Kind | Runs as | Who changes what it does |
| --- | --- | --- |
| `PERSONAL` | its owner | its owner only; others who see it may pause it |
| `TEAM` | whoever last changed what it does (its steward) | any editor, who becomes the steward |
| `PER_MEMBER` | each enrolled member: once per fire, or once per event on their own account | editors; the edit moves no authority |

Pausing and editing are one permission, so `allowed_actions` lists
`schedule.update` on somebody else's `PERSONAL` schedule too. A client offering
edits asks `kind` and `user_id` as well; the edit itself is refused with
`SCHEDULE_PERSONAL_EDIT_REFUSED`.

A schedule created without a kind is `TEAM` when its visibility is not
`PERSONAL` and its author holds `schedule.update` in the pod, and `PERSONAL`
otherwise. Migration 0082 did not ask about the author: it made every existing
schedule whose visibility is not `PERSONAL` a `TEAM` one, whose editing rule is
the one they all had. Internal schedules stayed `PERSONAL` whatever their
visibility.
`PER_MEMBER` is never implied, is TIME or WEBHOOK, and stays `PER_MEMBER` for
life. A table trigger already runs as the row's owner.

`schedule_enrolments` holds one row per member who turned a `PER_MEMBER`
schedule on (unique on schedule and member). The definition keeps one fire
chain; `work/fire.fire_time_occurrence` fires each occurrence once per active
enrolment, keyed `<occurrence>:<member>`, so a redelivered fire runs nobody
twice. Each enrolment has its own failure streak and pause: five failures in a
row pause that member's enrolment and tell them, not the definition. A member
who leaves the pod loses their enrolments (`events/member_left_work.py`), and is
asked again if they come back. A member who turns
theirs off is not run again even where a fire had already reserved their run:
the start job asks, and skips it as `enrolment_off`. The daily ceiling counts
occurrences for this kind, not runs. Under `max_concurrent_runs` each occurrence
takes the members in an order of its own, so it is not always the same ones who
are skipped.

### An event on each member's own account

A `PER_MEMBER` WEBHOOK schedule is how a team shares "summarise my email": one
definition, and a subscription per member (`services/member_triggers.py`). The
definition names the connector, the event and the filter, and subscribes to
nothing; turning it on subscribes on the caller's account, and their enrolment
holds the account (`pod_account_id`) and the subscription
(`provider_trigger_id`).

- **Only the member's own account.** The connector must be one where each member
  uses theirs, and the account theirs (`require_the_members_own`). A shared
  account, the organization's App, and events that reach the whole space at once
  (a Slack channel, a GitHub installation) are refused: one event would run once
  for every member. Make those `TEAM`. A connector later switched to a shared
  account stops feeding every member's instance.
- **One event, one run**, as the member whose account it happened on, keyed
  `<event>:<member>`. Its filter is judged, and billed, as them. The daily
  ceiling, `max_concurrent_runs` and the failure streak count their events alone,
  and pause their enrolment alone.
- **Editing the filter** subscribes the editor first, so what the provider
  refuses is refused to them; everybody else follows as
  `schedule.member_resubscribe`, keeping the old one until then. Whoever cannot
  be moved is paused as `NEEDS_YOUR_SETUP`. A different MCP event asks everybody
  again.
- **Letting go.** Turning it off, leaving the pod, an edit and a delete each
  write `schedule.drop_trigger` in their own transaction. Composio answers one
  account's identical requests with one subscription id, so a subscription is
  dropped only when no schedule or enrolment holds it.

A `PER_MEMBER` schedule's runs are each member's own, even from its editors: a
run carries the event, which is somebody's email. Editors see who has it on, and
its failures, on the enrolments.

Every platform pause writes `paused_reason` (`PauseReason`), whatever turned it
off -- the breaker, the fire cap, the MCP reconciler, a removed GitHub
installation (`SOURCE_GONE`), an organization standing down its connection
(`ORG_STOOD_DOWN`), or a steward leaving (`STEWARD_LEFT`) -- and a person's
pause writes `paused_by_user_id` instead. Resuming clears both.

## Authorization and security

Schedule CRUD is pod-authorized. `schedule.delete` is a destructive action no
agent holds by default, with one exception: `created_by_workload_id` records
the agent that created a schedule (the pod's id for its default assistant),
and that agent, acting for the schedule's owner, may delete it with
`schedule.create` -- the authority it created it with -- so cleaning up after
itself needs no approval.

Pointing a DATASTORE trigger at a table takes `datastore.table.update` on it,
because a trigger that sees every change reaches rows its author may not read
and, on a table where each person has their own rows, runs as their owners.
A trigger whose config says `rows: OWNER_READABLE` takes only
`datastore.record.read`, which a member with the default role holds: it is
handed only the changes its owner could read through the record API -- their
own rows on such a table, every row on a shared one, the rule the live change
feed applies (`trigger_delivery.owner_can_see`) -- and runs every one as its
owner, so it observes nothing they could not and acts with no authority but
theirs; edit access to the target is not asked either. Other people's changes
are not even counted as skips, since how often they write is itself something
the owner could not read. The filter follows `user_id`, so a person who takes
the schedule over (by changing what it does) sees their own rows from then on.
Webhook ingress is public by necessity and
uses source-specific verification adapters plus schedule matching. Deletion of
a pod is consumed as a system event to tear down schedules and external jobs.

## Tests and operations

Tests cover normalization, filters, adapters, CRUD, scheduler calls, event
consumers, concurrent schedule-run deduplication, retry, and atomic deactivation.
