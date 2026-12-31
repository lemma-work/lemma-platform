# CLI, Bundles, And Import/Export

The Lemma CLI (`lemma`) is the builder's primary tool. The bundle (a local pod directory) is the unit of work: edit files, import with upsert, test, repeat.

## Auth And Context

```bash
lemma auth login            # browser-based login; stores session per server
lemma auth status
lemma servers list          # multiple backends (cloud/local) supported
lemma orgs list             # select default org
lemma pods list             # marks the currently active pod

lemma orgs members                              # org members; update --role / remove
lemma orgs invitations create sam@example.com --pod <pod> --pod-role POD_USER
lemma pods members add dana@example.com --role POD_EDITOR   # update --role / remove
lemma pods roles list                           # system + custom; create/update/delete,
                                                # permissions / set-permissions
lemma pods join-requests list                   # approve / reject <id-or-email>

lemma doctor                # client/server version skew + duplicate installs
lemma update                # upgrade this CLI in place (--version to pin one)
```

**When a command behaves nothing like this document, check the CLI's own version
first** — `lemma doctor` names a skew between the client and the server it is talking
to, and `lemma update` fixes it in place. That is a cheaper first move than
re-reading a payload shape.

Config lives in `~/.lemma/config.json` (active server, token, default org/pod). Resolution precedence for org/pod: CLI flags (`--org`, `--pod`) → env vars → project `.lemma.<server>.env` → project `.lemma.env` → stored defaults → interactive selection.

Environment variables (pre-set on Lemma machines — use them, don't bootstrap):
`LEMMA_TOKEN`, `LEMMA_BASE_URL`, `LEMMA_ORG_ID`, `LEMMA_POD_ID`, `LEMMA_SERVER`.

**Develop once, deploy to any server/pod.** A project's server and pod change together (local stack vs. cloud), so the CLI reads committed `.lemma.<server>.env` files keyed by the active server (Vite's `.env.<mode>` model). `lemma app init` and `lemma pods create --with-starter` write them; you can also hand-edit:
- `.lemma.env` — base; may set the folder's default `LEMMA_SERVER`.
- `.lemma.<server>.env` — per-server binding (`LEMMA_POD_ID`, optional `LEMMA_ORG_ID`).

Then `lemma pods describe` uses the folder's default server while `lemma --server lemma-cloud apps deploy` targets cloud — same repo, no global switching. The CLI loads the nearest anchor walking up (ceiling: git root / `$HOME`); active server resolves as `--server` → `LEMMA_SERVER` → base file → config `active_server`. Gitignored `.lemma.<server>.env.local` overrides per-machine; real env always wins (a real `LEMMA_TOKEN`, e.g. on a Lemma machine, skips the files). A command that needs a pod on an unbound server fails with `No pod bound for server '<server>'`. `lemma config show` reports the resolved server + applied files. No secrets in these files.

Scripting conventions:

- Default output is a compact, complete table/detail view (schemas included) — prefer it; it costs far fewer tokens than JSON. Use `--output json` (or `--json`) only to pipe/save: `lemma --output json tables list`. Add `--full` to expand folded fields.
- Payloads everywhere take `--data '<json>'` (`-d`) or `--file path.json` (`-f`).
- `--pod <id-or-slug>` overrides the target pod per command.
- Destructive commands prompt; pass `--yes` for agent/CI runs.
- **Errors go to stderr, results to stdout.** So `lemma --json … > out.json` leaves a
  file that is either valid JSON or empty — a failure never lands in it as prose. When
  a script's output is empty, read stderr before assuming the pod is empty.

## Bundle Format

```text
my-pod/
  pod.json
  connectors/<slug>/<slug>.json   # a pod connector: catalog connector + mode, never an account
  tables/<TableName>/<TableName>.json
  functions/<name>/<name>.json    # includes permissions.grants (exported automatically)
  functions/<name>/code.py
  agents/<name>/<name>.json       # includes permissions.grants (exported automatically)
  agents/<name>/instruction.md
  workflows/<name>/<name>.json
  schedules/<name>/<name>.json
  surfaces/<name>/<name>.json     # name defaults to the lowercased platform: surfaces/slack/slack.json
  machines/<name>/<name>.json     # a shared pod machine
  apps/<name>/<name>.json
  apps/<name>/source/            # Vite app project (built on import/deploy), OR a
                                 #   no-build site (index.html, no package.json)
  apps/<name>/html.html          # OR a single no-build HTML app (uploaded as-is)
  files/<folder>/.folder.json     # folder metadata (bytes travel only if you exported --folder)
  payloads/                        # local test fixtures, not imported as pod resources
  README.md                        # setup, seed, and verification runbook
```

Rules:

