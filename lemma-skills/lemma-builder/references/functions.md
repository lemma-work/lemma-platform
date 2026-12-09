# Functions

Functions are typed Python entrypoints for **deterministic** pod logic: validation,
transformations, coordinated record writes, file handling, and third-party calls
through connectors. Use **agents** for judgment (classification, drafting); use
**functions** for work that must be predictable, testable, and auditable. A function
is the automation layer's "reliable verb" — the thing a workflow node, a schedule,
an app button, or an agent tool calls when the result must be the same every time.

**A function earns its place** when deterministic work spans **multiple steps** —
several writes at once, a write plus computation, or a third-party connector call (or a
mix). What does *not* belong in a function: a **single record write** (use the records
API directly — `lemma records create` / `pod.records.create(...)`) and **calling an
agent** (agents are first-class — call one directly, grant it as an `agent_<name>` tool,
or use a workflow AGENT node; never wrap it in a function). Reaching for the most direct
primitive keeps the work visible to grants and run history (pod-model heuristic #6).

> Grounds in `pod-model.md` (the automation layer). This is the build + CLI view;
> the `lemma-user` skill is the operator view of the same commands.

## The model, for functions

A function never runs "as itself." Two pod-model rules decide everything it can do:

- **Delegated identity.** A function runs **as the user who invoked it** — the
  sandbox is handed a *workload token* minted for that user, and `LEMMA_TOKEN` /
  `LEMMA_POD_ID` are injected so `Pod.from_env()` authenticates as that delegated
  principal. So RLS tables return only the **invoking user's** rows, inserts are
  stamped with **their** id, and `/me/...` resolves to **their** private tree. There
  is no workload-private space and no shared service account — a function sees exactly
  what the calling user would, never more.
- **Zero access by default.** A freshly created function can touch **nothing** — no
  tables, no folders, no connectors — regardless of what the human builder can see.
  Every resource the code touches needs an **explicit, name-based grant** in
  `permissions.grants` (a table name, a folder path like `/knowledge`, a connector
  id). Grants are **portable** (no UUIDs), travel in the bundle, and are **replaced**
  on every import. A missing one fails the run at the first access with
  `MISSING_WORKLOAD_RESOURCE_GRANT`, naming the resource.

Put together: a function is a narrow, granted capability exercised **on the invoking
user's behalf**. Design the input/output as a small typed contract; design the grants
as the exact set of resources it touches — nothing wider.

> Scaffold it: `lemma functions init save_expense` writes `save_expense.json` +
> `code.py` with the required `#…_type_name` headers; `lemma functions grant
> save_expense expenses:read,write` fills `permissions.grants`. Edit, then import.

## Anatomy

Bundle shape (folder name **must equal** the function `name`):

```text
my-pod/functions/save_expense/
  save_expense.json
  code.py
```

`save_expense.json` — note: **no input/output schemas here**, they are derived from
the code headers:

```json
{
  "name": "save_expense",
  "description": "Normalize and save an expense.",
  "type": "API",
  "code": {"$file": "code.py"}
}
```

`type: "API"` = synchronous request/response (the run blocks and returns the result).
`type: "JOB"` = long-running background work (the run is created, executes async; you
poll it). Use `API` for quick request/response and `JOB` for anything that may exceed
the request timeout.

A caller that cannot hold a request open for the whole run (a browser, a slow API
function) starts it without waiting: `{"wait": false}` on the run endpoint answers
202 with the run pending. The SDKs always run this way: `functions.run(name, input)`
queues the run and reads it back until it finishes (a JOB's too; `timeout=` /
`timeoutMs` to stop waiting), so no request is held open for the run. To queue
without waiting, `functions.runs.start(name, input)`, then
`functions.runs.wait(name, run_id, timeout=...)` (TypeScript: `runs.start` /
`runs.wait`). `functions.run` and `runs.wait` raise `FunctionRunFailed`
(TypeScript: `FunctionRunFailedError`) with the run's `error` and `logs` when the
run finished FAILED or CANCELLED; `lemma functions run` prints both and exits 1.

`code.py` — the contract, in full:

```python
#input_type_name: SaveExpenseInput
#output_type_name: SaveExpenseResult
#function_name: save_expense

from pydantic import BaseModel
from lemma_sdk import FunctionContext, Pod

class SaveExpenseInput(BaseModel):
    merchant: str
    amount: float

class SaveExpenseResult(BaseModel):
    record_id: str

async def save_expense(ctx: FunctionContext, data: SaveExpenseInput) -> SaveExpenseResult:
    pod = Pod.from_env()
    record = pod.table("expenses").create(
        {"merchant": data.merchant, "amount": data.amount, "status": "submitted"}
    )
    return SaveExpenseResult(record_id=str(record["id"]))
```

Rules:

- The header comment lines are **required and validated**: `#input_type_name`,
  `#output_type_name`, `#function_name` (must equal the resource/folder name), and
  `#config_type_name` when the code defines a config model. An optional
  `#python_packages` header (see below) declares pip dependencies. Only the
  **first 8 lines** are scanned, and scanning stops at the first line that isn't a
  `#key: value` comment — a header below that is silently ignored, and you get
  *"Missing function code header(s)"*.
- Handler signature is `(ctx: FunctionContext, data: <InputModel>) -> <OutputModel>`,
  async or sync.
- `FunctionContext` fields: `ctx.pod_id`, `ctx.function_id`, `ctx.user_id`,
  `ctx.user_email` and `ctx.user_name` (the **invoking** user — your delegated
  identity; all `None` when a contact's conversation called it, and `user_name` is
  also `None` for a person who gave no name, so greet by email then),
  `ctx.contact_id` (that contact, else `None`), `ctx.config`, `ctx.pod` (a ready
  `Pod` client — see below), and `ctx.deadline` / `ctx.remaining_seconds()` (when the
  run is stopped). In the environment: `LEMMA_USER_NAME`, `LEMMA_FUNCTION_DEADLINE`.
- A few seconds before its deadline a run is cancelled — `CancelledError` in async
  code, `TimeoutError` in sync code — and fails as timed out with what it printed so
  far. Check `ctx.remaining_seconds()` in long loops and stop early instead.
- Each run gets its own `TMPDIR` (also `tempfile.gettempdir()`), deleted when the run
  ends, and **starts in it**: a relative path such as `open("out.csv", "w")` lands
  there too. Anything worth keeping goes to pod files or a table.
- The deadline defaults to 2 minutes for an `API` function and 10 for a `JOB` (a
  deployment may change both; read `ctx.deadline`). Work longer than that belongs on
  a pod machine (`ctx.machines`, below).
- A result is capped at 8 MiB of JSON; past that the run fails saying so. The input
  travels in a ~1 MiB invocation body (413 past it). Pass a file path or record id
  for anything large, either way.
- Keep input/output models small and JSON-serializable. Return ids and compact
  summaries, not big record lists.
- A function is only runnable once it reaches **`READY`**, which happens when it is
  imported *with code*. A function row created without `code` stays `DRAFT` and
  every run fails with *"Function has no ready executable revision"*.
- Every import that changes the code builds a new **revision**. `lemma functions revisions list <name>`
  shows them (the live one marked), `revisions get <name> r5` its code, and
  `revisions promote <name> r5` rolls back with no rebuild, restoring that
  revision's schemas too.

## Python package dependencies

The function sandbox is **deliberately minimal**: `httpx`, `lemma-sdk`, `pydantic`,
`starlette`, `uvicorn`, and OpenTelemetry. `pandas`, `numpy`, `matplotlib` and
friends are **not** there — that list belongs to the agent's *machine* image,
which is a different environment. `import pandas` in a function
with no `#python_packages` fails at run time.

To use any other PyPI package, declare it in a `#python_packages:` header line:

```python
#input_type_name: ScrapeInput
#output_type_name: ScrapeResult
#function_name: scrape_page
#python_packages: beautifulsoup4, lxml

import bs4  # installed before the function runs
from pydantic import BaseModel, ...
```

- Each entry is a PyPI name with an optional `[extras]` and version specifier —
  e.g. `pandas`, `pandas==2.2`, `requests[socks]`, `numpy>=1.0,<2.0`. Entries are
  split on **whitespace** (a trailing comma is tolerated, so `pandas, numpy` is
  fine — but `pandas,numpy` with no space is one invalid token and is rejected).
  URLs, paths, and pip flags are rejected. Max 30 packages, 128 chars each.
- **Packages are installed at import time, not at run time.** `lemma pods import`
  resolves and vendors them into an immutable, content-addressed artifact, so the
  slow step is the import; runs just download and cache that artifact. A bad
  package name therefore fails your **import**, not your first call.
- Wheels only (`--no-build`), targeting Python 3.14 / `x86_64-manylinux_2_28`. A
  package that ships only a source distribution cannot be installed.
- This environment is **not** shared with `execute_python`, which runs on the
  agent's machine. Two separate environments.

## The in-function SDK — `ctx.pod`

The function sandbox binds a client to the invocation, so the shortest path is the context
you were handed:

```python
# the handler's name is whatever `#function_name:` declares — not `execute`
async def save_expense(ctx: FunctionContext, data: SaveExpenseInput) -> SaveExpenseResult:
    pod = ctx.pod              # already authenticated for this invocation
```

`Pod.from_env()` is equivalent and is what you want in a helper that doesn't have
`ctx` to hand. The runtime also exports `LEMMA_TOKEN`, `LEMMA_BASE_URL`,
`LEMMA_POD_ID`, `LEMMA_ORG_ID`, `LEMMA_USER_ID`, and `LEMMA_USER_EMAIL`.

```python
from lemma_sdk import Pod
pod = Pod.from_env()        # authenticated as the invoking user, with this function's grants
```

**What that identity means** is the part people get wrong. The call runs as the
**invoking user**, so RLS tables scope to *their* rows and `/me` is *their* tree — but
the user's own access is a **ceiling, not a substitute for grants**. Both halves have
to hold: the function needs its own explicit grant on every table, folder, and
connector it touches (or `MISSING_WORKLOAD_RESOURCE_GRANT`, even though the user could
do it by hand), *and* the invoking user must be able to do the same thing themselves
(or `DELEGATION_EXCEEDS_INVOKER`, which no amount of granting fixes). See
`authorization-model.md` §2.

`Pod` exposes resource facades (all synchronous): `pod.records` / `pod.table(name)`,
`pod.files`, `pod.connectors`, `pod.workflows`, `pod.agents`, `pod.conversations`,
and `pod.query(sql)`. Single-record helpers return plain dicts; list/query helpers
return typed response objects — call `.to_dict()` on those to get plain data. Errors
raise `LemmaAPIError` with `.status_code`, `.message`, `.code`.

> **Read the SDK source when unsure.** The Python SDK is installed **on the agent's
> machine**, and its source is readable where the interpreter found it — that
> is where you author and inspect it. (Don't shell out to these paths from
> function code; the function sandbox is a different machine.) When you need an
> exact method signature, argument name, or response shape, read it directly
> instead of guessing:
> ```bash
> SDK="$(python -c 'import lemma_sdk; print(lemma_sdk.__path__[0])')"
> cat "$SDK/resources/data.py"        # tables, records, queries
> cat "$SDK/resources/files.py"       # files
> cat "$SDK/resources/connectors.py"  # connector operations
> ls  "$SDK/resources/"               # every facade
> ```

### Response shapes (the #1 gotcha)

Response shapes differ by operation:

| Call | Returns | How to read it |
| --- | --- | --- |
| `records.create / get / update`, `table.create / get / update` | bare record dict | `record["id"]`, `record["status"]` |
| `records.list`, `table.list` | `RecordListResponse` — **one page** (default `limit=20`) | `.to_dict()["items"]`; `.next_page_token` for the rest |
| `records.list_all`, `table.list_all` | `list[dict]` — every matching row, paged for you | use directly |
| `records.bulk_create / bulk_update / bulk_delete`, `table.bulk_*` | integer affected-row count | use directly |
| `pod.query(sql)` | `DatastoreQueryResponse` | `.to_dict()["items"]` |
| `connectors.execute(...)` | `OperationExecutionResponse` | `.to_dict()["result"]` |
| `connectors.get(slug)` / `connectors.list()` | `PodConnectorResponse` / `PodConnectorListResponse` | `.status`, `.can_use`, `.can_read`; `.items` |

### Tables and records — full CRUD

These reads/writes run **under the invoking user's RLS scope**: on an RLS table you
only see and write that user's rows; on a shared table you see the whole team's. See
`tables.md` for the RLS model.

```python
t = pod.table("tickets")                       # bound helper for one table

# create
row = t.create({"title": "Refund", "status": "new", "priority": "high"})
ticket_id = row["id"]

# read
row = t.get(ticket_id)

# update (only the fields you pass change)
t.update(ticket_id, {"status": "resolved"})

# delete
t.delete(ticket_id)

# write many rows -- ONE request. Never loop t.create(): from inside a sandbox
# every call is a round trip back to the API, so 50 rows in a loop costs 50 of
# them and dominates the whole function's runtime.
t.bulk_create([{"title": f"Refund {i}", "status": "new"} for i in range(50)])

# list with filters + sort -- ONE page (default limit 20; more rows are silently
# cut, with next_page_token set). Anything that must be complete -- a report, an
# export, a reconciliation -- uses list_all(table, filter=..., sort=...) instead.
rows = pod.records.list(
    "tickets", limit=50,
    filter=[
        {"field": "status", "op": "eq", "value": "new"},
        {"field": "priority", "op": "ne", "value": "low"},
    ],
    sort=[{"field": "created_at", "direction": "desc"}],
).to_dict()["items"]

# aggregate / join with raw read-only SQL (also RLS-scoped to the invoking user)
totals = pod.query(
    "select status, count(*) as total from tickets group by status"
).to_dict()["items"]
```

### Bulk record operations

Use these whenever you touch more than a couple of rows — one round-trip instead of N.
All three also exist on the bound helper (`t.bulk_create(rows)`,
`t.bulk_update(rows)`, `t.bulk_delete(ids)`), so holding a `pod.table(...)`
handle is never a reason to fall back to a per-row loop.

```python
# bulk create: list of row dicts (no id; ids are generated)
created_count = pod.records.bulk_create("ticket_events", [
    {"ticket_id": ticket_id, "kind": "created"},
    {"ticket_id": ticket_id, "kind": "triaged"},
])

# bulk update: each item is a FLAT dict that MUST include the primary key
updated_count = pod.records.bulk_update("tickets", [
    {"id": id_a, "status": "resolved"},
    {"id": id_b, "status": "waiting_approval", "priority": "urgent"},
])

# bulk delete: list of primary-key values
deleted_count = pod.records.bulk_delete("tickets", [id_a, id_b])
```

### Files

Pod files are **searchable by path** and **fully readable via converted markdown** —
`download_markdown` gives you the whole document (page-marked), `search` gives you
indexed chunks with page numbers, `download_child` fetches a rendered page image.
`/me` here is the **invoking user's** private tree. (Full file model: `files.md`.)

```python
hits = pod.files.search("refund policy")                        # indexed chunks (with pages)
md   = pod.files.download_markdown("/knowledge/policy.pdf")      # converted markdown bytes (page-marked)
pg   = pod.files.download_child("/knowledge/policy.pdf/pages/page_0003.jpg")  # one page image (bytes)
raw  = pod.files.download("/knowledge/policy.pdf")               # exact original bytes
pod.files.upload("/tmp/summary.md", directory_path="/reports", description="Weekly summary")
pod.files.write_text("/me/notes/draft.md", "first line")
```

Note the paths: shared files live at `/knowledge`, `/reports`, … (**no** `/pod`
prefix); personal files at `/me/...`. The grant `resource_name` is the stored path
**without any prefix** — `resource_name: "/knowledge"`.

#### File URLs (to put a link in an email, chat message, or record)

Two kinds — choose by **who opens the link**:

```python
# 1) Authenticated in-app link — for pod MEMBERS (they open it while signed in).
urls = pod.files.get_url("/reports/summary.pdf")
urls.app_url      # in-app file URL (permanent; opens for a signed-in member)
urls.url          # short-lived direct-download URL
urls.expires_at   # when urls.url stops working

# 2) Public signed link — for anyone OUTSIDE the pod (no login). Expiring + hit-capped
#    so a leaked link to a big file can't run up egress.
link = pod.files.create_signed_url("/reports/summary.pdf")                       # defaults: 24h, 200 downloads
link = pod.files.create_signed_url("/reports/summary.pdf",
                                   expires_seconds=604800, max_hits=5)           # 7d, 5 downloads
link.signed_url   # https://<api>/public/s/<code>  — short, copy-pasteable
link.expires_at
link.max_hits     # effective cap (max 7d / 1000 hits; out of range is a 422)
```

Rule of thumb: **pod member → `get_url().app_url`; external recipient →
`create_signed_url().signed_url`.** Never paste raw file bytes or an internal storage
path into a message.

### Connector operations (calling external apps)

`pod.connectors.execute(connector, operation, payload)` runs a third-party
operation through one of the **pod's connectors**, named by its slug — the
function never touches raw credentials. A PER_MEMBER connector runs as the
invoking member's own account, a SHARED one as the account its owner shared.
Discover the exact operation id and payload from the CLI first
(`lemma connectors pod-operations <slug> …` — see `connectors.md`); the payload
shape is operation-specific. The response is
`{"result": …}` — unwrap with `.to_dict()["result"]`.

```python
# Send an email via Gmail (then send a public file link from above)
sent = pod.connectors.execute(
    "gmail",                            # the pod connector's slug
    "gmail_send_email",                 # operation id from discovery
    {
        "recipient_email": data.to,
        "subject": "Your report is ready",
        "body": f"Download (link expires in 7 days):\n{link.signed_url}",
    },
).to_dict()["result"]

# List the next calendar events
events = pod.connectors.execute(
    "gcal",
    "googlecalendar_events_list",
    {"calendarId": "primary", "maxResults": 10, "singleEvents": True, "orderBy": "startTime"},
).to_dict()["result"]
```

Operation ids and payload keys differ between connector **kinds** (`http` vs
`composio`) — always confirm with `lemma connectors run <slug> <operation> --dry-run`
(prints the input schema) for the kind your org installed. Nothing takes an account: the pod connector decides it. A member
with no account on a PER_MEMBER connector gets `CONNECTION_REQUIRED`, and the
SDK error carries `err.connect_url` — let it surface. The pod connector must be
granted to the function (`resource_type: "connector"` — see Permissions below).

To look before calling, read the connector with the same grant:
`pod.connectors.get("gmail")` answers its `status` (`READY`, `NEEDS_ACCOUNT`, …),
`can_use` (every operation) and `can_read` (only its read-only operations — what a
`connector.read` grant gives). `pod.connectors.list()` lists the pod's connectors.
Neither needs access to the rest of the pod, and neither shows a shared account's
email or name to a function that may not manage the pod's connectors.

```python
gmail = pod.connectors.get("gmail")
if not gmail.can_use:
    raise RuntimeError(f"gmail is {gmail.status}; this function cannot send through it")
```

### Workflows, agents, conversations

```python
run = pod.workflows.create_run("ticket-intake")
if run.active_wait and run.active_wait.wait_type == "HUMAN":
    run = pod.workflows.submit_form(str(run.id), node_id=run.active_wait.node_id, inputs={"ticket_id": rid})
# A run about one record: read as you, it becomes start.payload, as a table
# trigger's change would. An app does the same with
# client.workflows.runs.create(name, { about: { table, recordId } }).
run = pod.workflows.create_run("prepare-meeting", about=("meetings_work", rid))
conv = pod.conversations.create_for_agent("triage-agent", title="Triage")
pod.conversations.send(str(conv.id), "Classify ticket " + rid)
# Tell the person this function runs as (needs pod:/:notify-self):
pod.channels.notify_me("Three meetings tomorrow; briefs are ready.")
# Tell one other member: a pod member id, user id or email (needs pod:/:notify-member):
sent = pod.channels.notify(to=oncall_user_id, text="INC-0042 is open. Ack it in the app.")
# Where it was pushed: each delivery's status is PENDING, SENT, FAILED, SKIPPED or DEAD
pod.channels.notice(oncall_user_id, sent.message_id).deliveries
# Post in one group channel (needs channel:<channel id>:post); mention kinds are
# MEMBER, AGENT or CONTACT, in any case:
pod.channels.post(digest_channel_id, "Today's digest is ready.",
                  mentions=[{"kind": "MEMBER", "id": lead_user_id}])
```

All are said by the pod's agent on the run's person's behalf, share a limit of
20 a minute per person (a function also has its own 10 notices to members a
minute), and are refused to a person-less run; see `authorization-model.md`
("Telling people something") and `modelling-patterns.md` §3.

### Machines (`ctx.machines`)

A function that needs a real computer — a build, a long script, Docker — runs it
on a pod machine rather than in its own minimal sandbox. `ctx.machines` (the same
object as `ctx.pod.machines`) acts as the run, so it reaches only pod machines the
function holds a `machine.use` grant on, never a person's own `me` — a machine
without that grant reads as not found, and the error says to grant it:

```python
result = ctx.machines.run("pod:builder", "npm ci && npm test")
if result.exit_code != 0:
    raise RuntimeError(result.output[-2000:])
```

Paths on a machine are under `/home/user` (projects in `/home/user/lemma`).

For `git` and `gh` against GitHub, name the pod's GitHub connector; the
credential is the function's (its person's account, or the organization's
GitHub App) and is removed when the process ends:

```python
from lemma_sdk.resources.machines import GitCredentials

ctx.machines.run(
    "pod:builder",
    "git clone https://github.com/acme/api && cd api && make test",
    git_credentials=GitCredentials(connector="github", repositories=["acme/api"]),
)
```

`access="read"` (the default) needs a `connector.read` grant; `"write"` needs
`connector.use` and can also open pull requests. A connector that acts as the
GitHub App needs `repositories` (one owner); its token lasts an hour, so start
git work as its own process rather than holding one open. A pod machine takes
only the App: a connector that runs as a person's account is refused there
(`GIT_CREDENTIALS_ACCOUNT_ON_POD_MACHINE`), and on the person's own machine it
always needs `connector.use`.

### Decisions (classify, route, triage)

`pod.decisions.make` answers closed questions about one piece of evidence: a
choice, several choices, yes/no, or a short integer scale. Use it instead of an
agent run when the output is a label you will branch on or store. Nothing is
stored; write the answer wherever it matters (a record field, say). It needs no
grant: any function in the pod may ask.

```python
QUESTIONS = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "description": "What is the ticket about?",
                     "oneOf": [{"const": "billing", "description": "Charges, refunds"},
                               {"const": "bug", "description": "Something broken"},
                               {"const": "other", "description": "Anything else"}]},
        "urgent": {"type": "boolean", "description": "Does it need a reply today?"},
    },
}
result = pod.decisions.make(
    instruction="Triage incoming support tickets for the billing team.",
    evidence={"subject": ticket["subject"], "body": ticket["body"][:20_000]},
    schema=QUESTIONS,
    examples=[{"evidence": "Refund my last invoice", "answers": {"category": "billing"}}],
)
answer = result.answers["category"]
unsure = answer.value is None or (answer.confidence is not None and answer.confidence < 0.7)
category = None if unsure else answer.value     # "billing", or None for a person to look at
```

- Each property's `description` is the question. Allowed shapes only: a string
  `enum` (or `oneOf` of `{const, description}`), an array of one with
  `uniqueItems: true`, `boolean`, or `integer` with `minimum`/`maximum` (2-11
  levels). Free text and open-ended numbers are refused (422).
- Unsure is `value is None` **or** `confidence` set and below your threshold —
  route that to a person rather than guessing. Check both: the default model
  provider answers `None` when the evidence did not support an answer and never
  sets `confidence`; the `typesafe` provider always answers its most probable
  value and sets `confidence` to that value's probability. Pick the threshold
  per question, by what a wrong answer costs.
- Evidence over 64 KiB is refused, not cut: send the part that matters.
- To judge a picture (a receipt photo, a slide), pass `images=["/receipts/0042.jpg"]`
  — up to 4 files of this Lemma, PNG, JPEG, WebP or GIF — with or without
  `evidence`. They are read with the function's own access, so it needs a read
  grant on those files. Only a deployment whose decision model reads images
  answers; otherwise the call fails with 422 `DECISION_IMAGES_UNSUPPORTED`.
- Examples are how answers improve: keep corrected cases in a table and pass the
  recent ones in `examples`.
- 429 and 503 mean ask again later; for a table of rows, loop in a JOB function
  or a workflow `loop`, one decision per row.

## Permissions (workload grants)

**A newly created function can access nothing** — zero default access, no matter what
the builder can see. Every resource the code touches must be granted explicitly, or
the run fails at the first access. Grants are **name-based** (reference resources by
the names you already use — no UUID copying) and **portable** (they resolve against
whatever pod you import into):

```json
{
  "grants": [
    { "resource_type": "datastore_table", "resource_name": "expenses",
      "permission_ids": ["datastore.table.read", "datastore.record.read", "datastore.record.write"] },
    { "resource_type": "folder", "resource_name": "/reports",
      "permission_ids": ["folder.read", "folder.write"] },
    { "resource_type": "connector", "resource_name": "gmail",
      "permission_ids": ["connector.use"] }
  ]
}
```

`resource_name` per type:

| `resource_type` | `resource_name` is… | example |
| --- | --- | --- |
| `datastore_table` | the table name | `expenses` |
| `folder` | the **stored folder path, no prefix** | `/reports`, `/knowledge` |
| `connector` | the pod connector's slug | `gmail`, `support-inbox` |

A function is granted a pod connector, never an account: which account it runs
as is the connector's mode (each member's own, or one shared account). See
`authorization-model.md` §8.

> **File grants take the bare path.** The grant `resource_name` for a folder is the
> path as stored — `/knowledge`, `/reports` — with **no** `/pod` (or any) prefix.
> Folder grants **cascade**: granting `/knowledge` covers every file and subfolder
> beneath it. `/me` is the invoking user's own tree and needs no grant.

Grants live in the bundle: `lemma pods export` embeds each function's current grants
under `permissions.grants`, and `lemma pods import` **replaces** the function's grants
with that list on every upsert (create and update). The bundle is the source of
truth — removing a grant from the JSON and re-importing revokes it. You can also
manage grants directly:

```bash
lemma functions grant save_expense expenses:read,write /reports:read,write connector:gmail:use
lemma functions permissions replace save_expense --file payloads/save_expense.permissions.json
# ...or, without writing a payload file at all:
lemma functions permissions add save_expense expenses:read,write /receipts:read
lemma functions permissions replace save_expense --from-bundle ./my-pod   # push what the bundle declares
lemma functions permissions get save_expense
```

A run failing with `MISSING_WORKLOAD_RESOURCE_GRANT` names the resource it tried to
reach — add exactly that grant and retry.

### Keeping a function from the assistant

A function your app (or workflow) calls only after a check of its own — "claim"
behind a daily limit, "pay" behind a confirmation — must not be one the Lemma's
assistant can run by name, or it will step around the check. Set
`"assistant_invoke": false` (create, `PATCH`, or the bundle JSON):

- the assistant is not shown it, and running it is refused with 403
  `FUNCTION_NOT_FOR_ASSISTANT`;
- a person, your apps (in Lemma and framed in an AI tool), workflows, schedules,
  other functions, and an agent you granted it still run it.

Give the assistant a function that does the checked thing instead (one that checks
the limit, then claims), or let it open the app. It still reads the function to
build with it. This narrows what the assistant chooses to do; it is not access
control, since the assistant acts with the person's access and someone who may edit
the function can turn it back on. `contacts_invoke` is separate and unaffected.

### Opening a function to contacts

`PUT /pods/{pod}/functions/{name}/contacts` `{"contacts_invoke": true}` lets a
contact's conversation call it (the `contact_function` tool). It runs as its owner's
runs do, held to its own grants, and receives the asking contact as `contact_id` in
its input — set by the platform, never by the model. Its output goes to the agent
answering the contact, so return only what that person may be told. See
`people-outside.md`.

To match the person against your own records (orders placed by email, projects kept
under a phone number), also declare `contact`. The platform fills it with the
handles something **proved** they hold — a WhatsApp or Telegram sender, an
authenticated email sender, an email code they entered, your site's signed token —
and never one the model was told or a member typed in:

```python
class ProvedContact(BaseModel):
    id: str
    emails: list[str] = []        # lower-cased
    phones: list[str] = []        # E.164, "+14155550100"
    telegram_ids: list[str] = []
    host_ids: list[str] = []      # "host:{issuer}:{your user id}"
    slack_ids: list[str] = []
    teams_ids: list[str] = []

