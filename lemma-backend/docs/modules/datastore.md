# Datastore module

## Purpose

`app/modules/datastore` gives each pod structured tables/records and a searchable
file tree. It manages dynamic PostgreSQL schemas, row-level authorization,
object storage, document-to-Markdown conversion, embeddings/search, signed
downloads, and live record-change streams.

Operator configuration for local, GCS, S3, and Azure storage is documented in
[Object storage](../operators/object-storage.md).

## Runtime contributions

| Contribution | Behavior |
| --- | --- |
| API routers | Table, record, SQL query, file, signed/public file, and WebSocket change APIs |
| Work kinds | `file.process` and `file.cleanup` (`ingestion`), written in the transaction that uploads, updates or deletes; `pod_schema.migrate`, `pod_schema.backfill`, `datastore.parent_backfill` and `datastore.storage_copy` (`admin`), the backfills armed as periodics |
| Periodic work | Daily, drop the schemas of pods deleted more than `DATASTORE_ORPHAN_SCHEMA_RETENTION_DAYS` ago (0 disables, `datastore.orphan_schemas_reap`) and purge expired signed-link rows (`datastore.signed_links_purge`) |
| API lifespan | Starts local embeddings when configured. Nothing that reads stored data: the query role is ensured lazily |
| Worker lifespan | Runs the change-log handoff (LISTEN on the datastore database plus a poll), which turns a watched write's wake row into a `changes.deliver` item |
| Change-log work kinds | `changes.sync_subscribers`, `changes.deliver` (`events`), `changes.retention` (hourly, `admin`); see [Record change log](#record-change-log) |
| Outcome work | `datastore.outcome_week` (`admin`) reads one pod's measure into its week, written by the `PodOutcomeChanged` fact and, when `DATASTORE_OUTCOME_SWEEP_ENABLED` is set (off by default, since nothing shows what a pod owns), by the `datastore.outcome_weeks` periodic every `DATASTORE_OUTCOME_READ_INTERVAL_MINUTES`; see [What a pod owns](#what-a-pod-owns) |

## Storage model

| Storage | Meaning |
| --- | --- |
| `datastore_tables` | Registry and JSON column schema for each logical table |
| `datastore_public_rows` | Tables open to people outside the pod: one grant per table saying who may add rows (`contacts` or `anyone`), which columns, and the member who opened it. Rows are added as that member, through `RecordService`. A form is any page that adds such a row; see `domain/public_rows.py` and `PUT /pods/{pod_id}/datastore/tables/{table}/public-rows`. Columns people outside fill: TEXT, INTEGER, FLOAT, BOOLEAN, DATE, DATETIME, ENUM and UUID, plus FILE_PATH where the page can upload. Never a USER column (the write checks it names a member, so the answer would say who belongs), JSON, VECTOR, or anything the table fills itself; a unique or foreign-key column opens to confirmed contacts only. A refused opening is 422 `TABLE_OPENING_REFUSED`, naming each column and why |
| `datastore_hooks` | Hooks: addresses a service outside the pod posts JSON to, each delivery one row in the hook's table. The table to write, how a body becomes a row (`fields`), the SHA-256 of the secret its address carries (never the secret), on or off, the member rows are added as, and the last delivery and last refusal. See [Hooks](#hooks) |
| `datastore_channel_grants` | Tables a group in channels was given: one grant per (table, group) naming the columns everybody in the group may read and the columns they may fill in a new row, and the member who granted it. A guest's run reads and adds as that member, their access rebuilt on every call, so a grant goes inert when they lose the table or leave the pod. Granting asks the table's settings and its rows (and writing them, to give adding) of a person, never an agent. Per-user (RLS) tables are refused, and closed if made per-user later; on a contact-owned table a guest reads and adds only their own rows, and reads only the columns contacts are shown. No unique or foreign-key column is one a guest fills, and a value for a column not granted refuses the row. Reads are rows, never SQL, filtered by equality on the read columns only, and say how many matched. See `services/channel_grants.py` and `PUT /pods/{pod_id}/channels/{channel_id}/table-grants/{table}` |
| Per-pod PostgreSQL schema | Physical record tables, constraints, indexes, and RLS policies. Born readable by the ad-hoc query role (schema `USAGE` plus a per-schema default privilege for its tables); a schema from before that heals on its first query |
| `datastore_files` | Hierarchical metadata, ownership, processing status, Markdown/index metadata |
| Object storage/local store | Original bytes, derived Markdown, images, and page renders. Keyed by path (`storage_layout = path`) or, once `DATASTORE_OBJECT_STORAGE_LAYOUT` is on, by `objects/{file_id}/{sha256}/content` and `…/{sha256}/derived/` (`object`), so a rename moves no bytes; `datastore.storage_copy` moves existing files across and reads look in both layouts |
| `datastore_signed_links` | Durable `/public/s/{code}` capability grants: object key, expiry, hit ceiling, and revocation. Redis still serves every fetch and keeps the spend counter; the row is what makes a link's lifetime a promise rather than a function of how the operator deployed Redis |
| `pod_outcome_weeks` | One row per pod and week: the last reading of the pod's measure that week, its target then, why it could not be read, and the measure's digest |
| Search tables/indexes | Per pod schema: `search_files` (one row per indexed file: path, sha256, chunk count) and `reserved_chunks` (stored `tsv`, `UNIQUE(file_id, chunk_index)`, HNSW). Versioned by `public.lemma_pod_schema_versions`; see `pod_schema_migrations.py`. Search reads either version and never runs DDL |

### JSON column values

A JSON column (`JSONB`) takes any JSON value — object, array, number,
boolean, string — and returns the same value. `ValueConverter.serialize_for_sql`
encodes every value to JSON text, since the driver binds a JSONB parameter as
text and encodes nothing itself; `null` is SQL `NULL`. A string is stored as a
JSON string, except one that is an object or array written as JSON
(`'{"a": 1}'`), which is stored as that object or array: the column always read
such a string that way and clients that serialize a payload before sending rely
on it. So `"42"` stays the string `"42"`, and there is no way to store a string
that is itself a JSON object's text. Reads return what the driver decoded and
never parse a string a second time.

## API groups

| Routes | What they do |
| --- | --- |
| `/pods/{pod_id}/datastore/tables` | Create/list/get/update/delete tables; add and remove columns, add options to an ENUM column, and drop a foreign key (see [Changing a column](#changing-a-column)) |
| `/.../tables/{table}/records` | CRUD, filter/sort/page, and bulk create/update/delete records |
| `/pods/{pod_id}/datastore/hooks` | Make, list, change, rotate and delete a pod's hooks (see [Hooks](#hooks)); deliveries arrive at `POST /webhooks/hook` |
| `/pods/{pod_id}/datastore/query` | Restricted ad-hoc datastore query under the RLS subject role |
| `/pods/{pod_id}/outcome/standing`, `/history` | What the pod owns, its measure read now, and its last weeks |
| `/pods/{pod_id}/datastore/files` | Upload, folders, metadata/content update, Markdown attachment, tree, search, preview/download |
| `/public/datastore/files`, `/public/s/{code}` | Signed file delivery paths (`/s/{code}` is a legacy alias until 2026-10-17) |
| `/pods/{pod_id}/live` | The pod's live socket ([live.md](live.md)); this module provides its `records` topic (see below) |
| `/pods/{pod_id}/datastore/changes` | The previous one-table change socket, kept for one release as one implicit subscription on the same hub |

### Changing a column

`PATCH /pods/{pod_id}/datastore/tables/{table}/columns/{column}`
(`table.column.update`, body `{"options": [...]}`, `{"drop_foreign_key":
true}`, or both) adds options to an ENUM column and drops a column's foreign
key, and changes nothing else about a column. It needs
`datastore.table.update` on the table, as adding a column does, and answers
the table as `table.get` does.

- **Widening only.** `options` must contain every current option; one left out
  is refused with 422 (`DATASTORE_COLUMN_CHANGE_REFUSED`) naming it, because
  rows may hold it. A column that is not ENUM, or is computed, is refused the
  same way, and any other field, or neither, is a 422 from validation.
  Sending the current options changes nothing.
- **A foreign key is dropped, never added.** `drop_foreign_key` removes the
  column's foreign key constraint (found the same way, contype `f`) and its
  declaration; the values stay and stop having to name a row of the other
  table. A column with none is left as it is. Adding one would have to decide
  what becomes of rows that already point nowhere, so it is not offered:
  `lemma pods import` drops a foreign key its bundle no longer declares and
  warns about one it adds.
- **Enforced by PostgreSQL.** An ENUM column is `TEXT` with an inline
  `CHECK (col IN (...))`. The change finds that check in `pg_constraint` by
  the one column it constrains (PostgreSQL named it, so the name is not
  guessed), drops it and adds the new one in one transaction under the table's
  lock. Adding the check validates existing rows, so a row outside the new
  options refuses the change. The change waits at most five seconds for the
  lock (`lock_timeout`; every later query on the table would queue behind it)
  and is refused with a 409 when the table stays in use; the scan itself is
  not bounded.
- **Database first, then the declared schema.** Interrupted between the two,
  the check accepts an option the declared schema does not list yet, which the
  record API still refuses; sending the same options again finishes it. The
  change emits `datastore.table.column.updated`.

## Live socket

The pod's live socket is core's ([live.md](live.md): frames, limits, close
codes). This module provides its `records` topic -- `{"op":"subscribe",
"topic":"records","table":…,"ops":…,"when":…,"since":…}`, answered with
`changes` frames -- defined in `domain/live.py` and registered from
`module.py` (`services/live/topic.py`).

Each API process keeps one hub per watched pod (`services/live/hub.py`). The hub
holds one Redis Pub/Sub subscription to `pod:<id>:changes` (a wake, published
after a record write commits), reads the pod's change log once per wake from its
own cursor, fetches the current rows once per table per batch, and fans out in
memory, so database work grows with watched pods and writes, not with sockets.
A lost wake costs latency only: the hub also reads on an idle poll.

- **Visibility**: table read permission is checked at subscribe. RLS rows reach
  only their owner (the change row carries `owner_user_id`), as the record API
  scopes them by default. The hub fetches current rows naming a principal
  every row policy admits (`RowPrincipal.every_row`) and applies that rule
  itself: per-user tables are `FORCE ROW LEVEL SECURITY`, so a fetch that named
  nobody would match no per-user row wherever the API's database role is not a
  superuser or `BYPASSRLS`, and no per-user change would be sent. When the pod's
  grants epoch moves (file writes do not move it), and every
  `LIVE_AUTHZ_RECHECK_SECONDS` regardless, the hub re-checks every
  subscription and ends the ones that lost their table with `unsubscribed`. A
  re-check that fails is made again on the next pass. The previous
  `/datastore/changes` socket has no `unsubscribed` frame, so there losing the
  table closes the socket with `4403`.
- **`when`**: a subscription on one table may carry `when` conditions in the
  trigger grammar (`app/core/domain/record_conditions.py`, the one evaluator
  both use), limited to its value operators (`equals`, `not_equals`, `in`,
  `not_in`): the socket sees the current row, with no prior image to ask
  `changed`/`written`/`from`/`to` of, so those are refused with `invalid`. The
  hub tests each insert or update against the row it fetched, after the RLS
  check; deletes always pass, and a row updated out of the filter is not sent.
- **Resume**: `subscribe` with `since` replays that subscription's gap from the
  log. A cursor older than the log keeps, or one that is not a change-log
  cursor, answers `resync`; so does a batch with more than
  `LIVE_MAX_CHANGES_PER_BATCH` changes for one subscription.
- **Back-pressure**: each socket has a bounded send queue
  (`LIVE_SOCKET_QUEUE_BYTES`); overflow replaces its queued change frames with
  one `resync` per subscription. A slow client never slows the hub.
- **Limits** are the socket's, in [live.md](live.md#limits).

## Record change log

Every record write appends one slim row per record to its pod schema's
`reserved_changes`, in the writing statement; row snapshots are kept only for a
`(table, op)` a durable subscriber (a DATASTORE trigger, an MCP event
subscription) watches, and only for a write intent (`normal`, `bulk`,
`import`) one of them wants rows for -- a bulk import every watching trigger
skips writes slim rows, from which the skips are still recorded. Readers (`changes/reader.py`) only see rows whose
transaction id is below the oldest transaction still open
(`pg_snapshot_xmin`), which is what makes a read final and gap-free. The cost
of that rule is that delivery and the live socket wait for the **oldest open
transaction on the datastore database's cluster**, whatever it is doing.

A record write never migrates its pod schema. It checks the change log is
there (`ensure_change_log`): a per-process memo, or one unlocked read. A schema
the `pod_schema.backfill` periodic (armed at the first worker boot of a release
that adds a pod-schema version) has not reached yet gets only the change log's
own two tables, never the search-chunk rewrite of version 2.

**Cutover.** Record writes used to stage events in the datastore database's
`domain_event_outbox`, which a dispatcher published to `datastore.events` for
the `schedule-datastore-events` and `mcp-access-event-deliveries` consumer
groups. Every write appends to the change log now. A record event the old
transport still owed is not carried over: a trigger or MCP subscription sees
the changes written after the upgrade. See
[the cutover](../operators/reliability.md#cutover-from-the-old-transport-design-13).

**Operating it.** A transaction left open on the datastore database -- an
`idle in transaction` session, a long migration, a stuck backfill, or the main
database if it shares the cluster -- holds the horizon back: DATASTORE triggers
stop firing, MCP event deliveries stop, and live sockets go quiet, while writes
keep succeeding. Every worker exports the age of the oldest open transaction
as the gauge `lemma.work.oldest_transaction_age` (seconds, label `database` =
`main` or `datastore`, sampled with the other `lemma.work.*` gauges every
`WORK_GAUGE_INTERVAL_SECONDS`). Alert when the `datastore` series stays above
30 seconds. To find the culprit:

```sql
SELECT pid, usename, application_name, state, now() - xact_start AS open_for, query
FROM pg_stat_activity
WHERE xact_start IS NOT NULL AND now() - xact_start > interval '30 seconds'
ORDER BY xact_start;
```

Runbook: find the oldest row above. A worker or API session idle in
transaction is a bug to report, and is safe to end with
`pg_terminate_backend(pid)`; a migration or backfill should be let finish or
cancelled by its owner. Delivery catches up by itself once the horizon moves --
nothing is lost, because cursors only advance past rows that were read. The
statement and idle-in-transaction timeouts bound how long this can last;
`changes.retention` never deletes a row a durable cursor has not passed.

## File lifecycle

```mermaid
stateDiagram-v2
    [*] --> NOT_REQUIRED: folder / not indexable / draft upload
    [*] --> PENDING: upload with new bytes (+ file.process item)
    PENDING --> PROCESSING: file.process claimed
    PROCESSING --> COMPLETED: indexed (chunks replaced in one transaction)
    PROCESSING --> PENDING: extractor down (not charged) / failed on this file (charged)
    PROCESSING --> FAILED_PERMANENT: attempts spent / preflight limit / missing original / down past its budget
    COMPLETED --> PENDING: new bytes
    FAILED_PERMANENT --> PENDING: new bytes / retry (once per cooldown)
```

The worker can use Kreuzberg/Xberg, MarkItDown, or Docling-compatible
processing. The HTTP adapter speaks both the Kreuzberg v4 and Xberg 1.x wire
formats — the response envelope, the removal of `POST /chunk`, and the
`layout.strategy` key are all handled in one client — so the engine can be
swapped by changing the image tag.

`DatastoreSettings` owns original, Markdown, attached-image, and request-batch
upload ceilings as well as document-processing controls.

### How ingestion is scheduled

Processing is a `file.process` work item (`ingestion` class), written in the
transaction that makes a file need it and keyed by `file:<id>:<sha256>`. Bytes
identical to the ones the row holds are not reprocessed, and do not reopen a
permanent failure.

- **Fairness** is the work runtime's: the `ingestion` class's per-pod cap and
  round robin, so one pod's bulk upload waits behind itself, not in front of
  everyone else. `load_tests/file_work_fairness.py` measures it.
- **Two budgets.** A failure caused by the document — including a Kreuzberg
  5xx, timeout or 413 on it while Kreuzberg's health check passes — spends one
  of `DOCUMENT_PROCESSING_MAX_ATTEMPTS`. Evidence the extractor or embedding
  provider is down (connection refused, health check failing, the circuit
  open, 429, an embedding 502/503) is waited out without charging, for up to
  `DOCUMENT_PROCESSING_UNAVAILABLE_BUDGET_SECONDS`. The circuit breaker counts
  each document once, so one poison file cannot hold it open.
- **Preflight.** Size, PDF pages, scanned pages and expected chunks are checked
  before the extractor is asked; over a limit is `FAILED_PERMANENT` with a
  `too_large:` reason.
- **Leases.** A running extraction keeps its lease by heartbeat; a worker that
  dies loses it and the file is run again, charged to its lease-loss budget.

Whichever budget runs out, the file is `FAILED_PERMANENT` with the reason in
`last_processing_error`. `FAILED` is no longer written.

Note that in practice **embedding, not extraction, dominates ingestion cost**
(measured at roughly 2.6x extraction on a 100-paper arXiv corpus), so worker CPU
sizing should be driven by the embedding backend.

## What a pod owns

A pod's outcome lives on its config (see the [pod module](pod.md)); its measure
is one read-only query over the pod's tables, and this module reads it
(`services/outcome_measure.py`). It runs through the same read-only path as an
ad-hoc query -- read-only transaction, statement timeout, plan cost guard, the
row-security query role -- with every row in view (`RowPrincipal.every_row`):
every member sees the same number, and the weekly reading has nobody to read as.

So the reader is checked when the measure is set, not when it is read:
`OutcomeMeasureService.check` requires `DATASTORE_TABLE_READ` on every table it
names and administration of every table with row security, and that it answers
one row of one number (or null). It answers the ids of the tables with row
security it covered, which the pod keeps as the outcome's
`row_security_checked`. Row security can be turned on for a table after that,
so every read is held to it: a counted table with row security outside it is
refused unread (`DATASTORE_MEASURE_UNCHECKED`), before the standing cache is
asked, until someone who administers that table sets the measure again. A
stored outcome without the field covered nothing. Reading it later never raises
for the measure's sake: a dropped table, row security turned on since, a query
now too costly, or an answer that is no longer a number comes back as a
`problem` in words for the pod.

A reading is kept as its week's (`pod_outcome_weeks`, keyed by pod and the UTC Monday);
a later one replaces it, and one that fails keeps the week's number and records
why. `measure_digest` names the measure that answered, so the history read
(`OutcomeStandingService.history`) shows only the weeks of the pod's current
measure. `datastore.outcome_week` reads in a short unit of work and keeps the
reading in its fenced completion.

## Hooks

A hook is an address a form tool, Zapier or Make posts JSON to:
`POST /webhooks/hook?hook={id}&key={secret}`. Most of those services cannot sign
a request, so the address is the credential, and it is shown only when the hook
is made or rotated. The delivery goes through the `hook` plugin in the webhook
source registry (`connectors/infrastructure/webhook_sources/hook.py`), which
finds the hook and compares the secret's hash in constant time; then, in order,
a switched-off hook (403), a body that is not JSON (415 for another content
type, 400 unparseable, 422 not an object), one over
`DATASTORE_HOOK_BODY_MAX_BYTES` (413) and the per-hook rate limit (429, or 503
while Redis is away) are each refused with a reason the sender is told and the
hook keeps as `last_error`. Only a body that could be kept spends the rate
allowance, so a sender stuck on one mistake still sees that mistake.
A wrong secret is 403 with nothing said, and is not kept.

The row is written through `public_rows.insert_from_outside`, as the member
who made the hook, so a hook is never more than they could do and stops when
they can no longer change the table. With no `fields`, the whole body goes into
the table's `payload` JSON column; with `fields`, each column takes the value at
a dotted path into the body (`$` is the whole body). `received_at` and `hook`
are filled when the table has them and no field maps them. A hook never writes
a USER, FILE_PATH or VECTOR column, or one the table fills itself. A table
where each member sees only their own rows takes no hook, and nor does a
contact-owned one: a hook cannot say which contact a row is for.

The row is an **outside row**: its insert event names `hook:{name}`, so a
DATASTORE schedule fires on it only when it sets `include_outside_rows`, and its
run is told the row is untrusted. A WEBHOOK schedule cannot name the `hook`
source, since nothing would match it. A duplicate on a unique column is
answered 200 with `duplicate: true`: that is what a provider's redelivery looks
like, and a unique column (a response id) is how a table makes hook deliveries
idempotent. No row was added, so it does not move `last_received_at`, and it is
noted as the hook's `last_error`, because a new submission that repeats a
unique value looks the same. A row that does arrive clears `last_error`.

Making, changing, rotating or deleting a hook takes changing its table; seeing
one takes reading it. A pod keeps at most 50 hooks.

## Authorization

- Table, record, and file services require a pod `Context` and apply role,
  resource-grant, visibility, ownership, and RLS rules.
- `/me` is a public alias for the current user's private file root; internal
  paths retain the user UUID.
- Signed URLs are purpose-bound, expire, and can have a Redis-enforced hit cap.
- The changes WebSocket filters emitted rows through the caller's visibility.

### Row rules

A table's `access` (`PUT .../tables/{name}/access`) says, per role, which
rows it **sees** and **changes** (`NONE`, `OWN`, `ALL`). It can also grant two
abilities: `unassigned` sees, edits and claims rows nobody owns, and
`reassign` hands a row it may change to another member. A person with several
roles gets the union of their rules. Roles the rules don't name fall back to
`everyone`. The table's owner keeps every row unless `owner_sees_all` is off.
`people_columns` names USER columns whose person counts as the row's own,
alongside `user_id`.

The rules are stored once and read in two places:

- **The database:** `infrastructure/row_policies.py` compiles them to `rr_*`
  Postgres policies. These read `app.role_keys`, `app.read_mode` and
  `app.current_user_id` from the session's `RowPrincipal`, and they serve
  every record read and write.
- **Python:** `RowRuleSet.sees` (`domain/row_rules.py`) is used by readers
  that see every row and decide per person, namely the live socket and table
  triggers (`trigger_row_view`).

`tests/e2e/test_row_rules_e2e.py` checks the two give the same answers.

**Read mode.** Rules are a ceiling, not a default. A record or query call
reads as `mode=USER`, which returns the caller's own rows and rows a people
column names them in, whatever their role. That way an app built on "my rows"
stays that way when a Lead opens it. `mode=VISIBLE` returns everything the
caller's rules allow and is never refused. `mode=ADMIN` is deprecated: it
means the same as VISIBLE, but on a table without stored rules it is refused
(403) to anyone who doesn't see every row.

**Without stored rules** a table keeps its old policy, and the defaults decide
who reads every row of it. A shared table gives everyone `ALL`. A per-user
table gives `POD_ADMIN` and the table's owner `ALL`, and everyone else `OWN`.
This used to be a `datastore.table.delete` grant, which let an editor read
every member's rows. An agent or function still needs that grant itself,
besides working for somebody who sees every row (`may_read_widely`).

**Who may set rules:** anyone with `table.update` who sees every row of the
table under its current rules. Nobody can grant sight of rows they can't see
themselves. A role the pod doesn't have is refused, as is a people column that
isn't a USER column. A contact-owned table takes no rules. Setting rules on a
shared table turns it per-user: existing rows stay unowned, so only roles
with `unassigned` or `ALL` see them. Once a table has rules, the
`enable_rls` switch is refused.

**Handing a row on:** `POST .../records/{id}/owner` is the only write that
sets `user_id`; every other path drops it. Both the policies and the service
check the rules, because a policy can't tell a row's owner before the write
from after it.

Known gaps:

- The live socket decides per change without the row, so a people column does
  not, by itself, bring a row to someone whose rules don't otherwise see it.
- Renaming or deleting a role leaves the rules naming it. Its holders fall
  back to `everyone`.

### Column rules

A role's rule may also list `hidden_columns`, which it never reads, filters,
sorts on or writes, and `read_only_columns`, which it reads but never writes.
Someone with several roles reads a column if any of their roles reads it; a
role that sees no rows lends no columns. The table's owner reads every column.
Someone outside the pod gets `everyone`'s columns. A column is present or
absent for a person, never blanked per row.

Postgres cannot hide a column from one member when every member reads through
the pod's one query role, so column rules are enforced where rows leave the
platform, from the same `RowRuleSet`:

- **Record service** (`services/column_rules.py`): every record returned is
  projected. A write naming a hidden column is refused as a column the table
  lacks (400); a read-only one, as not allowed (403). A filter or sort on a
  hidden column is refused. Agents, channel answers, MCP events and workflow
  context read through it.
- **Ad-hoc SQL** (`services/query_columns.py`): only when the caller has
  hidden columns on a table the query names. `sqlglot`'s qualifier resolves
  every column against a schema without the hidden ones. A hidden column is
  refused, and so is a whole-row reference (`to_jsonb(t)`, `t::text`). `*` and
  `t.*` are rewritten to the visible columns. The error lists the columns the
  caller can read.
- **Live socket:** each change is projected per subscriber; the encode cache
  keys on the hidden set, and `when` is applied to the projected row.
- **Table triggers:** a run is handed only the columns its owner reads
  (`trigger_hidden_columns`). An update that changed only hidden columns does
  not fire.
- **Table schema:** `GET .../tables/{name}` leaves hidden columns out of
  `columns` and out of the rules it shows.

Setting column rules follows the row rules' conferral, and also needs the
setter to see every column. Rules may not name a column the table lacks, the
key, `user_id`, the timestamps, or hide a people column.

Known gaps: bundle export writes every column (it runs as the table's owner);
the table list's `column_count` counts hidden columns; outcome measures that
name a hidden column fail for a person who cannot read it.

## Dependencies and consumers

Agents expose datastore/file tools; DATASTORE triggers and MCP event
subscriptions read the record change log; bundles export/import schemas and
seed data. The module uses identity/pod context. Its committed `datastore.*`
domain events feed the after-commit sink only (analytics and the agent
memory-brief invalidation).

## Tests and operations

Tests cover schema/record validation, SQL safety, RLS, files, storage adapters,
document processing, recovery, signed URLs, WebSockets, and e2e CRUD. One
MarkItDown unit test is skipped when the optional package is absent.