- **Scaffold, don't hand-write.** `lemma <resource> init <name>` writes a near-runnable, commented bundle file with the right shape and folder==name wiring; edit it, then import. `lemma pod init <name>` scaffolds a whole starter pod; `lemma <resource> schema` (or `lemma schema <resource>`) prints the shape for reference. `lemma <agent|function> grant <name> <specs>` merges grants in place, preserving the scaffold's comments.
- **Bundle JSON is JSONC** — `//` and `/* */` comments and trailing commas are allowed (in `.json` files and `$json_file` refs), so scaffolds are self-documenting and forgiving to edit.
- **Folder name must equal the JSON `name` field.** Import validates this.
- Long text/code can live in sidecar files referenced from the JSON:
  - `"code": {"$file": "code.py"}` — raw text file
  - `"instruction": {"$file": "instruction.md"}`
  - `"config": {"$json_file": "config.json"}` — parsed as JSON
- `visibility` (`PERSONAL|POD|RESTRICTED|PUBLIC`, default `POD`) is a first-class field on tables/functions/agents/workflows/schedules and round-trips through export/import.
- `pod.json` is metadata plus the portability variables: `{"name": ..., "description": ..., "icon_url": ..., "format_version": 3, "variables": {...}}`; `format_version` is `4` when the bundle declares a pod connector under `connectors/`, which readers of 3 would skip. A bundle of a newer format than your CLI reads is refused up front: update the CLI.
- **One schedule per GLOBAL workflow.** A GLOBAL workflow takes one schedule per person. A bundle whose new schedules would put two on one new GLOBAL workflow is refused before anything is written: `lemma pods import` creates a workflow with no `mode` as GLOBAL, the server's import as USER. Give each schedule its own small workflow.
- `"home_app": "<app name>"` in `pod.json` is the app the Lemma opens on (otherwise its oldest app). An import sets it only on a Lemma that has no choice and had no other apps; a Lemma that already opens somewhere keeps it, and people change it from the Lemma's Apps tab ("Make it first").
- `payloads/` and `README.md` are ignored by pod import, but they are part of a high-quality handoff: keep sample function/workflow inputs, seed records, and the end-to-end smoke test there.

### Per-resource JSON shapes

```jsonc
// tables/tickets/tickets.json  (enable_rls defaults to true / per-user; set false for shared team data — see tables.md)
{ "name": "tickets", "primary_key_column": "id", "enable_rls": false,
  "columns": [ { "name": "title", "type": "TEXT", "required": true } ], "config": {} }

// functions/score_ticket/score_ticket.json — schemas are DERIVED from code headers, never declared here.
// permissions.grants is part of the bundle: export embeds the function's current grants,
// import REPLACES the function's grants with this list (on both create and update).
// Grants are NAME-based: table name, folder path, or pod connector slug — portable across pods.
{ "name": "score_ticket", "description": "Score a ticket.", "type": "API",
  "code": {"$file": "code.py"},
  "permissions": { "grants": [
    { "resource_type": "datastore_table", "resource_name": "tickets",
      "permission_ids": ["datastore.table.read", "datastore.record.write"] }
  ] } }
// optional: "assistant_invoke": false -- the Lemma's assistant is not shown it and is
// refused if it runs it; apps, workflows, schedules and other functions still run it.
// Export writes the key only when false.

// agents/triage-agent/triage-agent.json — same permissions semantics as functions
{ "name": "triage-agent", "description": "Classifies tickets.",
  "instruction": {"$file": "instruction.md"},
  "toolsets": ["WEB_SEARCH"],   // POD is DERIVED from the grants below — don't list it
  "permissions": { "grants": [ /* exported + upserted like functions */ ] } }

// workflows/intake/intake.json
{ "name": "intake", "description": "...", "start": {"type": "MANUAL"},
  "nodes": [ /* see workflows.md */ ], "edges": [ ... ] }

// schedules/nightly/nightly.json
{ "name": "nightly", "schedule_type": "TIME", "config": {"cron": "0 2 * * *"},
  "workflow_name": "intake", "is_active": true }

// surfaces/slack/slack.json — folder name is the surface's own name (default: the
// lowercased platform). `platform` is required; a bundle without it is rejected.
{ "name": "slack", "platform": "SLACK",
  "default_agent_name": "triage-agent",
  "credential_mode": "CUSTOM", "pod_connector": "slack-shared",
  "is_enabled": true,
  "config": { "channels": [{"channel_id": "C123", "channel_name": "support"}],
              "identity": {"allowed_domains": ["example.com"]} } }

// connectors/support-inbox/support-inbox.json — the folder name is the pod connector's
// slug, which schedules, surfaces and grants name it by. `connector` is the CATALOG id
// (gmail, slack, github), never an installation; a SHARED one carries no account.
// Only these keys are accepted; an id from the source org fails the import.
{ "connector": "gmail", "mode": "SHARED",          // PER_MEMBER | SHARED | APP (github only)
  "required": false,                                // PER_MEMBER: members are asked to connect
  "purpose": "The team mailbox the triage agent answers from." }
// optional: "visibility": "RESTRICTED" (default POD)
// machines/builder/builder.json — a machine the pod's agents share. Billed to the
// org, and it outlives whoever created it. Only `name` is required (`template`
// defaults to `workspace`); the import checks template and size against the plan first.
// Who may use it: editors by role, an agent by naming it as its `machine` (which
// grants it), a `machine:builder:use` grant (`lemma agents grant <agent> machine:builder:use`,
// or `permissions add` live; both merge) in an agent's or function's permissions,
// or live: `lemma machines grants set pod:builder --agent <name> --function <name>`,
// which replaces the whole list: `lemma machines grants list pod:builder` first, and
// pass every agent and function that should keep it.
{ "name": "builder", "display_name": "Builder",
  "template": "workspace-docker",   // workspace | workspace-docker (has Docker)
  "size": "4x8",                    // vCPU x GB; omit for the plan's default
  "run_slots": 2 }                  // runs at once; later runs queue

// apps/ops-app/ops-app.json
{ "name": "ops-app", "description": "...", "public_slug": "ops-app" }

// files/knowledge/.folder.json
{ "description": "Support playbooks", "visibility": "POD" }
```

