# Contributing to Lemma

Thanks for helping improve Lemma. Keep pull requests focused, explain user and
operator impact, and add tests for behavioral changes.

New to the codebase? [ARCHITECTURE.md](ARCHITECTURE.md) is the map — components,
where state lives, and the invariants that hold everywhere. Questions that
aren't a bug report belong in
[Discussions](https://github.com/lemma-work/lemma-platform/discussions); see
[SUPPORT.md](SUPPORT.md).

## Get the stack running

From a checkout, hot-reload from source:

```bash
make init        # create .env files with local defaults (idempotent)
make dev         # infra + backend + frontend
```

`make help` lists everything else. The dev stack uses ports 3000 (frontend) and
8710 (backend). `make dev-frontend` runs the frontend alone, for a backend you
run some other way.

To use pod apps signed in, start it with `make dev DEV_ONE_SITE=1` and open
http://lemma.localhost:3000. On plain `localhost` the web app and the apps
(`<slug>.apps.lemma.localhost`) are different sites, so a framed app gets no
session. In one-site mode a connector's OAuth sign-in returns to
`api.lemma.localhost`, which the provider must accept as a redirect URI.

### Toolchain versions

Node is pinned by [`.nvmrc`](.nvmrc) at the repo root, and that file is the only
place the version is written. `nvm use` (or `fnm use`, or any tool that reads
`.nvmrc`) picks it up; CI reads the same file through `node-version-file`, both
`package.json` files declare it under `engines`, and the frontend Dockerfile
builds on the matching image. Change it in one place and everything follows.

Python is 3.14 for the backend, managed by `uv`.

Rust is pinned by [`rust-toolchain.toml`](rust-toolchain.toml) at the repo root,
the same way as `.nvmrc` above: rustup reads it, downloads that version if you
do not have it, and uses it for every crate here. CI installs the same version
explicitly, so the clippy that judges a pull request is the clippy you ran
before opening it — which is worth having, because clippy adds lints every six
weeks and one of them once turned CI red on a change containing no Rust at all.
Bumping it means moving the `channel` and the `dtolnay/rust-toolchain@<version>`
refs in the workflows together.

One 3.14 feature is worth calling out because it reads as a bug to anyone (or
anything) expecting older Python: [PEP 758][pep758] allows `except` to take an
unparenthesized tuple, so `except TypeError, ValueError:` is a two-type handler,
not the Python 2 `except E, name:` binding form. The codebase uses it. Review
bots trained on older syntax flag it as an error; it is valid, and `ruff` and
`mypy` on 3.14 both accept it.

[pep758]: https://peps.python.org/pep-0758/

## Local development

Run these through `make`, not the tools by hand: each target runs the tool,
version and config CI does, so a clean local run predicts the CI step.

| Command | What it does |
|---|---|
| `make fix` | Every safe auto-fixer — ruff, `eslint --fix`, `cargo fmt` — on what this branch changed |
| `make lint` | Every fast linter on what changed: ruff, eslint, tsc, rustfmt, clippy on the changed crates, shellcheck, actionlint, hadolint, typos, yamllint |
| `make lint-<group>` | One group: `python`, `frontend`, `rust`, `shell`, `ci`, `docker`, `docs`, `config` |
| `make quality` | The full pre-PR gate, over everything — what CI's quality job runs |
| `make quality-frontend` | The frontend gates `quality` cannot see; add it when you touched a frontend package or the SDK |
| `make check` | `quality` and `quality-frontend` together |

"What changed" is the diff from the merge base with `origin/main`, committed
or not, plus untracked files. `ALL=1` covers the whole repository, `STAGED=1`
only the index, and `FAST=1` skips tsc and clippy. The loop is `make fix`,
`make lint` while you work, and `make quality` before opening a pull request.

**Hooks.** `make hooks` opts this clone, and every worktree of it, into
`.githooks/`: `pre-commit` runs `make lint STAGED=1 FAST=1` (seconds) and
`pre-push` runs `make quality`, plus `quality-frontend` when the branch touches
a frontend package. `SKIP_HOOKS=1` skips them for one command.

**CodeQL runs in CI only.** A local analysis holds several cores and gigabytes
of memory for minutes, so `make check` no longer runs it. On every pull
request the Security workflow posts one comment listing what CodeQL found on
the lines you changed, and an inline comment on each high or critical one.
`make codeql` still reproduces a finding locally when you want it.

**Disk.** Each worktree carries its own build output: a Rust dev
`desktop/target` of several gigabytes, roughly a gigabyte of
`node_modules`, and half that in `lemma-frontend/.next`. With many worktrees that fills a
disk, and `make dev` warns when less than 30 GB is free. A new worktree should
get its dependencies from `make worktree-deps` (`ONLY=backend,frontend` to
pick): it clones `node_modules` copy-on-write from any worktree whose install
matches the lockfile, so it costs tens of megabytes rather than most of a
gigabyte, and runs `npm ci` only when nothing matches. Virtualenvs are cheap
already — `uv` clones them from its cache, so `du` overstates them about
tenfold. `make dev-clean` lists
what can go and why — `node_modules`, `.venv` and `.next` in idle worktrees
(after 14 days, or 2 for an agent's worktree under `.claude/worktrees`), an
idle worktree's `desktop/target` (after 3 days, in any worktree), stale Rust
artifacts,
worktrees and branches whose work has landed, old sandbox images — and
`make dev-clean-apply` removes it. Nothing it removes is unrecoverable: it
keeps anything with uncommitted changes or commits no remote has. Each worktree
keeps its own `desktop/target` on purpose; a shared `CARGO_TARGET_DIR` would
make concurrent builds on different branches wait on one lock and rebuild over
each other. [sccache](https://github.com/mozilla/sccache) is optional and
works here if you want compiled dependencies shared across worktrees
(`RUSTC_WRAPPER=sccache`).

## Find the right component

Each component has its own setup and its own checks. Run the ones you touched.

| You changed… | Read | Run before opening a PR |
|---|---|---|
| `lemma-backend/` | [backend README](lemma-backend/README.md), [development guidelines](lemma-backend/docs/development.md), [module guide](lemma-backend/docs/modules/README.md) | see below |
| `lemma-backend/sandbox-images/streamer/` | [streamer README](lemma-backend/sandbox-images/streamer/README.md), [live browser view](docs/architecture/sandbox/live-browser-view.md) | `make streamer-test`, and `test_browser_stream_e2e.py` (workspace e2e: a real image, coturn and `streamcheck`) for a change to capture, input or signalling |
| `lemma-frontend/` | [frontend README](lemma-frontend/README.md) | `npm run check && npm test && npm run build` |
| `lemma-mobile/` | [mobile README](lemma-mobile/README.md) | `npm run check`, after `npm ci` in `lemma-typescript/` (then `npm run build`) and `lemma-frontend/`; CI runs it as "Phone app checks" |
| `lemma-cli/` | [CLI README](lemma-cli/README.md), [conventions](lemma-cli/CONVENTIONS.md) | `make test && make lint` |
| `lemma-typescript/` | [SDK README](lemma-typescript/README.md) | `npm run build && npm test` |
| `lemma-python/` | [SDK README](lemma-python/README.md) | `uv run pytest` |
| `lemma-skills/` | [skills README](lemma-skills/README.md) | — |
| `desktop/` | [maintainer guide](desktop/README.md), [architecture](docs/architecture/desktop.md), the [Desktop test matrix](#desktop-test-matrix) | `make desktop-test && make desktop-lint`, plus the lane the matrix names |

## Desktop test matrix

`make desktop-test && make desktop-lint` is the floor for any `desktop/`
change, not the whole of it. Desktop is several processes on two sides of a
wire, and each seam has one lane that holds it. A change extends the lane for
the seam it touches and updates the document that describes that seam, in the
same pull request. The lanes, and what CI runs when, are in
[docs/testing.md](docs/testing.md#the-lanes-and-what-runs-when).

| You changed… | Extend | Update |
|---|---|---|
| How an ACP adapter's output becomes run events (`desktop/agent-host/src/normalize/`, `acp/`) | Rust unit tests in the crate, and the golden transcripts: re-record `tests/fixtures/acp/<adapter>@<version>/` with `record_transcript.py`, regenerate with `UPDATE_GOLDEN=1 cargo test -p lemma-agent-host --test normalize_golden`, and review the diff | [agent-host-events.md](docs/architecture/agent-host-events.md) |
| A pinned adapter in `desktop/agent-host/agent-adapters.lock.json` | A recording for the new version, or a reason in `tests/fixtures/acp/unrecorded.json`. `normalize_golden` refuses a bump with neither, and an excuse for a version no longer pinned | [agent-host-events.md](docs/architecture/agent-host-events.md) |
| A link frame, close code or body (`desktop/agent-host/src/link/`, `lemma-backend/app/modules/agent/agent_host/domain/link.py`) | `desktop/agent-host/tests/fixtures/wire_contract.json`, which both sides are held to (`--test wire_contract` in Rust, `test_agent_host_wire_contract.py` in the backend); the link tests on each side (`tests/link_control_e2e.rs`, `test_agent_host_link_*.py`) | [agent-host.md](docs/architecture/agent-host.md#the-link) |
| Run delivery, the outbox, leases, recovery or dispatch, on either side | Unit tests on the side you changed, the hermetic real-binary e2e (`test_agent_host_process_e2e.py`), and the chaos e2e (`test_agent_host_chaos_e2e.py`) when the change touches what survives a crash or a dropped link | [agent-host.md](docs/architecture/agent-host.md#delivery), [agent-host-events.md](docs/architecture/agent-host-events.md) |
| Host execution: op frames, the exec-server, Seatbelt, the host provider or run selection | Seatbelt tests on macOS (`tests/seatbelt.rs`, `src/host_exec/tests.rs`); backend unit (`test_host_execution_selection.py`, `test_agent_host_provider.py`, `test_host_routing.py`); `test_host_execution_link_e2e.py`, and `test_host_execution_binary_e2e.py` through the real binary | [desktop-host-execution.md](docs/architecture/desktop-host-execution.md), [desktop-security.md](docs/architecture/desktop-security.md), [provider-adapters.md](docs/architecture/sandbox/provider-adapters.md) |
| Functions on the host: the host function provider, its Seatbelt profile (`host_function_sandbox.sb`), `FUNCTION_RUNTIME_TARGET`, or the pack's `function-runtime/` | Backend unit (`test_host_function_launch.py`, `test_host_routing.py`) and the real-process test (`test_host_function_runtime_process.py`, its Seatbelt case macOS-only); `test_host_function_execution_e2e.py`; locald's `native_host_pack` tests and the layout contract for a pack change | [desktop-host-functions.md](docs/architecture/desktop-host-functions.md), [function-execution.md](docs/architecture/sandbox/function-execution.md) |
| What the workspace asks of the shell (`lemma-frontend/src/desktop/`) | The frontend's tests (`npm test` in `lemma-frontend`), including `tests/desktop-ipc.test.ts`, which holds every command the page invokes to a grant in `desktop/capabilities/workspace.json` and a handler in `desktop/src/app.rs` | [desktop.md](docs/architecture/desktop.md#tauri-ipc-commands-and-who-may-call-them) |
| A Tauri command, a capability, or who may call it (`desktop/src/`, `desktop/capabilities/`) | The app crate's tests (every registered command is granted somewhere), `desktop/ui-tests`, and the IPC contract test above | [desktop.md](docs/architecture/desktop.md#tauri-ipc-commands-and-who-may-call-them), [desktop-security.md](docs/architecture/desktop-security.md) |
| Anything that runs when the app starts: launch, the hosted path, locald's supervision of the Agent Host, bundling | The launch smoke, `desktop/e2e/launch_smoke.py` (CI job "Desktop launch smoke") | [desktop.md](docs/architecture/desktop.md), [agent-host.md](docs/architecture/agent-host.md) |
| The chat's rendering of Agent Host runs | `make desktop-agent-host-browser-e2e` and its JSON ACP scenarios | [agent-host-events.md](docs/architecture/agent-host-events.md) |

The Agent Host lanes use scripted ACP agents
(`desktop/agent-host/tests/fixtures/scripted_acp_agent.py` and
`scenarios/*.json`), never a real provider, and the real `lemma-agent-host`
binary rather than a stand-in for it: a double proves the half you wrote, not
what the other side actually sends. A new failure mode gets a scenario there,
not a fake host.

## Backend

The backend requires Python 3.14, PostgreSQL, and Redis. From `lemma-backend`:

```bash
uv sync
uv run alembic upgrade head
make test-unit
make lint
make lint-async
make typecheck-critical
make architecture
```

[Testing strategy](docs/testing.md) covers which of the three suites a change
needs — unit, module e2e, or a product scenario — and what each one gates.

Use `make test-e2e-fast E2E_WORKERS=1` for the deterministic container-backed
suite. Real providers, model calls, and Docker sandbox tests are protected and
must never use personal or production credentials.

### Backend architecture rules

The short form is below. The full standard — every rule with an id, the check
that enforces it, and whether it is a hard failure or a ratchet — is in
[docs/engineering/](docs/engineering/README.md):
[design](docs/engineering/design.md), [types](docs/engineering/types.md),
[test design](docs/engineering/tests.md).

- The canonical module documentation lives in `lemma-backend/docs/modules`.
- Cross-module collaboration belongs in an explicit `contracts` package or a
  versioned domain event. Do not import another module's API, service,
  infrastructure, or persistence model from new code.
- Write the work a change causes in the change's own transaction: a work item
  (`WorkWriter`) or a fact other modules subscribe to. Handlers must be
  idempotent, because a job whose lease expires runs again.
- Never hold a DB session across external I/O or a streaming body.
- Classify errors at process boundaries. Preserve cancellation, redact secrets,
  and never return or log raw provider exceptions.
- An endpoint a browser or an app reaches with no Lemma session goes under
  `/public/`. Load balancers apply their untrusted-traffic rules to
  `/public/*`, so an anonymous endpoint anywhere else escapes them. Sign-in,
  OAuth, webhooks and machine-credential endpoints are not public: they are
  listed in `SELF_AUTHENTICATED` in `lemma-backend/app/core/auth_exemptions.py`,
  each with the reason it needs no session. A route moved under `/public/`
  keeps its old path as a dated `LEGACY_ALIASES` entry.
  `app/core/tests/unit/test_route_auth_classes.py` fails on an exempt route in
  no class, an entry with no route, and an alias past its date.
- Do not annotate with `Any`, or with a bare `dict`, `list` or `tuple`. Both
  say "this boundary is not checked", and the checker then cannot help at
  exactly the place two pieces of code meet. Parameterise the container, or
  name the shape: a `TypedDict`, a dataclass, a pydantic model, a `Protocol`
  for an object you only call methods on.

`Any` is legitimate in two cases only — data with no shape until it is
validated, and an untyped third-party library — and both are narrower than they
look. [types.md](docs/engineering/types.md#when-any-is-legitimate) states them,
and says what to do instead in the cases people reach for them in.

`make architecture` enforces most of this as a no-growth ratchet against
`architecture-baseline.json`: existing violations are tolerated, new ones are
not. The `Any` rule is ratcheted too, per module — there are thousands of
existing annotations and no plan to rewrite them at once, but the count only
goes down.

### Migrations

A release does not swap code and schema at one instant. New pods start before
`alembic upgrade head` finishes, and old pods keep serving after it does, so
for a few minutes each version of the code runs against the other version of
the schema. Work queued in that window retries on a budget that is shorter
than the window, and what exhausts it is lost.

- **Expand, then contract.** A migration that ships in a release only adds:
  tables, nullable columns, columns with a default, indexes, backfills. The
  code that ships with it must still run against the schema before it, and the
  code before it must still run against the schema after it. Dropping a
  column or table, renaming one, or tightening a constraint is a separate
  migration in a later release, once no deployed code reads it. One migration
  per effort still holds for the expand half; the contract half is the next
  effort's.
- **Count what a backfill drops before it ships.** A backfill that deletes,
  unbinds or narrows something a person relies on — a grant, a binding, an
  account reference — states in the pull request how many rows it affects and
  in which organizations, measured against production, and the release notes
  carry it. A migration log line is not a notice: nobody reads it. The people
  who lose something are told where they will see it, in the app.
- **A narrowed grant keeps covering what it covered.** When a backfill maps a
  broad grant onto narrower rows, every row the old grant reached gets the
  grant, not the one a default picks. A narrowing the product wants is a
  decision for the pod's owner, made after the migration, not by it.
- **New deployment requirements go in the deployment docs in the same pull
  request**: a database privilege, an environment variable, an external
  service. A missing one is found at startup or by `/health/ready`, at error
  level, not by the first request that needs it. It blocks readiness only when
  the process can serve nothing without it; one that breaks a single feature
  (the datastore's `CREATEROLE`) is reported there and does not take every
  replica out of rotation.
- Add an Alembic upgrade and downgrade test for every migration.

## Code and comments

This repository is public. Comments, docstrings, test names and migration prose
all ship to anyone who clones it, and they are read far more often than they are
rewritten.

**Say why, not what.** A comment that restates the line under it goes stale the
first time that line changes, and was never worth reading. Name the constraint,
the failure it prevents, or the alternative that was rejected and why. If what
you want to say is *what this does*, the fix is the code, not a comment: a named
intermediate, a smaller function, a type that makes the invalid state
unrepresentable. Prefer deleting a comment by making the code say it.

**Never commit production or operational data.** The reasoning behind a fix is
worth keeping; the telemetry that led you to it is not. Out of comments,
docstrings and test names:

- percentages of production traffic, and run, request, user, org or pod counts;
- p50/p95/p99 latencies, error rates, incident timestamps, log-line-per-day
  counts, and query-plan row counts measured against the live database;
- money — spend, cost per call, invoice figures;
- customer, org or pod names, real user identifiers, and internal hostnames,
  dashboards or ticket URLs.

State the shape instead. *"Most runs are the first of their conversation, so a
conversation-keyed cache was a near-guaranteed miss"* carries the whole argument
without publishing the traffic that proved it. Numbers that are **contract**
stay: configured limits, byte caps, character budgets, TTLs, retry counts,
timeouts, and third-party API ceilings. The test is whether the number tells a
reader how to change the code, or tells them how much traffic we serve.

**Keep the investigation out of the source.** Audit findings, review transcripts,
incident write-ups and "what I tried" narratives belong in the pull request that
does the work, not in the file it touches. What survives into the comment is the
conclusion and the reason it holds.

Concretely, when a comment explains a fix, three things get written by accident
and none of them is load-bearing:

- **the date** — "On <the day it happened> an agent asked…". A date in a
  comment is an incident timestamp or a note that is already stale. The
  failure is what matters, not when it happened;
- **the host** — the deployment, cluster or tenant it was observed on. Use
  `lemma.work` for the product and `example.com` / `example.test` for a
  stand-in. This applies to fixtures too: a deployment name leaks from test
  data exactly as well as from a sentence;
- **the play-by-play** — "it answered X, then five minutes later called back
  with Y". State the shape of the failure; the sequence belongs in the PR.

A useful test: rewrite the paragraph with the date, the host and the sequence
removed. If it still tells the next reader why the code is the way it is, that
shorter version was always the comment. It usually does — those details feel
like evidence while you are writing and read as noise a month later.

`make lint-public-prose` enforces the first two (`scripts/check_public_prose.py`,
run by `make quality`). Hostnames are refused anywhere in a file; dates only in
comments and docstrings, so sample content in a string or a fenced block is left
alone. A date that is genuinely public — an incorporation date in a footer — goes
in `lemma-backend/scripts/public-prose-allow.txt` with its reason. The
play-by-play is not machine-checkable and is on the reviewer.

## Configuration

Every setting is an environment variable declared on a `pydantic-settings`
class. [`docs/configuration.md`](docs/configuration.md) covers the ones an
operator sets and points at the classes for the rest. Adding a setting means
adding a field with a description and a default, not reading `os.environ`
directly.

## Generated code

Do not hand-edit OpenAPI client output. See the
[generated-code policy](docs/security/generated-code-policy.md), run both SDK
generation scripts, and commit the specification and resulting clients in the
same change.

## Documentation

Documentation is part of the change, not a follow-up.

- Docs describe **what exists today**. Plans, review findings, and migration
  narratives belong in the pull request that does the work — not in `docs/`.
  `docs/internal/` and `*.internal.md` are gitignored if you want one on disk
  while you write it.
- New reader-facing docs go in [`docs/`](docs/README.md) and get a row in its
  index. Component-specific detail stays next to the code.
- Relative links are checked; make sure yours resolve.
- Don't paste coverage percentages or benchmark numbers into prose. They go
  stale silently. Name the command that produces them instead.
- [Code and comments](#code-and-comments) applies here in full. `docs/` is the
  most-read part of a public repository: no production traffic figures, entity
  counts, latencies, error rates, costs, customer names or internal URLs, and no
  security finding that has not been fixed and released. Reproducible benchmark
  budgets and results are fine — name the command that reproduces them.

### The product specification is the exception

[`docs/product/`](docs/product/README.md) is **normative**, not descriptive: it
says what the product is meant to do. When it and the code disagree, the default
assumption is that the code is wrong.

- A change to what a person can do updates the specification in the same diff.
- If you find the system does not behave the way a scenario says, do not edit
  the scenario to match. Mark it `gap`, note how it diverges, and fix the code.
- Move a scenario to `covered` in the pull request that adds the test proving
  it, having watched it pass — not before.

`make quality` checks that every `@proves` names a promise that exists, that
every promise claiming coverage has a test, and that
[`coverage.md`](docs/product/coverage.md) is current.

## Pull requests

The [pull request template](.github/PULL_REQUEST_TEMPLATE.md) lists what a
change needs. A backend PR should include migration/API compatibility notes,
exact test commands, security implications, and rollback guidance.

Merge blockers: generated-client drift, architecture baseline growth, new broad
`except` clauses, coverage below the committed floor, and unresolved
high/critical security findings.

## Contributor License Agreement

Before your first pull request can be merged, sign the
[Contributor License Agreement](CLA.md). You keep the copyright in what you
write; the agreement lets Folks and Machines, Inc., which makes Lemma, ship it
in the open-source releases and also where those licences do not fit, such
as the Apple App Store and Google Play.

Signing takes one comment. A bot asks on your first pull request; reply with

> I have read the CLA Document and I hereby sign the CLA

and it is recorded for every pull request after. If you contribute as part of
your job, your employer needs to agree too (section 7 of the agreement).

## Security

Report vulnerabilities privately according to [SECURITY.md](SECURITY.md) —
never in a public issue or pull request. Never commit real credentials, tokens,
customer payloads, or production dumps.

## Code of conduct

Participation is governed by our [code of conduct](CODE_OF_CONDUCT.md).