class OrderStatusInput(BaseModel):
    contact_id: str | None = None
    contact: ProvedContact | None = None   # None for an anonymous form submission
    order_number: str | None = None
```

Match on `contact.emails` / `contact.phones`, not on an address in another field:
anybody can type somebody else's. A function that does not declare `contact` is not
sent it. Every list may be empty — an unconfirmed web visitor has no proved handle —
so say "I can't find that under your details" rather than widening the search.

### Exposing a function as an agent's tool

Grants also flow the other way: grant an **agent** `function.execute` on a function
(`resource_type: "function"`, `resource_name: <function-name>`) and the function
becomes a callable tool (`function_<name>`) for that agent, with the function's input
schema as the tool arguments. This is the clean way to give an agent deterministic,
auditable capabilities mid-conversation.

**A function tool needs exactly one grant.** `function.execute` on the parent implies
`function.read`, so that single grant covers both discovering and running the tool.
The function runs under **its own** FUNCTION principal with **its own** grants — the
same identity it has when run directly or as a job — so you grant the tables / files /
connectors it touches to the **function**, never mirrored onto the parent. A
`MISSING_WORKLOAD_RESOURCE_GRANT` from a tool call names the resource the *function*
lacks; fix it on the function.

Use the shorthand or the bundle JSON:

```bash
lemma agents grant <parent> function:<fn>:execute
```
```jsonc
{ "resource_type": "function", "resource_name": "<fn>",
  "permission_ids": ["function.execute"] }