## Minimal Quickstart Bundle

The smallest thing that imports and does something: one shared table, one agent
granted to read it. Scaffold it, then import.

```bash
lemma pods create demo --org <org>            # import never creates the pod shell
lemma pod init demo --no-starter              # writes pod.json + README.md + AGENTS.md
cd demo
lemma tables init tickets --shared            # tables/tickets/tickets.json (enable_rls:false)
lemma agents init triage                      # agents/triage/{triage.json,instruction.md}
lemma agents grant triage tickets:read,write  # merges into permissions.grants
lemma pods import . --pod demo --dry-run && lemma pods import . --pod demo
lemma records create tickets --pod demo --data '{"title":"smoke","status":"new"}'
lemma agents chat triage "How many open tickets are there?" --pod demo
```

Rename a Lemma, or change its description, with `lemma pods update <pod>
--name "New name" [--description ...]` (only what you pass changes; `--data` takes
the rest of the update body, e.g. `config`). Importing never renames the target
unless you pass `--set-pod-meta`.

A created pod is **not** made the active one, so name it with `--pod` (or
`export LEMMA_POD_ID=<id>`) — otherwise the import lands in whatever pod was
active before. `lemma pods create demo --with-starter` instead scaffolds `./demo`,
imports it and binds that folder to the new pod in one step.

The on-disk result — folder names equal the JSON `name` of each resource:

```text
demo/
  pod.json
  tables/tickets/tickets.json
  agents/triage/triage.json          + instruction.md     (JSON carries permissions.grants)
  README.md
  AGENTS.md
```

```jsonc
// pod.json
{ "name": "demo", "description": "Ticket triage demo", "format_version": 3 }
// tables/tickets/tickets.json
{ "name": "tickets", "primary_key_column": "id", "enable_rls": false,
  "columns": [
    { "name": "title", "type": "TEXT", "required": true },
    { "name": "status", "type": "ENUM", "default": "new", "options": ["new", "open", "closed"] }
  ], "config": {} }
// agents/triage/triage.json
{ "name": "triage", "description": "Answers questions about tickets.",
  "instruction": { "$file": "instruction.md" }, "toolsets": [],
  "permissions": { "grants": [
    { "resource_type": "datastore_table", "resource_name": "tickets",
      "permission_ids": ["datastore.table.read", "datastore.record.read", "datastore.record.write"] }
  ] } }
```

Grow it by adding a folder per new resource and re-importing. File bytes and seed
records are added by CLI after import (and recorded in the README); connected
accounts are each member's own, connected in the pod (see *Pod connectors*).

## Import / Export Semantics

```bash
lemma pods import ./my-pod --dry-run     # validate everything, import nothing
lemma pods import ./my-pod               # upsert by name (default)
lemma pods import ./my-pod/tables/tickets        # single resource
lemma pods import ./my-pod/functions             # one resource collection

lemma pods export ./bundles --force              # export active pod
lemma pods export ./bundles --pod <pod> --resource functions --name score_ticket
lemma pods export ./bundles --exclude apps
```

- **Matching is by `name`** (schedules also match by id; surfaces by their own pod-unique name, which defaults to the lowercased platform — both importers key on that name; files by path). Renaming a resource in the bundle creates a new one — it does not rename.
- **Upsert behavior per resource:** tables → add/remove columns, add ENUM options (options the bundle dropped are kept — rows may hold them), drop a foreign key the bundle no longer declares, update config/visibility (an `enable_rls` change is sent only when it differs, and the server allows it only on an empty table); machines → size/run slots/display name (the template never changes); functions → update description/type/code/config, sending only the fields that differ from the live function, **+ permissions replaced** (the summary says `updated:<fn> (rN)` when the code built a new revision, `unchanged:<fn>` when nothing differed); agents → full update except name **+ permissions replaced**; workflows → graph fully replaced; schedules → config/target update; surfaces → upserted by name; apps → metadata update + rebuild/redeploy if `source/` present; files → folders, then file bytes when `--with-files` was passed to *import*; table rows right after their table is created, when `--with-data` was (so only into new tables).
- **Permissions travel with the bundle.** Export always embeds each function's and agent's `permissions.grants`; import applies them with replace semantics on every upsert — the bundle is the source of truth for what a workload may access. **Present vs absent matters:** a `permissions` block (even `{"grants": []}`) replaces the grants with exactly that list, while omitting the key leaves the workload's existing grants alone. Grants apply in a deferred pass after every resource exists, so cross-references resolve.
- **Import order is dependency order** (`lemma pods import`): pod connectors → tables (+ their rows with `--with-data`) → machines → functions → agents → apps → workflows → schedules → surfaces → file folders → file bytes → function and agent grants. Grants are deliberately deferred to the end, after every resource a grant could name exists.
- **Validation on import:** folder/JSON name match; Python syntax parse; required function headers (`#input_type_name`, `#output_type_name`, `#function_name`, plus `#config_type_name` when a config schema exists); surface `platform` must be present and one of SLACK/TEAMS/TELEGRAM/WHATSAPP/RESEND (Gmail and Outlook are connectors, not surfaces); a function may not have both an inline `"code"` string and a `code.py` beside it (use `"code": {"$file": "code.py"}`); a Vite app `source/` must build (`npm install && npm run build` → `dist/index.html`), while an HTML app (`source/index.html` with no `package.json`, or a single `html.html`) is uploaded as-is with no build. A grant that references a **table, function, agent, workflow, app or machine** the bundle neither creates nor finds in the pod is a **hard failure** (the import aborts before any writes; a table/function/agent/workflow hidden from you is not yours to grant) — and so is a `connector` grant naming a pod connector slug that neither the bundle's `connectors/` nor the target pod declares, and any `connector_account` grant (accounts are never part of a bundle). One naming a **schedule, folder or document** you cannot see is only an **advisory**, since it may exist hidden from you (a document grant is checked against files, a folder grant against folders); if the name really is missing, setting permissions fails at the end of the import. Grants are conferral: you may only import grants you could use yourself. The server's import plan refuses any you can't (`detail.refused` on its `AGENT_GRANTS`/`FUNCTION_GRANTS` step, and a plan warning), and applying that plan fails `403 CONFERRAL_EXCEEDS_HOLDER` before anything is written; the CLI's direct import sets them through the permissions routes, which refuse the same way.
- **Advisories (`[yellow]advisory[/yellow]`, non-fatal):** import and `--dry-run` warn — without blocking — about grants that commonly bite: an agent/function **created with NO grants** (it has zero access and will 403 at runtime — the most common way a fresh pod arrives broken), **connector grants** (a per-member pod connector needs each member to connect their own account; a shared one needs its account shared in the target pod), **destructive grants** (e.g. `datastore.table.delete`) giving standing authority with no runtime approval prompt, a `SUBAGENTS` agent with no `agent` grants being able to spawn only copies of itself, and a **function whose code names a table it holds no grant on** (`pod.table("x")`, `records.*("x", …)`, `tables.get("x")`, or literal SQL in `pod.query("…")`), with the `lemma functions grant` command that adds it; a table name the code computes is listed as unverifiable. `lemma pods doctor` re-checks all of these against the live pod, reading each function's code.
- After import, verify grants landed with `lemma functions permissions get <name>` / `lemma agents permissions get <name>`, or `lemma pods doctor` for the whole pod at once.
- **Unrecognized fields fail the import.** A key the API has no slot for (a typo, or a field that resource type doesn't accept) aborts with the offending name instead of being dropped silently. Outside a bundle the same check warns — `lemma <resource> schema` prints the accepted shape.
- **Installed bundles are recorded.** A pod remembers each bundle installed into it under its key (`pod.json` `name` as a slug) and the parts it brought: `created` (made or written by the import) or `adopted` (already there, left as it was), each with a fingerprint of its content then (`GET /pods/{id}/bundle/installed[/{key}]`). Importing the same bundle again through the server is an **upgrade** (`plan.upgrade`): functions and agents it created that nobody has changed since are rewritten, code included, and an app it created is redeployed when the bundle's source for it is not the one it serves; a part someone edited since is kept and the plan says why; a part it `adopted` never receives the bundle's grants; parts the new version dropped are deleted when it created them, they are unchanged, and no other installed bundle records them — a dropped table only with `confirm_destructive=true`, otherwise kept with its rows and detached. Everything else is kept and listed in `plan.not_updated`. `POST /pods/{id}/bundle/installed/{key}/uninstall` (`dry_run`, `drop_data`) removes a bundle by the same rules; schedules, apps and surfaces are kept, to remove from their pages. A grant on a table, function, agent or workflow that neither the bundle nor the pod has is refused before anything is written: the server import's apply answers `422 POD_BUNDLE_GRANT_TARGET_MISSING`, and `lemma pods import` fails its plan with the same names. No grant waits for a table made later — when one bundle grants on a table another brings, install that bundle first.
- **An install that stops part-way is finished, not orphaned.** What a failed or cancelled apply already made is recorded as the bundle's (no version yet). Trying the same import again (`POST …/imports/{id}/apply`, the install page's "Try again") resumes from the failed step; a fresh import of the bundle finishes those parts too — it plans them CREATE again, so their grants and seed rows land — and `lemma pods import` records what it wrote before a failure the same way. A part an older import kept as the pod's own (`adopted`) when the bundle had made it can be handed back with `lemma pods installed claim <key> --all` (or `--part KIND:name`, repeatable; `POST …/bundle/installed/{key}/claim`); it is refused for a part another installed bundle made. Then import again to rewrite it and set its access.
- **`lemma pods import` records the install too.** After a real import (not `--dry-run`) the CLI records every table, function, agent, workflow, schedule, app and surface it wrote or found under the bundle's key, with `pod.json` `version`; a record the server refuses is a warning, never a failed import. A part the pod already had is recorded `adopted` — never deleted by an upgrade or uninstall — unless this bundle's install already recorded it as `created`, however much the import rewrote it. When the key was already installed the import is an upgrade: parts the earlier version recorded and this bundle no longer names are removed by the server's rules (its uninstall plan decides — created by the bundle, the same resource, unchanged since, in no other installed bundle). The parts it would delete are listed and confirmed first; `--yes` skips the question, and without a terminal and without `--yes` they are kept (a bundle is known only by its `pod.json` name, so an unrelated bundle of the same name must not delete them unasked). A dropped table is deleted only with `--drop-data` (which, like `pods uninstall --drop-data`, needs `--yes` when not interactive); otherwise it stays with its rows. A function update is sent with the revision it was read at, so a save made meanwhile is a 409, not overwritten; a function whose config in the pod differs from the bundle's is named before its config is overwritten. The summary lists what was removed, kept with its rows, and kept (with why); `--dry-run` previews the dropped tables, functions, agents and workflows. Unlike the server's upgrade, the CLI's upsert still rewrites every part the bundle names, edited or not.
- **Look at and remove installs:**

  ```bash
  lemma pods installed                         # bundles installed in the pod, with part counts
  lemma pods installed support-inbox           # one bundle's parts (created / adopted)
  lemma pods installed claim support-inbox --all          # adopted parts -> the bundle's
  lemma pods uninstall support-inbox --dry-run # the plan: DELETE / DETACH / KEEP, and why
  lemma pods uninstall support-inbox --yes     # remove it; tables kept with their rows
  lemma pods uninstall support-inbox --drop-data --yes   # tables deleted too
  ```

  `uninstall` shows the plan, asks before removing (`--yes` in scripts), and exits non-zero if a step failed; running it again continues. All three honour `--output json`. The server install and `lemma pods import` side by side: `modelling-patterns.md` §7.