```

See `agents.md` → "Agents & Functions as Tools" and `authorization-model.md` §6 for
the full model.

## Config

For durable settings (thresholds, target folders, operation names), define a config
model and header:

```python
#config_type_name: SaveExpenseConfig

class SaveExpenseConfig(BaseModel):
    default_status: str = "submitted"

# in the handler:
status = ctx.config.default_status if ctx.config else "submitted"
```

Secrets belong in connected connector accounts, **never** in function config or code.

## Patterns

**Validate-then-write (the reliable verb).** A workflow's FUNCTION node maps fields in;
the function validates, normalizes, and does a coordinated multi-row write under the
invoking user's identity, returning ids. Keep all the "must be exact" logic here, out
of the agent.

```python
async def record_approval(ctx, data: RecordApprovalInput) -> RecordApprovalResult:
    pod = Pod.from_env()
    pod.table("requests").update(data.request_id, {"status": "approved" if data.approved else "rejected"})
    pod.records.bulk_create("request_events", [
        {"request_id": data.request_id, "kind": "decided", "approved": data.approved},
    ])
    return RecordApprovalResult(request_id=data.request_id)
```

**Extract-from-document.** Read the converted markdown of a granted file, parse, write
structured fields back to a record — the "files → tables" handoff (`files.md`). Grant
the folder `folder.read` and the table `datastore.record.write`.

**Send a report link.** Generate a file, then a *public* signed URL, then email it via
a granted connector — see the connector example above. Grant the folder and the
connector.

**Deterministic agent tool.** Expose the function to a coordinator agent so the LLM
can call it mid-conversation for an auditable write — see "Exposing a function as an
agent's tool" and `agents.md`.

## Test loop

```bash
lemma pods import ./my-pod/functions/save_expense --dry-run
lemma pods import ./my-pod/functions/save_expense
lemma functions run save_expense --data '{"merchant":"Delta","amount":420.0}'
lemma functions run save_expense --file payloads/save_expense.input.json
lemma --output json functions run save_expense --data '{...}'   # parse output_data/status/logs