## Portability variables

A bundle must not carry ids that mean nothing in another pod, so export
**tokenizes** them into `${name}` placeholders and records them under
`pod.json` → `variables`. Two things are tokenized: `assignee_pod_member_id`
and an app's `public_slug`.

Connected accounts are **not** variables. A surface or schedule names the pod
connector it runs through by slug (`"pod_connector": "slack-shared"`), which is
portable as it stands: the importing pod's connector decides the account. Export
**refuses** a resource that still names an `account_id`, leaves grants on pod
accounts out, and import **refuses** a bundle whose `pod.json` asks for an
account variable — re-export it.

Resolve variables at import:

```bash
lemma pods import . --var region=eu                       # one at a time
lemma pods import . --values ./vars.json                  # or a file
lemma pods import . --pod-member <member-id>              # fills pod-member vars
```

Pod-member variables default to the importing user's own membership, and any
other variable with a `default` (an app slug) to that default, so a
single-user import usually needs nothing. Importing one part on its own
(`lemma pods import functions/<name>`, or `apps/`) reads the variables declared
in the bundle root's `pod.json` and brings along the connectors that part
names; nothing that acts on the whole Lemma (its name, outcome, home app)
comes with it.

## Pod connectors in a bundle

A bundle declares the pod connectors its surfaces, schedules and grants name, in
`connectors/<slug>/<slug>.json`: the catalog connector, the mode, `required` and
`purpose`. Export writes every pod connector this way and never writes the
installation it used or the account a SHARED one ran as — account and
installation ids never leave an organization.

Import declares them **first**, then everything that names their slug. For each:

- **Installation.** It maps to the org's default installation of the catalog
  connector; `--connector <slug>=<installation name or id>` picks another. With
  none, the import stops before writing anything — unless you may manage
  installations and pass `--create-installations`, which installs Lemma's own app
  for it (only for connectors that need no config of the org's own).
- **SHARED** runs as one account for everyone. `--share-account <slug>=<account
  id>` shares one of **your own** accounts with the pod for it. Left out, it
  imports needing an account — a warning, not a failure: somebody shares one
  later from the pod's Connections page.
- **PER_MEMBER + required**: members who have no account are asked to connect.
- **Optional (`required: false`) with no installation, and only grants name
  it** (no schedule or surface runs through it): it is **left out** rather than
  stopping the import. This CLI's import drops grants on it, with a warning.
  An import made in the app keeps them waiting instead, and they are granted
  once the pod has a connector of that kind the whole pod can use, in the
  bundle's mode. Pass
  `--create-installations` (or choose an installation) to bring it in. A
  schedule or surface running through it makes it needed after all.
- A slug the pod already declares for the same connector in the same mode is
  kept as the pod has it; one declared for a different connector, or in the
  other mode, stops the import.
- Sharing is undone if the connector is then refused: an account you shared for
  it goes back to how it was.

```bash
lemma pods import ./support --dry-run                      # shows connectors: created/kept
lemma pods import ./support --share-account support-inbox=<my-account-id> \
                            --connector crm=hubspot-eu --create-installations
```

The web import and `POST /pods/{pod}/bundle/imports/{id}/apply` make the same
choices: the plan's `connectors` lists each one's installations,
`can_create_installation` and your `account_options`; the apply body's
`connectors: {slug: {auth_config_id | create_installation, share_account_id}}`
answers them. `NEEDS_INSTALLATION` and `CONFLICT` refuse the apply (422) until
resolved.

## Installing from a GitHub repository

A bundle pushed to a public repository installs from Lemma's site at
`/import/github/<owner>/<repo>`: the person picks a Lemma, sees the plan, then
installs. The API is the same import: `POST /pods/{pod}/bundle/imports` with
`{"kind": "GITHUB", "owner": "<owner>", "repo": "<repo>"}` (or `"url"`), then
apply.

A repository can hold **several bundles, one per folder**. Each folder holds its
own `pod.json`, and one of them installs by naming it:

```text
/import/github/<owner>/<repo>?path=install/<slug>
POST /pods/{pod}/bundle/imports  {"kind": "GITHUB", "owner": "<owner>", "repo": "<repo>", "path": "install/<slug>"}
```

- The folder is the bundle: only what is inside it is planned and applied, and
  the site names the new Lemma from its `pod.json` `name`, else from the folder.
- `path` is relative to the repository's root, with no leading `/` and no `.` or
  `..`; anything else is refused (422).
- A folder that is not there fails the import with `GITHUB_PATH_NOT_FOUND`, and
  one without its own `pod.json` with `GITHUB_PATH_NOT_A_BUNDLE`, before
  anything is planned.
- Without `path` the repository's root is the bundle (the shallowest `pod.json`
  in it), so a repository of several bundles always needs one.
- `lemma pods import` installs a local folder, not a repository: clone it and
  import the folder, `lemma pods import ./<repo>/install/<slug>`.

## Limits And Gotchas

- Import **does not create the pod** — create/select it first.
- **No in-place column mutation.** Changing a column's type fails; besides adding/removing columns, an import only adds ENUM options and drops a removed foreign key. Treat type changes as a migration (new column, backfill, drop old).
- **Function schemas follow the code** — `input_schema`/`output_schema`/`config_schema` are re-extracted from the Pydantic models on every code-bearing create *or* update, import included. Edit the models and re-import.
- **Export round-trips.** Every deploy stores the app's source, so `pods export`
  writes back the form you authored: a Vite project comes back as `source/`, and a
  single-file app comes back as `html.html` — re-importable as-is. An app deployed
  before its source was stored has only built output, and exports as `dist.zip`.
- **File bytes and table rows travel only on request, and export and import ask differently.** On the way out you **name them**: `pods export --data-table tickets --folder /knowledge` (both repeatable). There is no flag for every table or the whole file tree — rows and bytes leave the pod only where you asked for them. On the way in it is a single switch each: `pods import --with-data --with-files`. `--with-data` seeds **new tables only**. Without any of this you get structure only, and you upload bytes with `lemma files upload` after import.
- **Pod connectors are bundle resources; installations and accounts are not.** `connectors/` carries what the pod uses and how (catalog connector, mode); the org's installations, each member's accounts and connect state stay in the org they belong to. Note in the README which accounts a member has to connect.
- **Grants are name-based and portable.** `resource_name` is the table name (`tickets`), the stored folder path (a shared `/knowledge` or personal `/me/...` — there is **no** `/pod` prefix), or the pod connector slug (`gmail`, `support-inbox`). Importing into a different pod resolves names against the target pod, so grants port cleanly as long as the named resources exist there. Grants on pod accounts are never exported: a shared account is used through a pod connector and only its owner shares it. See `authorization-model.md` §4b.
- **Surface bundles carry config, not credentials or platform state.** `pod_connector` names the connector by slug, never an account (see *Portability variables*). `config` carries the channels, the identity allow-list, the Telegram/Slack app, the WhatsApp re-engage template, and `send_policy`, `groups.answers_outsiders` and `contacts.answer` (always, defaults included). Webhook secrets, resolved identities, setup status, and an email surface's provisioned address are server-managed and re-derived. There is no `mode` or `event_mode` field any more — the surface API refuses both with a 422. Both importers send only `pod_connector`, `config`, `credential_mode`, `default_agent_name` and `is_enabled`, so in an older bundle they are ignored; delete them.
- **Schedules carry their definition, not their life in the pod.** An export writes the create fields plus `is_active` and `include_outside_rows`; when it next fires, why it was paused and whether its server is still listening stay behind, and an older bundle that carries them imports with them stripped. The server's import creates a schedule active whatever `is_active` says; `lemma pods import` pauses it again.
- **An import never opens a surface to outsiders.** A surface that answered contacts, wrote to people first or answered outsiders in groups is imported without those settings, and both importers say which, with the `lemma surfaces upsert` that turns each on: who talks to strangers, and who looks after those chats, is the importing pod's decision. Settings that close a surface do apply, so re-importing onto an existing surface can narrow it but never widens it.
- **Opening a function to contacts does not travel as a setting.** A function open to contacts exports `"contacts_invoke": true`; neither importer opens it — both say so, and an editor opens it with `PUT /pods/{pod}/functions/{name}/contacts`.
- **Not in bundles at all:** table hooks (`/datastore/hooks`, each with its own secret URL), tables opened to outside rows (`tables public-rows`), web widgets, custom pod roles and channels. Recreate them after import; note them in the README.
- **No transactions.** Import fails fast on the first error and leaves prior resources applied. Always `--dry-run` first.
- App `public_slug` conflicts are auto-resolved by suffixing a pod-id fragment. The slug is also a portability variable, so you can pin it at import with `--var`.
- System columns `created_at`, `updated_at`, and (on an RLS table) `user_id` are never yours: declaring one is refused naming the column, and the system-marked copies an export writes are stripped on import. With `primary_key_column: "id"` and no `id` column, the table gets an auto UUID `id`.

## Command Cheatsheet