# `run` waits by default for API *and* JOB; pass --no-wait to fire and inspect
# later (--wait-timeout defaults to 180s). To debug past runs:
lemma functions runs list save_expense          # recent runs (latest first)
lemma functions runs get save_expense <run-id>  # status, input, output, logs, error
```

Failed runs return `error` and `logs` (stdout/stderr) on the run object. Iterate by
editing `code.py` and re-importing — code updates are cheap. `functions runs list/get`
make past runs inspectable, so debugging is not a black box.

## Limits & gotchas

- **Schemas follow the code.** `input_schema`, `output_schema`, and `config_schema`
  are re-extracted from your Pydantic models on **every** code-bearing create or
  update, import included. Edit the models and re-import; there is no need to
  delete, recreate, or version the name.
- **Zero default access.** A function with code but no grants fails at the first
  table/file/connector touch with `MISSING_WORKLOAD_RESOURCE_GRANT` — grant exactly
  what the named resource asks for. Grants are replaced wholesale on import.
- **Delegated, not elevated.** A function cannot see another user's RLS rows or
  another user's `/me` — it runs as the invoking user. If you need cross-user reads,
  that's an admin path (`mode=ADMIN` on a query, table-admin permission), not a
  function default.
- `#function_name` must match the resource/folder name or import fails.
- Python syntax is parsed at import; imports beyond the pre-installed or declared
  packages fail at execution — declare extra deps via `#python_packages` (see
  *Python package dependencies*).
- API-type functions have a request/response timeout — use `type: "JOB"` for anything
  long-running.
- Test both happy and failure paths before wiring the function into a workflow.

## Verify

```bash
lemma functions run save_expense --data '{"merchant":"Test","amount":1.0}'
lemma records list expenses --limit 3          # confirm the write actually happened
lemma functions permissions get save_expense   # grants present
lemma functions runs get save_expense <run-id> # logs/error on a failure
```

## See also

- The model → `pod-model.md` · structured data the function reads/writes → `tables.md`
- Documents/RAG the function reads → `files.md` · external apps it calls →
  `connectors.md`
- Calling a function from an agent → `agents.md` · from a graph → `workflows.md`
- Running a function on a timer or an event (a schedule cannot target one) →
  `modelling-patterns.md` §1
- Operate an existing pod's functions → the `lemma-user` skill