```bash
# scaffolding (init-first authoring)
lemma pod init my-pod                       # whole starter pod on disk
lemma table|function|agent|workflow|schedule|surface init <name>   # one resource into the bundle
lemma <resource> schema                     # JSONC shape/example (also `lemma schema <resource>`)

# pods
lemma pods list|get|create|update|delete|describe|members|export|import|init|doctor|installed|uninstall
lemma pods create my-pod --with-starter     # create + scaffold + import in one shot
lemma pods doctor [pod]                      # check grants/targets/surfaces wiring + tables function code uses ungranted
lemma pods export ./bundles --force [--as-template]   # --as-template also drops pinned agent runtimes

# data
lemma tables list|get|create|init|add-column|update-column|drop-column <name> [...]
lemma tables add-column tickets priority --type INTEGER       # live column add (flags or --data)
lemma tables update-column tickets status --add-option urgent # add ENUM options / --drop-foreign-key; nothing else changes
lemma tables public-rows open|show|close|list                 # open a table to outside rows (forms: lemma-form skill)
lemma web-widgets list|create|update|reissue|delete           # the page/script a form adds rows through
lemma records list|get|create|update|import <table> [...]
lemma records import tickets ./seed.csv      # bulk seed from CSV / JSONL / JSON
lemma query run "select status, count(*) from tickets group by status"

# files (natural filesystem) — shared paths are `/…` (e.g. /knowledge); personal is `/me`. No `/pod` prefix.
lemma files ls|tree|cat|stat|write|append|mkdir|upload|download|mv|rm|search|children|child|url|share
lemma files upload ./local.pdf /knowledge/local.pdf
lemma files search "refund policy" --scope /knowledge        # --direct = immediate children; --method TEXT|VECTOR|HYBRID
lemma files cat /knowledge/policy.pdf                         # documents auto-convert to markdown; --pages 2-3
lemma files download /knowledge/policy.pdf ./policy.md --markdown   # save converted markdown
lemma files children /knowledge/policy.pdf                    # derived child files: document.md, figures, pages/page_0001.jpg
lemma files child /knowledge/policy.pdf/pages/page_0001.jpg ./p1.jpg   # fetch one child artifact
lemma files url /knowledge/policy.pdf                         # in-app link (members) + short-lived download url
lemma files share /knowledge/policy.pdf --ttl 3h --max-hits 50   # public, expiring, hit-capped link

# functions / agents
lemma functions list|get|create|update|run|delete|init|grant|revisions
lemma functions revisions list|get|promote score_ticket [r6]   # each built revision; promote = roll back, no rebuild
lemma functions grant score_ticket tickets:read,write       # edit permissions.grants in the BUNDLE
lemma functions run score_ticket --data '{"title":"x"}'
lemma agents list|get|create|update|delete|chat|run|init|grant
lemma agents init triage [--runtime <profile-id>]     # scaffold; pin a runtime profile
lemma agents grant triage tickets:read /knowledge:read connector:gmail:use   # name:perms | /path:perms | type:name:perms
lemma agents chat triage-agent "Classify this"        # interactive/one-shot chat
lemma agents run triage-agent "Classify this"         # waits + streams result (--no-wait to detach)
lemma chat "what can you do in this pod?"             # the pod's default assistant; a quoted
                                                      # multi-word arg is the MESSAGE, not an agent name

# grants on a LIVE pod (same spec grammar; the API only replaces, so add/remove read-merge-write)
lemma agents permissions get <name>
lemma agents permissions add triage tickets:read,write connector:gmail:use
lemma agents permissions remove triage tickets:write
lemma functions permissions add score_ticket function:write_lesson:execute
lemma functions permissions replace <name> --from-bundle ./my-pod   # push what the bundle declares
lemma conversations list|get|messages|send|stream|stop   # each agent run is a conversation

# an agent parked on request_approval / ask_user — resolve it without the frontend
lemma conversations approvals <conversation-id>          # what is pending
lemma conversations approve <approval-id> -c <conversation-id>          # approve once
lemma conversations approve -c <conversation-id> --session              # for the whole session
lemma conversations approve -c <conversation-id> --yes                  # ALL pending; without
#   --yes it lists them and asks first, so a stray `approve` cannot rubber-stamp a queue
lemma conversations approve <approval-id> -c <conversation-id> --deny   # reject

# workflows / schedules
lemma workflows list|get|create|update|update-graph|delete|run|init|validate
lemma workflows validate ./my-pod/workflows/intake    # static graph check before import
lemma workflows run intake --data '{"id":"1"}'        # --data submits to the entry form; waits by default
lemma workflows runs submit-form <run-id> --data '{...}'   # submit the form the run waits on
lemma schedules list|get|create|update|pause|resume|run|delete|init
lemma schedules run nightly                            # fire a TIME schedule once now (test it)
lemma schedules create --name ticket-intake --datastore tickets --on all --workflow intake   # --on all = insert+update+delete

# connectors / surfaces / tools
lemma connectors run gmail "list recent emails" --dry-run    # resolve connector -> op -> input schema
lemma connectors run gmail gmail_list_messages -d '{"max_results":5}'   # ...then run it
lemma connectors pod-list                                     # the pod's connectors: slug, mode, status
lemma connectors pod-add <slug> <catalog-id-or-install> [--mode PER_MEMBER|SHARED]   # declare one
lemma connectors pod-operations <slug> "send email"           # search one connector's operations
lemma connectors connect-requests create gmail                # → authorization_url for your own account
lemma connectors list|get|describe|overview|status            # catalog, kind skill doc, org installs + accounts
lemma connectors auth-configs list|get|create|update|delete|refresh-operations   # org installations
lemma connectors triggers list|get [<install>] [...]          # events for a WEBHOOK schedule
lemma surfaces list|get|upsert|enable|disable|setup|channels|available-channels|delete   # by PLATFORM (slack, telegram, resend, …) or surface name
lemma feedback --category cli|skill|platform|docs|other --subject … --issue-encountered … --expected-behavior … --actual-behavior …

# apps
lemma apps list|get|init|create|update|deploy|pull|open|delete|releases
lemma apps releases list|promote <app> [v6]        # each deploy's release (preview_url); promote = roll back
lemma apps pull <app> [./dir] [--dist] [--force]   # download the deployed source to edit

# pod machines (bundle: machines/<name>/<name>.json)
lemma machines list|create|update|delete|exec|shell|ps|kill|cp|reset|preview|logins|grants
lemma machines create pod:builder --template workspace-docker --size 4x8
lemma machines grants list pod:builder                                        # who may use it now
lemma machines grants set pod:builder --agent triage --function score_ticket   # REPLACES that list: name everyone who keeps it
lemma machines exec pod:builder 'make test'
```

## Verify

After any import:

```bash
lemma pods describe              # full inventory of the pod
lemma <resource> get <name>      # confirm the upsert landed
```

Then run the focused test for whatever you changed (`functions run`, `workflows run`, `agents chat`).

## See also

- The model these resources assemble → `pod-model.md`
- Plan a pod before you author it → `pod-design.md`
- Per-resource JSON + commands → `tables.md`, `files.md`, `functions.md`,
  `agents.md`, `workflows.md`, `schedules-and-triggers.md`, `surfaces.md`, `apps.md`
- Non-bundled setup (connectors, file bytes) → `connectors.md`, `files.md`
- Operate an imported pod → the `lemma-user` skill
