# Configuring Lemma

This is the operator's view of Lemma's configuration: the settings you set to
run or deploy it, what each one decides, and why you would change it. It is not
an exhaustive dump of every field — the platform declares a few hundred, most of
which are tuning knobs with defaults that are correct until a specific problem
says otherwise. Those are listed in the settings classes named at the end.

Every setting is an environment variable. Names are the upper-cased field name
of a `pydantic-settings` class, so what you see here is what the process reads.

## Where settings come from

The backend reads its environment, then `lemma-backend/.env` in its working
directory. A real environment variable always wins over the file. Setting
`LEMMA_DISABLE_DOTENV=1` skips the file entirely, which is what the test suite
does so a developer's local `.env` cannot change a test result.

How that environment gets built depends on how you run Lemma:

| How you run it | What writes the environment |
| --- | --- |
| `make dev` from a checkout | `lemma-backend/.env`, created by `make init`, plus the dev overrides in the root `Makefile` |
| `lemma-stack` (Docker or Podman) | `lemma_stack/config/render.py`, from `~/.lemma/local/config.toml` |
| Lemma Desktop | `locald`'s native host pack renderer, from the same config file |
| Your own deployment | Whatever your platform injects |

For the two managed paths you do not edit the environment directly. You edit
`~/.lemma/local/config.toml` — `lemma-stack config set KEY value` — and the
renderer produces the environment from it. Anything under `[backend.env]` is
passed to the backend verbatim and applied last, so it overrides a rendered
default. `[frontend.env]` does the same for the frontend.

## Runtime and logging

```dotenv
# local | development | production | testing. Outside local/testing, some
# settings stop having safe defaults and are required — APP_BASE_DOMAIN is one.
ENVIRONMENT=production
# Off by default, and refused outside local/testing: it replaces the standard
# error envelope with a source-annotated traceback on every unhandled error.
DEBUG=false
LOG_LEVEL=INFO
# Structured JSON on stdout. Turn it off locally if you read logs by eye.
JSON_LOGS_ENABLED=true
# Per-request access logs. Noisy in production, useful in a checkout.
LOCAL_HTTP_ACCESS_LOGS_ENABLED=false
# The source commit this image was built from. Required in production —
# startup refuses to continue without it. See "Release identity" below.
LEMMA_RELEASE_SHA=4f2c1a9e8b7d3f5a1c0e6b2d8a4f7c3e9b1d5a02
# Serve /docs, /redoc, /scalar and /openapi.json. Off unless set. See
# "API documentation" below.
API_DOCS_ENABLED=false
```

### API documentation

`API_DOCS_ENABLED` gates `/openapi.json`, `/docs`, `/redoc` and `/scalar`
together. It defaults to **off**, and it is a flag rather than something
inferred from `ENVIRONMENT`, so **every** deployment that wants the docs has to
say so — staging and preview environments included, not just production. A
deployment that sets nothing serves nothing and returns 404.

That is the deliberate direction to fail in. The alternative is inferring from
`ENVIRONMENT`, where a deployment that forgets to set it, or sets a value the
check does not recognise, starts publishing the shape of every endpoint to
anyone who asks. Nothing in production reads these: both SDKs are generated at
build time and the route inventory is a CI gate. Generating the document also
costs ~3.35s of a cold start, measured in a production container.

`make init` writes `API_DOCS_ENABLED=true` into the generated `.env`, so a local
checkout has them without doing anything.

### Release identity

`LEMMA_RELEASE_SHA` is what makes a metric, a log line, or a trace attributable
to a deploy. It becomes `service.version` on the OpenTelemetry resource and
`service.version`/`release.sha` on every log line, and without it you cannot
answer whether a release caused a latency change.

It must be the **full 40-character lowercase hex git SHA**. Nothing else is
accepted, and the failure is quiet in the direction that matters: a short SHA,
an image digest (`sha256:…`), a tag, or a branch name all fail the format check
and fall back to the string `unknown`, which is what every dashboard then
groups by. Set it from the source commit and bump it alongside the image digest
at release.

Production is stricter — startup raises if the value is missing or malformed.
So a *running* production process reporting `service.version=unknown` means
`ENVIRONMENT` is not being seen as `production` either, and that is worth
fixing first.

There is no `OTEL_SERVICE_VERSION`; the OTel SDK does not define one, and this
setting is where the value comes from.

`SERVICE_INSTANCE_ID` is not a setting — `service.instance.id` is derived
automatically from `LEMMA_RUNTIME_INSTANCE_ID` if set, and otherwise from the
hostname, which under Kubernetes is the pod name. It is what keeps replicas
from colliding on the same metric series.

## Database and Redis

Lemma uses two Postgres databases: the application database and a separate
datastore database holding pod data, which is queried under row-level security
by a lower-privilege role. Redis carries caches, realtime pub/sub and short-lived locks; background work lives in PostgreSQL (`work_items`).

```dotenv
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/lemma
DATASTORE_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/lemma_datastore
REDIS_URL=redis://localhost:6379

# Pool sizing. One number, used by both engines, and it is a hard ceiling —
# there is no overflow — so a process opens at most DB_POOL_SIZE connections per
# engine and cluster capacity stays predictable when replicas autoscale.
DB_POOL_SIZE=10
```

### Sizing the pool

Size `DB_POOL_SIZE` from concurrent in-flight *queries*, not from request or
task concurrency. A session holds its connection only for one unit of work and
gives it back before any LLM call, HTTP request, sandbox operation or thread
offload — `make lint-session-scope` fails the build if that stops being true.
So the steady-state demand is roughly `queries_per_second × seconds_per_query`.
An agent run spends 95%+ of its wall clock outside the database, which is why a
worker running dozens of turns still needs single-digit connections in
steady state. The pool is there to absorb the burst at task start and finish.
(The work runtime opens its own small pool, sized from its slots
(`WORK_DB_SLOTS_JSON`, `WORK_DB_CONTROL_SLOTS`), so a busy handler never waits on
the request pool.)

Raise it in response to measurement, not anticipation: the backend reports a
`database_pool_capacity` incident when checkout saturation is sustained, and
`pg_stat_activity` shows what the server actually sees. The work classes' slots
(`WORK_SLOTS_JSON`) are a RAM and CPU budget for the pod, unrelated to the pool.

### Enforcing the cluster-wide ceiling

Per-process arithmetic (`replicas × pool size < max_connections`) stops holding
the moment an autoscaler, a rolling deploy or a migration job changes the
replica count. Enforce it where it is actually enforceable — at the server:

```sql
ALTER ROLE lemma_app CONNECTION LIMIT 200;
```

Postgres then refuses connection 201 instead of letting a runaway deployment
consume the slots reserved for administration. For deployments large enough
that the total starts to matter, put a transaction-mode pooler (PgBouncer, or
whatever your managed provider offers) in front and let the per-process pools
stay small and uniform. Two things in this codebase are deliberately kept
compatible with that: no session-level state outside a transaction (always
`SET LOCAL`, never bare `SET`), and only transaction-scoped advisory locks
(`pg_advisory_xact_lock`).

## Sandboxes

Agent workspaces and function runs both execute in sandboxes that the backend
provisions itself. `WORKSPACE_PROVIDER` chooses what a sandbox is made of:

| Value | Sandbox is | Where the files live |
| --- | --- | --- |
| `docker` (default) | A container on a Docker or Podman socket | A separate volume, kept when the container is replaced |
| `e2b` | An E2B sandbox | The sandbox itself — there is no volume behind it |
| `lemma_local` | A container inside Lemma Desktop's private VM | A bind mount inside the guest |

That difference decides what happens when a sandbox has to be recreated. On
Docker and `lemma_local` the compute is replaced and the files survive. On E2B
the sandbox *is* the disk, so recreating one loses its contents; the backend
reports this so the user can be told rather than silently handed an empty
workspace.

### What each provider actually reads

`WorkspaceSettings` declares every field regardless of provider, so a value
being *set* does not mean it is *used*. Setting one the active provider ignores
is harmless, but it is not a substitute for the one that matters.

| Setting | `docker` | `e2b` | `lemma_local` |
| --- | --- | --- | --- |
| `WORKSPACE_IMAGE` / `FUNCTION_IMAGE` | **required** | not used | **required** |
| `E2B_API_KEY`, `E2B_WORKSPACE_TEMPLATE`, `E2B_FUNCTION_TEMPLATE` | not used | **required** | not used |
| `WORKSPACE_PROFILE_DIGEST` / `FUNCTION_PROFILE_DIGEST` | **used** | **used** | **used** |
| `WORKSPACE_RUNTIME_CREDENTIAL_KEY` | **required** | **required** | **required** |
| `WORKSPACE_DOCKER_*`, `WORKSPACE_ADD_HOST_GATEWAY`, `WORKSPACE_HOST_ALIAS` | **used** | not used | not used |
| `WORKSPACE_LOCAL_*` | not used | not used | **required** |

**Under `e2b`, the images are not what a sandbox is made from — the templates
are.** `E2BSandboxProvider.create` passes `template=...` and never reads the
image, so leaving `WORKSPACE_IMAGE` at its default is correct there.

**Nothing moves an existing workspace onto a rebuilt template**, and that is
deliberate: on E2B the sandbox *is* the disk, so replacing one to adopt a newer
image deletes the user's files. Both the template and the profile digest are
stamped into sandbox metadata, drift in either is recorded, and the sandbox is
adopted as it stands. The first-party Lemma code a workspace runs — the CLI, the
SDK, the skills, the browser relay — is installed into the running sandbox
instead (`WORKSPACE_RUNTIME_BUNDLE_DIR`), so shipping a code change no longer
needs a template at all. A genuinely new base image reaches an existing
workspace only when that workspace is next created from scratch.

Function sandboxes are the opposite, because they own no durable disk: drift
replaces them, which costs a cold start and nothing else.

```dotenv
WORKSPACE_PROVIDER=docker

# Docker and lemma_local only. Pin by digest in any real deployment;
# WORKSPACE_DOCKER_ALLOW_MUTABLE_IMAGES=false refuses a tag that is not pinned.
WORKSPACE_IMAGE=ghcr.io/lemma-work/lemma-workspace@sha256:...
FUNCTION_IMAGE=ghcr.io/lemma-work/lemma-function@sha256:...

# Signs the per-sandbox credential the in-sandbox runtime accepts. At least 32
# bytes. Required for any provider that runs a workspace runtime.
WORKSPACE_RUNTIME_CREDENTIAL_KEY=...

# Release an idle workspace after this long. The sweep that enforces it runs
# every WORKSPACE_SWEEP_INTERVAL_SECONDS (a periodic work item). Releasing keeps
# the files; it stops the compute.
WORKSPACE_IDLE_RELEASE_SECONDS=900
WORKSPACE_SWEEP_INTERVAL_SECONDS=300
```

### Making a new sandbox image take effect

What a digest bump does depends on whether the sandbox owns a disk separate from
itself, so this is stated per provider.

**Under `docker` and `lemma_local`,** a sandbox is reused only when the profile
digest recorded on it matches `WORKSPACE_PROFILE_DIGEST` (or
`FUNCTION_PROFILE_DIGEST` for function runtimes). This is the supported way to
force existing workspaces onto a new image: publish the image, point
`WORKSPACE_IMAGE` at it, and bump the digest in the same change. The container
is destroyed and rebuilt; its volume is a separate object and is adopted
afterwards, so the user's files survive. Without the bump, a workspace that
already exists keeps running the image it was created from for as long as it
lives, and a fix shipped in the image never reaches anyone who already has a
workspace.

**Under `e2b`, a bump does not move an existing workspace.** There the sandbox
*is* the disk, so the drift is recorded and the sandbox adopted as it stands --
see above. Bump the digest anyway when you publish a template: it is what
workspaces created from then on are stamped with, and it is what makes function
sandboxes, which own no disk, pick the new template up. But do not expect it to
re-home a workspace that already exists; nothing does, by design. Ship
first-party code changes through the runtime bundle instead, which reaches
running workspaces without a template at all.

The digest is an opaque identity — any `sha256:` value works, as long as it
changes when the image does.

```dotenv
WORKSPACE_PROFILE_NAME=workspace-python-v1
WORKSPACE_PROFILE_DIGEST=sha256:<64 hex characters>
FUNCTION_PROFILE_NAME=function-python-v1
FUNCTION_PROFILE_DIGEST=sha256:<64 hex characters>
```

### Docker and Podman

```dotenv
WORKSPACE_DOCKER_SOCKET_PATH=/var/run/docker.sock
# Put sandboxes on a private network the backend also joins, so they reach it
# by DNS alias instead of through the host.
WORKSPACE_DOCKER_PRIVATE_NETWORK=lemma-local-net
# Refuse an image that is not pinned by digest. Only relax this in a checkout,
# where the dev images are tagged :dev.
WORKSPACE_DOCKER_ALLOW_MUTABLE_IMAGES=false
# When sandboxes are NOT on a shared network, they need a route back to the
# host. Both are set together: an alias without the gateway entry provisions
# fine and then fails on the sandbox's first call back.
WORKSPACE_ADD_HOST_GATEWAY=true
WORKSPACE_HOST_ALIAS=host.docker.internal
```

### E2B

```dotenv
E2B_API_KEY=...
E2B_WORKSPACE_TEMPLATE=lemma-workspace
E2B_FUNCTION_TEMPLATE=lemma-function
# Only for a self-hosted or non-default E2B deployment.
E2B_DOMAIN=
# Namespace for the metadata the provider writes and queries. Leave unset in
# production; override it for anything sharing an E2B account with real
# workspaces.
E2B_METADATA_NAMESPACE=
# Only for a deployment whose plans sell workspace sizes. JSON, keyed
# `{cpu}x{memory_mb}`, one template per size.
E2B_WORKSPACE_SIZE_TEMPLATES=
# The size E2B_WORKSPACE_TEMPLATE was built at; the builder's default.
E2B_WORKSPACE_TEMPLATE_SIZE=1x2048
# The template behind `workspace-docker` machines (dockerd, compose, buildx),
# and its sizes the same way. A size with no entry uses E2B_DOCKER_TEMPLATE.
E2B_DOCKER_TEMPLATE=lemma-workspace-docker
E2B_DOCKER_SIZE_TEMPLATES=
```

These seven are the whole backend-side E2B surface. In particular:

- **A workspace size is a template.** E2B fixes CPU and memory when a template
  is built, so a deployment whose plans size workspaces builds one workspace
  template per size — `build_templates.py --target workspace --size 4x8192`,
  which names it `lemma-workspace-4x8192` — and maps the sizes here, e.g.
  `{"4x8192": "lemma-workspace-4x8192"}`. The size the default template was
  built at needs no entry: `E2B_WORKSPACE_TEMPLATE_SIZE` says what it is
  (`1x2048`, what the builder makes with no size given), and a plan selling it
  is served from `E2B_WORKSPACE_TEMPLATE`. Any other size with no entry is
  served from `E2B_WORKSPACE_TEMPLATE` too, and logged. Without a plan
  provider nothing asks for a size and this is never read. A workspace that
  already exists keeps the template it was created on: here the sandbox is its
  disk, so it cannot be rebuilt at a new size without carrying its files across.

- **Whether a sandbox is on the internet is not one of them.** E2B gives every
  port a sandbox listens on a public name, so sandboxes are created closed:
  E2B mints a per-sandbox traffic token, the edge answers 403 without it, and
  the backend carries that token on every call it makes. This used to be
  `E2B_ALLOW_PUBLIC_TRAFFIC` and is now `CLOSED_TO_THE_INTERNET`, a constant in
  the E2B provider. Nothing outside the backend ever needs a sandbox's own
  address — a browser is handed a signed URL at Lemma's own API, which
  reverse-proxies to the port — so the setting's only other position exposed
  whatever was listening, including the agent's browser and its dashboard, for
  nothing in return. Setting the variable now configures nothing.

  It is fixed when a sandbox is created and cannot be changed afterwards, so
  sandboxes made before this stay open until they are replaced; the backend
  reports those as public rather than assuming, and refuses to put a saved
  login into one.

- **`E2B_METADATA_NAMESPACE` is a safety boundary.** A provider is blind to
  sandboxes labelled with any other namespace, and the orphan sweep destroys
  every object it *can* identify that has no sandbox row. A test runs against a
  throwaway database in which no production workspace has a row, so a test
  sharing this value with a live account would sweep that account's workspaces
  away. E2E runs generate their own namespace and refuse to start in the
  production one.

- **`E2B_WORKSPACE_BUILD_ID` and `E2B_FUNCTION_BUILD_ID` are not backend
  settings.** `WorkspaceSettings` does not declare them and the backend never
  reads them. They are GitHub Actions repository variables, consumed by the
  E2B conformance and function-benchmark workflows to pin the exact template
  build those runs exercise. Setting them in a deployment environment does
  nothing; do not treat a template id alone as an unpinned deployment.
- A template name is a moving pointer: rebuilding a template under the same
  name changes what a *new* sandbox is made from. It does not touch workspace
  sandboxes that already exist, and no setting makes it — see above.

### The sandbox browser's proxy

```dotenv
# Comma-separated pool of proxy URLs the sandbox browser routes through.
# Credentials inline where the proxy needs them. Empty (the default) means a
# direct connection. SecretStr: never logged.
WORKSPACE_BROWSER_PROXY_URLS=http://user:pass@residential.example:8080,http://user:pass@residential-2.example:8080
```

**Asserted at every browser start, not at sandbox creation.** Emptying the
pool withdraws the proxy from existing sandboxes the next time their browser
starts — no restart, no recreation. This was not true before: the value was
baked into the sandbox's creation environment, so it could be given and never
taken back, and workspace sandboxes are not replaced on template drift.

**One sandbox keeps one entry.** Chosen by hashing the sandbox id, so it
survives restarts, resumes and container replacement. Adding an entry moves
roughly a 1/n share of sandboxes; removing one moves only the sandboxes that
held it. A sandbox's exit IP changes when you change the pool, and not
otherwise. That matters because the feature exists for sign-in pages: a
session cookie bound to an IP logs the person out when the IP hops.

**A person watching right now keeps the browser they have.** A change of
decision closes the browser at the next start so the new setting takes
effect; it does not interrupt a viewer mid-session.

**Every fabric.** The previous mechanism reached only Docker and E2B —
`lemma_local` never read the provisioning environment at all, so the desktop
fabric was never proxied and nothing said so.

**The agent can read the proxy URL.** It is delivered `0600` into a sandbox
with one unprivileged user, which is the agent's own user, and it lands in
`config.json` in the same mode. That keeps it out of a file listing and out
of `/proc/*/cmdline`; it does not hide it from the agent. Put nothing here
that is not scoped to this use.

This setting is deliberately *not* one of the things needing an image roll
(see [Making a new sandbox image take effect](#making-a-new-sandbox-image-take-effect)),
because the decision travels as data rather than as part of the image.

### Reaching a sandbox

Sandboxes call back into Lemma — the CLI inside a workspace, a function
fetching its artifact. These URLs are what they are told to use, and they are
resolved from the sandbox's network position, not the browser's.

```dotenv
WORKSPACE_CALLBACK_API_URL=http://backend:8000
WORKSPACE_CALLBACK_AUTH_URL=http://frontend:8080/auth
WORKSPACE_CALLBACK_FRONTEND_URL=http://frontend:8080
FUNCTION_RUNTIME_GATEWAY_URL=http://backend:8000
```

`WORKSPACE_PORT_ACCESS_URL` publishes a port a machine opened, for previewing
something running on it. It is a base URL (default `API_URL`); the signed
URL is `<base>/public/machine-ports/<grant>/`, unauthenticated by design,
since the grant in the path is the credential. Previews a person or agent
creates on purpose are served differently — on their own subdomain, below.

## Machines

A machine is a workspace sandbox seen from the product: every person's default
machine, and the shared machines a pod's editors create. What a machine is, who
may use one and how its compute is counted is in
[architecture/machines.md](architecture/machines.md); these are the settings
that decide which parts of it a deployment turns on.

```dotenv
# Serve /machines. Off answers every machine route with 404.
MACHINES_API_ENABLED=true
# Let pod editors create machines the pod's agents share.
POD_MACHINES_ENABLED=true
# Stop work at a compute allowance. Metering is always on; this decides
# whether reaching 100% refuses new work and releases running machines.
COMPUTE_BILLING_ENABLED=false
# Move default machines still on the legacy 1x2 size to the plan's default
# size on their next idle release, home and logins included.
MACHINE_SIZE_MIGRATION_ENABLED=false
```

### Previews

A preview turns a port on a machine into a URL people can open, each on its own
origin so hot reload and root-absolute assets work:
`<MACHINE_PREVIEW_SCHEME>://p-<id>.<MACHINE_PREVIEW_DOMAIN>/`.

```dotenv
# Unset (the default) turns previews off; the API says so in a sentence.
# A registrable domain of its own, never a subdomain of Lemma's (see below).
MACHINE_PREVIEW_DOMAIN=previews.example-usercontent.com
# https, or http for a local stack on *.localhost.
MACHINE_PREVIEW_SCHEME=https
# The longest a `link` preview lives before it stops answering.
MACHINE_PREVIEW_MAX_TTL_SECONDS=86400
```

The domain needs a wildcard DNS record and a wildcard certificate, both pointing
at the API. A `private` preview asks the visitor to be signed in to Lemma and
allowed on the machine; a `link` preview works for anyone until it expires.
Either can be revoked, and a revoked one answers 404 at once.

**Serve previews from a registrable domain of their own**, the way GitHub
serves user content from `githubusercontent.com` rather than a subdomain of
`github.com`. A preview runs whatever JavaScript is on the machine — anything
anyone with use of it put there, or a page an agent fetched. Under a subdomain
of Lemma's own domain (`machines.example.com` beside `app.example.com`), that
script is *same-site* with Lemma: the browser sends Lemma's `SameSite`
cookies with its requests to the API, it can set cookies on the parent domain
that Lemma then reads (cookie tossing), and every same-site check treats it
as a sibling. On a domain of its own, every preview is cross-site to Lemma.
Listing that domain on the [Public Suffix List](https://publicsuffix.org/)
also makes previews cross-site to each other. `machines.localhost` under
`make dev` is a local exception.

### Shared machines' disk

A pod machine is shared by many runs on one disk, which on E2B is fixed in size.
The disk janitor, a background job every few minutes, keeps it usable without
touching anything protected (the browser profile, a running service) or any
run still in progress:

```dotenv
# Prune finished runs, then Docker images and build cache, from this fraction.
MACHINE_DISK_PRUNE_FRACTION=0.75
# Refuse new runs on the machine from this fraction.
MACHINE_DISK_REFUSE_FRACTION=0.9
```

### Services

A named service (a dev server behind a preview) keeps its machine awake only
while it writes output. Past this much silence the idle sweep may release the
machine; the service starts again, with a fresh token, when the machine does.

```dotenv
MACHINE_SERVICE_IDLE_SECONDS=14400
```

## Function execution

```dotenv
# How long an API-style call and a job-style run may take before they are cut off.
FUNCTION_API_DEADLINE_SECONDS=120
FUNCTION_JOB_DEADLINE_SECONDS=600
# Reuse a resolved runtime endpoint for this long instead of re-resolving per
# call. Keep it well below WORKSPACE_IDLE_RELEASE_SECONDS, or a cached endpoint
# can outlive the sandbox it points at.
FUNCTION_RUNTIME_ENDPOINT_REUSE_SECONDS=60
```

## Build retention

Every app deploy stores a whole dist, and every function code save stores a whole
artifact. Nothing removed either until this existed, so storage grew with every
deploy for the life of the install. **Retention is on by default and deletes on
the first run after upgrade** — an app with more than `APP_RELEASE_MAX_KEEP`
releases will lose the oldest ones. Set the `*_ENABLED` flags to `false` before
upgrading if you want to look first.

Three knobs, because two are not enough. `KEEP_LAST` is a floor: the N newest
survive at any age, so an app nobody has deployed in a year can still be rolled
back the day a bad deploy lands. `KEEP_DAYS` keeps work that is still being
iterated on. `MAX_KEEP` is the ceiling, and it is what makes the whole thing
bounded — "keep anything recent" has no upper limit of its own, so fifty deploys
in one afternoon would mean fifty retained builds for the next thirty days.

The live release and the live revision are exempt at any age or rank, as is any
revision a PENDING or RUNNING run is pinned to. A pruned entry keeps its row and
shows as "build removed" rather than vanishing, so the history has no
unexplained gaps — but its source and build are removed, so it can no longer be
inspected, previewed, promoted or run. Failed storage deletions remain pending
until cleanup succeeds, even after the retained count reaches its floor.

```dotenv
APP_RELEASE_RETENTION_ENABLED=true
APP_RELEASE_KEEP_LAST=10      # floor: never prune the newest N, whatever their age
APP_RELEASE_KEEP_DAYS=30      # keep anything younger than this, up to the ceiling
APP_RELEASE_MAX_KEEP=20       # ceiling: must be >= KEEP_LAST or startup refuses
APP_RELEASE_RETENTION_INTERVAL_SECONDS=86400  # a periodic work item; no wall-clock alignment
# Apps per round trip. The sweep pages until the candidate set is drained, so
# this bounds one query rather than deciding which apps ever get swept.
APP_RELEASE_RETENTION_BATCH=200
# Wall-clock budget for one sweep. ZERO MEANS UNLIMITED here, unlike
# FUNCTION_RUN_RETENTION_BUDGET_SECONDS where zero disables the sweep.
APP_RELEASE_RETENTION_BUDGET_SECONDS=60

FUNCTION_REVISION_RETENTION_ENABLED=true
FUNCTION_REVISION_KEEP_LAST=10
FUNCTION_REVISION_KEEP_DAYS=30
FUNCTION_REVISION_MAX_KEEP=20
FUNCTION_REVISION_RETENTION_INTERVAL_SECONDS=86400  # a periodic work item; no wall-clock alignment
FUNCTION_REVISION_RETENTION_BATCH=200
FUNCTION_REVISION_RETENTION_BUDGET_SECONDS=60
```

Pruning also runs inline after a deploy or a code save, which is when storage
actually grows; the crons are the backstop for a resource that has *stopped*
being deployed. Watch `apps.tasks.sweep_app_releases.observed`: `examined` high
while `pruned_apps` stays flat means the sweep is finding candidates it never
prunes, which is worth investigating.

## URLs, CORS and cookies

`API_URL` and `FRONTEND_URL` are what a browser uses, so they must be the public
origins, not internal service names. Apps that pods publish are served at
`<slug>.<APP_BASE_DOMAIN>`, which is required outside `local` and `testing`.

```dotenv
API_URL=https://api.example.com
FRONTEND_URL=https://app.example.com
AUTH_FRONTEND_URL=https://app.example.com
AUTH_WEBSITE_BASE_PATH=/auth
APP_BASE_DOMAIN=apps.example.com
SUPERTOKENS_CORE_URL=http://supertokens:3567

CORS_ORIGINS=["https://app.example.com"]
CORS_ORIGIN_REGEX=
# Keep the API session host-only. Private app assets use their own host cookie.
SESSION_COOKIE_DOMAIN=
SESSION_COOKIE_SECURE=true
SESSION_COOKIE_SAME_SITE=lax
```

Apps that are not public open at their hosted HTTPS address only for people
allowed to read them. The address shows a sign-in page that asks the API for a
one-minute ticket (with the API session cookie, which every app origin may
already send), then trades it on the app's own origin for a host-only
`__Host-lemmaAppAccess` cookie. Both are signed with `SECRET_ENCRYPTION_KEY`;
neither is stored. The cookie opens that app's pages and files and nothing else,
and lasts 12 hours before the page quietly fetches a new one.

Each private read rechecks that the session behind the cookie is still live,
the account in good standing and the app permission unchanged, at most every
`APP_ACCESS_CACHE_TTL_SECONDS` (default and maximum 60; `0` checks every
request). That is how late a sign-out, a deactivation or a removed share reaches
what the API serves for an app.
Private files are `Cache-Control: private, no-cache` with an ETag, so browsers
revalidate every use and shared caches keep nothing. The exception is a script,
style, image or font whose name carries its content's hash, as a bundler's do:
`private, max-age=240`. A browser that already loaded it may reuse its own copy
for four minutes. With the minute above, that copy can outlast lost access by up
to five. The page around it and every API call are still refused.

The API gzips the app files it serves, public and private, for callers that
accept it. A proxy in front has nothing left to compress there, and must keep
`Accept-Encoding` and `Vary` as they are.

This needs only what serving apps already needs: the wildcard app host routed to
the API, credentialed CORS for the app origins, and a sign-in page that honours
`redirect_uri`. `AUTH_WEBSITE_BASE_PATH` is appended to an `AUTH_FRONTEND_URL`
with no path of its own.

On plain HTTP only public apps open at the app address -- the desktop and the
Docker install among them -- unless the stack sets `PRIVATE_APPS_OVER_HTTP=true`.
That is for a local development stack only: it is refused outside
`ENVIRONMENT=local`/`testing`, and applies only to app hosts under `.localhost`,
which never leave the machine. There a private app opens by the same ticket and
checks, and the cookie is a host-only `lemmaAppAccess` without `Secure`, which
the `__Host-` name requires. `make dev` sets it.

An app framed in the web app is signed in only if the web app, the API and the
app are one site to the browser. `localhost` and `<slug>.apps.lemma.localhost`
are not, so with `make dev`'s default addresses the access page asks you to
sign in. `make dev DEV_ONE_SITE=1` serves the web app at `lemma.localhost`, the
API at `api.lemma.localhost` and the session cookie on `.lemma.localhost`.

## Outside MCP clients

Pods are served to Claude, ChatGPT and other MCP clients at
`<API_URL>/mcp/<pod id>`, with an OAuth authorization server under `/oauth`
([how it works](architecture/mcp-connector.md)). `API_URL` is the OAuth issuer
and the base of every pod's MCP URL, so it must be the address clients reach —
and for Claude and ChatGPT, one reachable from the public internet.

```dotenv
MCP_ACCESS_ENABLED=true
MCP_ACCESS_REQUESTS_PER_MINUTE=300           # per connected client, per pod
MCP_ACCESS_AUTHORIZE_REQUESTS_PER_MINUTE=60  # sign-in requests, per source IP
MCP_ACCESS_REGISTRATIONS_PER_HOUR=300        # dynamic registrations, per source IP
MCP_ACCESS_TOKEN_REQUESTS_PER_MINUTE=600     # token + revoke, per client per source IP
MCP_ACCESS_TOKEN_REQUESTS_PER_ADDRESS_PER_MINUTE=6000  # token + revoke, per source IP, any client
```

## Web chat and forms for people outside a pod

A pod's web widgets put its chat, and forms for tables it opens to visitors, on
other people's sites, reached by a public key anybody can copy off the page.
They are off until an operator turns them on; while off, every `/public/web`
endpoint and hosted page answers 404 and no widget can be set to answer anybody.

```dotenv
PUBLIC_WEB_ENABLED=true
# Optional: an origin of its own for Lemma's hosted chat and form pages, routed
# to the API but sharing no cookies with it. Unset, they are served on API_URL.
PUBLIC_PAGES_URL=https://pages.example.com
```

With `PUBLIC_PAGES_URL` set, hosted pages answer only on that host, and that
origin -- not `API_URL`'s -- is the one every widget allows.

Bot protection is on by default: a visitor's browser solves an Altcha
proof-of-work before an anonymous chat starts and before an email code is sent.
It needs nothing configured and is independent of sign-in's
`AUTH_ALTCHA_ENABLED`; without `AUTH_ALTCHA_HMAC_KEY`, challenges are signed
with a key derived from `SECRET_ENCRYPTION_KEY`. Turn it off only behind
protection of your own:

```dotenv
PUBLIC_WEB_ALTCHA_ENABLED=false
```

On a server people test pages on, a visitor's email-code step can't be
finished: the addresses testers type reach no inbox. Name the code instead, and
every code a visitor is sent is those six digits and nothing is mailed. Expiry,
the five-guess limit and rate limits still apply. Anybody who knows it can
confirm any address on that server's widgets, so startup refuses it when
`ENVIRONMENT=production`. Unset by default; a local stack with
`EMAIL_TRANSPORT=filesystem` needs none, since the code lands in
`EMAIL_OUTPUT_DIR`.

```dotenv
PUBLIC_WEB_TEST_VISITOR_CODE=424242
```

## Authentication and email

Email transport, sender identity, and the sign-up abuse controls are covered in
[authentication hardening](authentication-hardening.md), which documents the
`AUTH_*`, `SMTP_*` and `RESEND_*` settings together with the reasoning behind
each default. The short version:

```dotenv
EMAIL_TRANSPORT=smtp          # smtp | filesystem
EMAIL_OUTPUT_DIR=/tmp/lemma-emails   # filesystem transport only
AUTH_EMAIL_VERIFICATION_REQUIRED=true
AUTH_ABUSE_PROTECTION_ENABLED=true
# open | invite_only | closed. Unset means open.
SIGNUP_MODE=
# false: no new accounts by email (password or code); providers still work.
EMAIL_SIGNUP_ENABLED=true
# Pods in other organizations one account may ask to join (or join) per 24h.
POD_JOIN_REQUESTS_PER_DAY=3
```

### Who may sign up

`SIGNUP_MODE` decides who can create an account, on every path that creates
one — email and password, an OAuth provider, and email-code sign-in:

- `open` — anyone who reaches the sign-up page. The default for hosted and
  self-hosted deployments, and what they did before the setting existed.
- `invite_only` — only an address holding a pending, unexpired organization
  invitation. Anyone else is told "This Lemma is invite-only. Ask someone
  already on it for an invitation."
- `closed` — nobody.

People who already have an account sign in whatever the mode is — a sign-up
for an address that already has a password is answered "you already have an
account", with a way to sign in, never with the mode's refusal — and the first
account on a deployment with no accounts at all is admitted whatever the mode —
there is nobody yet who could have invited it. That check is a read, not a
reservation: two signups racing on an empty database could both get in, so a
server that wants a closed door from the first request should create its first
account before exposing the sign-up page.

Unset means `open` on Lemma Desktop too. Desktop sets `SIGNUP_MODE` only while
the installation is shared, from its *Who can join* choice; see
[Desktop security](architecture/desktop-security.md).

`EMAIL_SIGNUP_ENABLED=false` narrows any mode further: a new account cannot be
created with an email address, by password or by emailed code, and the person
is told "Please continue with Google." Provider sign-up, existing accounts and
an invitee (a proven address, or the invitation's link) are unaffected.

`POD_JOIN_REQUESTS_PER_DAY` (default 3) caps how many pods, in organizations an
account does not belong to, it may ask to join or join in 24 hours. Joining
pods in your own organization is not counted, and neither is accepting an
invitation. Over the cap the request is refused with `429
POD_JOIN_RATE_LIMITED`.

### Signing in with Google, Microsoft or Apple

A provider is registered only when every value it needs is set, and the
sign-in page draws a button only for the providers the backend registered (it
asks SuperTokens' `/loginmethods`), so a button never leads somewhere
unconfigured.

```dotenv
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
MICROSOFT_CLIENT_ID=
MICROSOFT_CLIENT_SECRET=
# Unset is `common`: personal and work accounts both.
MICROSOFT_TENANT_ID=
# Sign in with Apple: the Services ID (not the app's bundle id), the team
# that owns it, and the Sign in with Apple key.
APPLE_CLIENT_ID=com.example.signin
APPLE_TEAM_ID=
APPLE_KEY_ID=
# The .p8 file's contents, BEGIN and END lines included. Newlines may be
# written as \n. A value that is not an EC private key leaves Apple
# unregistered and logs identity.apple_sign_in.private_key_unusable.
APPLE_PRIVATE_KEY=
# The phone app's bundle id, for its native Sign in with Apple. Needs the four
# above; unset, the phone does not offer Apple.
APPLE_APP_BUNDLE_ID=work.lemma.mobile
```

Google and Microsoft send the browser straight back to the sign-in page, so
their consoles list `<AUTH_FRONTEND_URL>/auth/callback/google` and
`<AUTH_FRONTEND_URL>/auth/callback/active-directory`.

Apple answers with a form POST, which only the API can take. Its return URL
is `<API_URL>/st/auth/callback/apple`; the API forwards the browser to
`<AUTH_FRONTEND_URL>/auth/callback/apple`, and only ever to that origin, so a
sign-in with Apple has to start from the sign-in page on `AUTH_FRONTEND_URL`.
In the Services ID, list the hosts of both URLs as its domains and the API's
URL as its return URL. Apple shows the person's name to Lemma once, on the
first sign-in, and Lemma keeps it then.

The phone app signs in with Apple natively, not through that redirect, and
Apple issues its sign-in to the app's bundle id rather than the Services ID.
With `APPLE_APP_BUNDLE_ID` set, the provider registers a second client for the
bundle id, signed with the same team, key id and key; the phone names it
(`clientType: "ios"`) when it posts Apple's id token to `/st/auth/signinup`,
and the web, which names no client, keeps its own. In the Apple Developer
account, the App ID for that bundle id needs the *Sign in with Apple*
capability, and the Services ID and the key must be grouped under the same
primary App ID (simplest: the app's own App ID as the primary), so one key
signs for both clients. No return URL is involved.

When someone who signs in with Apple deletes their account, Lemma asks Apple
to revoke that sign-in, as Apple asks of apps that offer it. Each Apple
sign-in's refresh token is kept for this, sealed with the secret cipher in the
SuperTokens user's metadata, and the deletion's work item spends it just
before it removes the user. While Apple is unreachable the item waits and
tries again; anything Apple answers is final, and the deletion finishes.
Revoking signs a client secret with the same key, so keep the `APPLE_*`
values set for as long as any account was made with Apple.

**Register your sending domains with Apple before turning it on.** Someone who
chooses *Hide My Email* signs up as an `@privaterelay.appleid.com` address,
and Apple forwards mail to it only from senders registered under *Sign in with
Apple for Email Communication* in the Apple Developer account, authenticated
by SPF for the envelope sender or DKIM for the From domain. Until the From
domain of `SMTP_FROM_EMAIL` or `RESEND_FROM_EMAIL` is registered (and the
envelope-sender domain too, if your provider uses its own), the welcome mail,
invitations and codes to those people bounce, and with the bounce webhook set
up a hard bounce switches the account off. An address on the relay that has
no account here is sent to Apple from the email box rather than mailed a
code: the code would bounce, or make an account that Apple could not then
sign in to.

**Resend is not a transport.** To send through Resend, leave
`EMAIL_TRANSPORT=smtp`, set `RESEND_API_KEY` and `RESEND_FROM_EMAIL`, and leave
`SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM_EMAIL` unset — the
sender then dials `smtp.resend.com:465` with the key as the password. Setting
all four explicit SMTP values wins over Resend, which is how a deployment ends
up sending through a server it configured months ago and forgot.

`EMAIL_TRANSPORT=resend` was documented here and is not a value the setting
accepts. It aborts `Settings()` at import, before logging is set up, so the
operator gets a bare pydantic traceback rather than a message.

`RESEND_FROM_EMAIL` has **no default**. It used to fall back to a Lemma-owned
domain, which meant an unconfigured deployment sent password resets from a
domain it did not own — those fail DMARC silently and lock people out with
nothing in the logs to explain it. Set it, or leave Resend unconfigured.

**When no mail can be sent.** With `EMAIL_TRANSPORT=smtp` and neither Resend
nor all four SMTP values set, nothing is sent and each attempt logs
`identity.email.not_sent` at warning level with the reason. The product says so
where it would otherwise promise mail: a new invitation comes back with
`emailed: false` and its `accept_url`, which the People page offers to copy; a
password reset answers that email isn't set up; and email-code sign-in refuses
before minting a code (`EMAIL_NOT_CONFIGURED`) and points at a password instead.
The filesystem transport is not "no mail" in this sense — it writes a spool for
tests and the dev stack to read, and every send succeeds. Chat signup is the
exception that treats the spool as no mail, because nobody in a chat can read
it: on either, a sender a shared bot does not recognise is told how to be
recognised instead of being asked for an address (see
[chat onboarding](operators/chat-onboarding.md)).

On a local installation (`ENVIRONMENT=local`), a signed-in user can ask whether
mail can be sent (`GET /users/me/email-delivery`) and send a test email to their
own address (`POST /users/me/email-delivery/test`, rate limited per account
while the auth abuse controls are on). Both answer 404 on any other deployment.

### Agent email surfaces

Separate from the transactional mail above: this is how *agents* send and
receive email. Each agent gets its own address at creation, which people can
write to and reply to. The address is returned as `surface_identity_email` on
the surfaces API; no screen displays it yet, so today you read it from the API
or from the `agent_surfaces` row.

```dotenv
RESEND_API_KEY=re_...              # shared with transactional mail above
RESEND_INBOUND_DOMAIN=ops.example.com   # verified, catch-all inbound
RESEND_WEBHOOK_SECRET=whsec_...    # Svix secret for the inbound webhook
RESEND_FROM_NAME=Lemma
```

Point a Resend webhook at `POST /surfaces/webhooks/resend` and select
`email.received`. Two things are worth knowing:

- **`RESEND_INBOUND_DOMAIN` has no default and must be a domain you own.** Agent
  addresses are minted on it (`{agent}.{pod}@{domain}`, and `{pod}@{domain}` for
  the pod's own assistant) and inbound routing matches on it, so a wrong value
  means mail that bounces on the way out and matches no surface on the way back.
  The domain is one catch-all shared by every organization, so role addresses
  are reserved: a pod named "Postmaster" gets `postmaster-k3p9@`, never
  `postmaster@`. Matching ignores separators, so "Post Master" and "Post-Master"
  are the same request and get the same answer.
- **The key and the domain together are the switch.** Set both and every pod and
  agent gets a mailbox as it is created; leave either unset and they do not.
  There is no separate enable flag — there was one, and being read per process
  it could be on where the surfaces catalog runs and off where sends run, which
  presents as the UI offering email while delivery reports that the pod has no
  surface.
- **One mailbox per agent, and connecting email returns it.** The address exists
  from the moment the agent does, so `POST /pods/{id}/surfaces` with no `name`
  hands back the surface already carrying it rather than minting a second one.
  Pass a `name` to create a genuinely separate Resend surface.
- **`RESEND_WEBHOOK_SECRET` is per *endpoint*.** Svix derives the signature from
  the secret of the endpoint that sent the request, so if bounces are a separate
  Resend endpoint, its secret differs — set `RESEND_BOUNCE_WEBHOOK_SECRET` for
  that one and leave this as the main webhook's. A single endpoint carrying both
  event types needs only `RESEND_WEBHOOK_SECRET`.

A mailbox is created when an agent first needs one and has no other way to reach
anyone — including the pod's own assistant, and agents that predate per-agent
mailboxes. Nothing is minted for a pod that never messages anybody.

Because every pod sends from that one verified domain, its deliverability and
abuse reputation are shared. Two limits bound that, both in Redis and both
fixed-window:

| Limit | Scope | Default |
| --- | --- | --- |
| Pushes to a member outside the app | per pod, per recipient, per hour | 20 |
| Outbound emails | per pod, per day | 200 |

The second is the one that matters for a shared domain: an agent messaging five
hundred different people once each never trips the first. Both fail *open* if
Redis is unreachable — "nobody can be told anything while Redis is down" is the
wrong way for a ceiling on a runaway loop to fail. Either way the line is
already in the recipient's channel in Lemma; past a limit only the push or the
mail is declined, and its delivery says why.

## Storage

Object storage holds uploads and generated artifacts. `auto` picks local disk
when no bucket is configured. See
[object storage](../lemma-backend/docs/operators/object-storage.md) for the
per-cloud credentials.

```dotenv
STORAGE_BACKEND=auto          # auto | local | gcs | s3 | azure
STORAGE_BUCKET=
LOCAL_OBJECT_STORAGE_ROOT=/var/lib/lemma/object-storage
LOCAL_FILE_STORAGE_ROOT=/var/lib/lemma/files
```

## Secret encryption

Connector credentials and other stored secrets are encrypted at rest. The
provider decides where the key comes from. `auto` resolves by what you have
configured, in this order: `gcp_kms` when `GCP_KMS_KEY_NAME` is set, else
`gcp_secret_manager` when `GCP_SECRET_MANAGER_SECRET_NAME` is set, else
`static`.

```dotenv
SECRET_KEY_PROVIDER=auto      # auto | static | gcp_kms | gcp_secret_manager | keychain
SECRET_ENCRYPTION_KEY=
GCP_KMS_KEY_NAME=
```

The local-key provider is named `static`. This said `env`, which the setting
does not accept and which aborts `Settings()` at import.

Rotating or losing this key makes every encrypted row unreadable. Treat it as
durable state, not configuration.

## Models

Lemma talks to any OpenAI-compatible or Anthropic-compatible endpoint, and to
Google's Gen AI API (Gemini) on either of its hosts. There is no
provider-specific logic beyond those three shapes.

```dotenv
LEMMA_DEFAULT_MODEL_TYPE=openai_compat   # openai_compat | anthropic_compat | google_genai
LEMMA_OPENAI_API_KEY=
LEMMA_OPENAI_BASE_URL=https://api.openai.com/v1
LEMMA_OPENAI_DEFAULT_MODEL=
# Comma-separated. The vision list marks which of them accept images.
LEMMA_OPENAI_MODEL_NAMES=
LEMMA_OPENAI_VISION_MODEL_NAMES=
# Default reasoning effort for reasoning models: none | minimal | low | medium | high.
# Empty keeps the provider's default. Sent only to the models in the reasoning
# list -- every configured model when that list is empty and an effort is set.
LEMMA_OPENAI_REASONING_EFFORT=
LEMMA_OPENAI_REASONING_MODEL_NAMES=

LEMMA_ANTHROPIC_API_KEY=
LEMMA_ANTHROPIC_DEFAULT_MODEL=claude-sonnet-4-6

# Google (LEMMA_DEFAULT_MODEL_TYPE=google_genai). With a project set, models run
# on Vertex AI as a service account: the key file below if given, else the
# identity the server runs as (Workload Identity on GKE, or
# `gcloud auth application-default login` on a laptop), which needs
# roles/aiplatform.user. Without a project, the Gemini API with its API key.
LEMMA_GOOGLE_VERTEX_PROJECT=
LEMMA_GOOGLE_VERTEX_LOCATION=global
LEMMA_GOOGLE_SERVICE_ACCOUNT_JSON=
LEMMA_GOOGLE_API_KEY=
LEMMA_GOOGLE_DEFAULT_MODEL=gemini-4-hydrogen
LEMMA_GOOGLE_MODEL_NAMES=gemini-4-hydrogen,gemini-4-argon,gemini-4-carbon,gemini-3.8-flash
# Image models, for the generate_image tool. Never an agent's chat model.
LEMMA_GOOGLE_IMAGE_MODEL_NAMES=gemini-3.1-flash-image
# Offer the Google models above BESIDE the default profile instead of as it:
# they appear as a second built-in profile, `system:google`, so agents can pick
# Gemini without moving the ones pinned to LEMMA_DEFAULT_MODEL_TYPE's models.
# Opt-in, because LEMMA_GOOGLE_API_KEY alone also answers decisions. Chat
# models only there; image generation still uses the default profile.
LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES=
# LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES=google_genai

# Embeddings and reranking for datastore search. `local` runs in-process and
# needs no key; the dimension must match what your index was built with.
EMBEDDING_PROVIDER=auto       # auto | local | openai_compat
EMBEDDING_DIMENSION=768
RERANKER_MODE=off             # off | local | openai_compat
# The provider's exact model id; on Fireworks that is the full
# `accounts/fireworks/models/...` form. A rerank slower than the timeout, or
# one that fails, leaves search in first-stage order and logs
# `datastore.reranker.openai_compat_failed.degraded`.
OPENAI_COMPAT_RERANKER_MODEL=qwen3-reranker-8b
RERANKER_TIMEOUT_SECONDS=5

WEB_SEARCH_PROVIDER=auto      # auto | duckduckgo | searxng | brave
BRAVE_SEARCH_API_KEY=
SEARXNG_URL=
```

### Generation settings

Reasoning effort, output cap, temperature, `top_p` and an Anthropic thinking
budget are set in four places, each overriding the one before: the model's
catalog entry (`default_model_settings`; for the system profile, the reasoning
variables above), the runtime profile's `model_settings`, the agent
(`agent_runtime.settings`), and a workflow agent step (`generation`). A field a
layer leaves unset is inherited. The output cap is still clamped to the room
the context window leaves.

Reasoning effort is sent to an OpenAI-compatible model, and a thinking budget to
an Anthropic-compatible one, only when the model's catalog entry declares the
`REASONING` capability -- `reasoning_model_names` when a provider is added in
Settings -> Models. A model that does not reason rejects the field. Agent Host
runs drive their own model loop and ignore these settings.

### Decisions

`POST /pods/{pod_id}/decisions` answers closed questions -- a choice, several
choices, yes or no, a point on a scale -- about some evidence. One provider
answers them for the whole deployment. By default it is Google's Decisions API
when `LEMMA_GOOGLE_API_KEY` is set, and the language model configured above when
it is not, so decisions need no setting at all.

```dotenv
DECISION_PROVIDER=gemini      # gemini | model | typesafe
# Google's decision model. It is served on the Gemini API only, which refuses
# service accounts, so it takes LEMMA_GOOGLE_API_KEY even where models run on
# Vertex AI. Without the key the `model` provider answers instead.
GEMINI_DECISION_MODEL=gemini-decision-1
GEMINI_DECISION_PRICE_PER_MILLION_INPUT_TOKENS_USD=0.10
# The model the `model` provider asks, by public name. Empty: the default model.
# A small, fast model is a good choice; decisions are short.
DECISION_MODEL=

# Typesafe System One, a classifier built for this. Opt-in: nothing is sent to
# it unless DECISION_PROVIDER=typesafe. Chosen without its key, the `model`
# provider answers instead (with a warning), so decisions keep working.
TYPESAFE_API_KEY=
TYPESAFE_MODEL=jev-latest
# Set so its calls count toward the spend limits below.
TYPESAFE_PRICE_PER_MILLION_INPUT_TOKENS_USD=

DECISION_INTERACTIVE_TIMEOUT_SECONDS=8
DECISION_BACKGROUND_TIMEOUT_SECONDS=25
DECISION_RATE_LIMIT_PER_MINUTE=600   # per organization and priority; 0 for none
```

Choosing `typesafe` sends the evidence of every decision to Typesafe, and a
Google key with the `gemini` default sends it to Google, so list whichever
applies wherever your deployment names the processors its users' data reaches.

Live voice calls ask one decision of this API per finished turn, with
`priority: interactive`: whether it is conversation for the voice alone or
work for the agents. Anything short of a confident "conversation" is treated
as work, so a slow or unavailable provider costs a call an extra agent step,
never a dropped request.

### Calls

A voice call talks through one of three engines; a server offers the ones it
has keys for. The agents behind every call are the pod's own, on the models
configured above.

```dotenv
CALL_VOICE_ENGINE=gemini_live      # gemini_live | openai_realtime | cascade

# gemini_live: one native-audio session, with a Gemini API key or through
# Vertex AI as this server's own service account (no key; see below).
GEMINI_API_KEY=
GEMINI_VERTEX_PROJECT=                   # set it to use Vertex AI instead of the key
GEMINI_VERTEX_LOCATION=us-central1       # or global
GEMINI_LIVE_MODEL=gemini-3.8-live
GEMINI_LIVE_VOICE=

# openai_realtime: OpenAI's realtime model; the mini one, because the voice
# only talks and the agents do the thinking.
OPENAI_API_KEY=
OPENAI_REALTIME_MODEL=gpt-realtime-2.1-mini
OPENAI_REALTIME_VOICE=marin

# cascade: Deepgram listens and speaks, a Lemma model answers.
DEEPGRAM_API_KEY=
CASCADE_STT_MODEL=flux-general-multi     # ten languages incl. Hindi; flux-general-en for English only
CASCADE_STT_LANGUAGE_HINTS=[]            # e.g. ["hi","en"]; empty detects freely
CASCADE_EAGER_EOT_THRESHOLD=0.5          # empty waits for the confirmed end of turn
CASCADE_TTS_VOICE=aura-2-thalia-en       # the default voice
CASCADE_TTS_VOICES={"hi":"flux-anjali-hi"}  # voice per caller language; Flux voices speak Hindi
CASCADE_TALKER_MODEL=                    # public name; empty: the default model
CASCADE_TALKER_REASONING_EFFORT=none

# The model a call's coordinator and its sub-agents run on, by public name.
# Empty: the agent's own. Their turns are many and short, so a fast one fits.
CALL_COORDINATOR_MODEL=

# What stands between the voice and the work, when a call's start frame names
# none: `agent` (a yes/no gate, then one coordinator agent that delegates) or
# `decision` (decisions route each turn to a task and judge each report; uses
# the DECISION_* provider for every turn).
CALL_COORDINATOR=agent

CALL_MAX_MINUTES=60
CALLS_PER_USER=2
CALL_QUIET_WINDOW_MS=700
```

With `GEMINI_VERTEX_PROJECT` set, `gemini_live` connects to Vertex AI's Live
API with the token of the service account the server runs as, read from the
metadata server GKE (Workload Identity) and Compute Engine provide; nothing is
stored, and it takes the place of `GEMINI_API_KEY`. Grant that account
`roles/aiplatform.user` in the project, and set `GEMINI_LIVE_MODEL` to a Live
model Vertex AI serves in that location, which is not always named as the
Gemini API names it. Outside Google Cloud there is no metadata server, so use
the key.

The cascade talker answers every turn, so pick a model that can answer without
reasoning first: a thinking-only model spends the caller's silence on tokens
nobody hears. Every engine sends the caller's audio to its provider, and the
cascade sends the transcript to the talker's; list them wherever your
deployment names the processors its users' data reaches.

## Spend limits

Nothing is limited by default: usage is metered but never refused. Set any of
these and model work that would take an organization or a person past the limit
is refused with `USAGE_LIMIT_EXCEEDED`, naming which limit was reached. A
billing or plan module, where one is installed, takes precedence over all of it.

A limit is enforced against a price, and there is not always a trustworthy one.
By default that work runs rather than being refused — see [When the cost of the
work cannot be
established](#when-the-cost-of-the-work-cannot-be-established) below, which
every deployment that bills for usage needs to read.

```dotenv
# USD. Unset means unlimited.
USAGE_ORG_MONTHLY_LIMIT_USD=
USAGE_USER_WEEKLY_LIMIT_USD=
USAGE_USER_MONTHLY_LIMIT_USD=

# Per-organization monthly caps, overriding USAGE_ORG_MONTHLY_LIMIT_USD.
# A JSON list; each entry names either an exact `slug` or a `slug_prefix`.
USAGE_ORG_LIMIT_OVERRIDES_JSON=
```

An override entry looks like `{"slug": "acme", "monthly_limit_usd": 5.0}`, or
`{"slug_prefix": "trial-", "monthly_limit_usd": 0}` to cap a family of
organizations at once. Slugs are organization handles, not display names.

Machine time is metered in **compute units**: one CU is one hour of a 2 vCPU /
4 GB machine, and other sizes accrue them in proportion to their vCPUs (a 4x8
machine, two an hour). A default
machine's time counts against its person; a pod machine's against the
organization. Set a price and it counts in the USD limits above, beside model
calls; set an allowance and it is limited on its own as well.

```dotenv
# USD per compute unit. Unset records machine time at no cost.
USAGE_COMPUTE_UNIT_USD=
# Monthly allowances in compute units. Unset means none beyond the USD limits.
USAGE_USER_MONTHLY_COMPUTE_UNITS=
USAGE_ORG_MONTHLY_COMPUTE_UNITS=
```

An allowance is only enforced with `COMPUTE_BILLING_ENABLED=true` (see
[Machines](#machines)): warnings at 80% and 95%, and at 100% no new processes,
then a grace period, then the machine is released with its browser closed
cleanly.

Answering people outside an organization -- contacts, and strangers in groups --
has a ceiling of its own, which an organization owner sets in Usage. Until one
does, this default applies; an owner who removes the cap chose no limit, and
the default does not apply to them.

```dotenv
# USD a month. Unset (empty) means no default ceiling.
USAGE_CONTACTS_MONTHLY_DEFAULT_USD=50
# How many contacts the organization's bots may answer at all -- people an
# agent has replied to, not everybody in a group. Unset (empty) means no
# default ceiling.
USAGE_CONTACTS_MAX_DEFAULT=500
```

### When the cost of the work cannot be established

A limit is enforced against a price, and there is not always one to enforce
against. The price catalog will only back a budget when it matched the model
through *that provider's own* base URL — so a model served through an
OpenAI-compatible gateway (vLLM, LiteLLM, OpenRouter, a hosted inference
provider, a corporate proxy) resolves the **vendor's** list price rather than
what the gateway charges to serve it, and is deliberately not enforceable.
`gpt-4o` behind a gateway is as unenforceable as anything else.

```dotenv
# allow (default) | refuse
USAGE_UNPRICED_LIMIT_POLICY=allow
```

`allow` drops the refusal, not the accounting. The request runs and is metered,
and is still priced with whatever rate the catalog holds — which for a gateway
is the vendor's list price, so the limit goes on binding *approximately* rather
than not at all. Only a model the catalog knows no rate for at all is recorded
with no cost. It is the default because refusing is almost always the wrong
answer for whoever reaches this: a spend cap set as a guardrail became a total
outage the moment it was pointed at a gateway.

**`refuse` is what you want if you bill somebody else for this usage** — a
limit you cannot measure is not a limit — and you have to set it, because the
default will not. If you run a paid multi-tenant deployment, set it now:

```dotenv
USAGE_UNPRICED_LIMIT_POLICY=refuse
```

Either way, the API and worker report at startup which models cannot back a
limit, so a deployment on the default is told when its limits have stopped
binding rather than discovering it from a bill.

This setting covers the **price** and nothing else. A request whose *shape* has
no price — a priority service tier, `extra_body` raising the output ceiling, 1h
cache writes — is asking the provider for billable work the adapter never sees,
and is refused under a monetary limit whatever this is set to.

The third option is to state the prices yourself, which makes them enforceable
and keeps the limit binding:

```dotenv
LEMMA_SYSTEM_MODEL_METADATA_JSON='{"my-model": {"input_per_million_usd": 0.14, "output_per_million_usd": 0.28}}'
```

Set a limit without stating prices and the API and worker say so at startup,
naming the models and the policy in force — look for
`agent.module.system_models_cannot_back_a_spend_limit.degraded`. It is logged
only when a limit could actually apply, so a deployment with no limits stays
quiet.
`0` refuses all model work for that organization, which is how you park one
without deleting it.

The most specific rule wins, not the last one written: an exact `slug` beats
any `slug_prefix`, and a longer prefix beats a shorter one. Two rules of equal
specificity are settled by the later one. Malformed JSON applies **no**
per-organization caps and logs a warning at startup — check for
`usage.limit_overrides.unparseable` if a cap you expected is not biting.

## Document processing

```dotenv
DOCUMENT_PROCESSOR=markitdown # markitdown | docling | kreuzberg
DOCUMENT_PROCESSING_OCR_ENABLED=false
DOCUMENT_PROCESSING_MAX_FILE_BYTES=
DOCUMENT_PROCESSING_LAYOUT_STRATEGY=auto  # auto | always
DOCUMENT_PROCESSING_TABLE_MODEL=tatr      # tatr | slanet_plus | disabled | …
DOCUMENT_PROCESSING_EXTRACTOR_MAX_THREADS=4
```

`markitdown` runs in-process. `docling` and `kreuzberg` are HTTP services and
need `DOCLING_SERVE_URL` or `KREUZBERG_URL` respectively. The `kreuzberg`
adapter also speaks the Xberg 1.x wire format (the renamed continuation of the
project), so the engine can be swapped by changing the image tag alone.

Layout inference dominates extraction cost, so `DOCUMENT_PROCESSING_LAYOUT_STRATEGY`
is the main CPU-per-document lever: `auto` pre-screens pages and runs the model
only where it helps, `always` runs it on every page. It is honoured by Xberg 1.x;
Kreuzberg v4 has no page-selection knob and always runs layout.
`DOCUMENT_PROCESSING_EXTRACTOR_MAX_THREADS` caps the extractor's internal thread
pool — left unset it sizes itself from the host CPU count and ignores the
container's CPU limit.

### Embedding

```dotenv
EMBEDDING_PROVIDER=auto          # auto | local | openai_compat
LOCAL_EMBEDDING_MODEL=BAAI/bge-base-en-v1.5
LOCAL_EMBEDDING_THREADS=4        # pin to the worker's CPU allocation
LOCAL_EMBEDDING_MAX_TEXTS_PER_CALL=256
LOCAL_EMBEDDING_BATCH_SIZE=32
```

`auto` embeds locally on CPU in local/testing and calls an OpenAI-compatible
service elsewhere. **On the local path, embedding — not extraction — dominates
ingestion cost**: measured at ~209s vs ~34s per document on a 100-paper corpus.
Three things govern it:

- **`LOCAL_EMBEDDING_THREADS`** is the one to set. Left at 0, ONNX Runtime sizes
  its thread pool from the *host's* CPU count rather than the container's cgroup
  limit and oversubscribes the cores it has. Measured directly on a 2-CPU
  container with bge-base: 604 ms/chunk unset against 264 ms/chunk pinned.
- **`LOCAL_EMBEDDING_MAX_TEXTS_PER_CALL`** bounds peak memory. A document is
  embedded per-document and a long paper can produce hundreds of chunks (533 for
  a 95-page paper), which held enough live at once to OOM-kill the worker.
- **`LOCAL_EMBEDDING_MODEL`** trades quality for throughput:
  `BAAI/bge-small-en-v1.5` measured ~3.4x faster on CPU (126 vs 432 ms/chunk on
  4 cores) at 384 dimensions, against MTEB retrieval 51.68 vs 53.25. **Changing
  it is a re-index** — the dimension is baked into each pod's vector column, so
  `EMBEDDING_DIMENSION` must move with it and existing chunks must be
  re-embedded.

### Ingestion throughput and fairness

```dotenv
WORK_CLASSES=                          # empty = every class; e.g. ingestion
WORK_SLOTS_JSON={"ingestion": 4}       # per-class slots per process
WORK_MAX_RUNNING_JSON={"ingestion": 4} # per-class cap per pod
```

Document processing is a `file.process` work item in the **ingestion** class,
which has its own slots, separate from the **interactive** class that serves
agent turns and surface messages. A large upload therefore cannot occupy the
slots interactive work needs. Ingestion's slots (4 per process by default) are
the real cap on concurrent extractions and the main lever on worker peak RAM.

Every class claims fairly across pods, under a per-pod cap (4 running
extractions per pod by default, as the old per-pod in-flight gate allowed). So one tenant uploading a thousand documents
waits behind itself, not in front of everyone else, and every file is still
processed eventually: the backlog is the `work_items` table.
`WORK_LIMIT_OVERRIDES_JSON` raises the cap for one organization or pod.

Leaving `WORK_CLASSES` empty runs every class in one process. The local stack,
desktop and `make dev` embed the worker inside the API process and always run
every class — that process is the whole deployment. Split deployments run
several `python -m app.worker` processes, for example `WORK_CLASSES=ingestion`
on a memory-heavy one and the rest on another; every class must run somewhere.

### Worker shutdown

`python -m app.worker` drains on SIGTERM: claiming stops at once, running jobs
are handed back uncharged at their next safe point, and each class waits at most
its own grace before releasing what is left. `interactive` has 90 seconds built
in; every other class gets `WORK_SHUTDOWN_GRACE_SECONDS` (default 20);
`WORK_SHUTDOWN_GRACE_JSON` overrides any class, for example
`{"interactive": 120}`. Then the process exits 0. Set the platform's termination
grace above the longest class grace plus teardown (120 seconds for the
defaults). See [reliability operations](../lemma-backend/docs/operators/reliability.md).

## Observability

Off by default. [Observability](observability.md) documents the full OTel
surface, including the separate `LLM_OTEL_*` pipeline for model-call traces.

```dotenv
OBSERVABILITY_ENABLED=true
OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4317
OTEL_SERVICE_NAME=lemma-backend
OTEL_TRACES_SAMPLER_ARG=0.05
# How often the worker samples work-queue depth and the oldest ready item per
# class (lemma.work.* gauges).
WORK_GAUGE_INTERVAL_SECONDS=15
```

Set `LEMMA_RELEASE_SHA` too — see [Release identity](#release-identity). Without
it every signal reports `service.version=unknown` and nothing correlates to a
deploy.

## Chat surfaces

Each surface needs its own credentials, and none is required — a surface with no
token is simply inactive. Local installs have no public URL, so they receive
events by polling or socket instead of webhooks.

Slack has no bot token setting. A Slack surface uses the bot token stored on
the Slack connector account it is attached to, which somebody connects through
OAuth. The environment names the Slack app that OAuth runs against; an
organization can register its own app on the Slack connector's auth config
instead, and that app's signing secret is stored there too.

```dotenv
SLACK_CLIENT_ID=              # this deployment's Slack app
SLACK_CLIENT_SECRET=
SLACK_SIGNING_SECRET=         # verifies webhook events from that app
SLACK_APP_ID=                 # matches an event to that app
ENABLE_SLACK_SOCKET_MODE=false
SLACK_APP_TOKEN=              # app-level token, Socket Mode only

TELEGRAM_BOT_TOKEN=
TELEGRAM_WEBHOOK_SECRET=
ENABLE_TELEGRAM_POLLING_MODE=false

WHATSAPP_ACCESS_TOKEN=
WHATSAPP_REENGAGE_TEMPLATE=   # approved template sent once the 24h window closes
WHATSAPP_REENGAGE_TEMPLATE_LANGUAGE=en_US
MICROSOFT_BOT_APP_ID=
```

## Frontend

The frontend reads `NEXT_PUBLIC_*` variables, which are applied at runtime.
`lemma-frontend/.env.example` is the working list.

```dotenv
NEXT_PUBLIC_API_URL=https://api.example.com
NEXT_PUBLIC_SITE_URL=https://app.example.com
NEXT_PUBLIC_AUTH_URL=https://app.example.com
NEXT_PUBLIC_APPS_DOMAIN_SUFFIX=apps.example.com
```

## Container runtime selection

`LEMMA_CONTAINER_RUNTIME` selects which container CLI the local stack drives —
`docker`, `podman`, `lemma_local`, or `auto` to detect. It is read by Lemma
Desktop and `lemma-stack`, not by the backend, and it is not the same thing as
`WORKSPACE_PROVIDER`: the stack derives that from this, and the two accept
different values.

## Everything else

Settings not covered here are declared in these classes. Each field carries a
description, a default, and the validation that applies to it, which is the
authoritative answer for anything this document does not name.

| Area | Class |
| --- | --- |
| Core runtime, database, URLs, storage, models, observability | `lemma-backend/app/core/config.py` |
| Sandboxes and function runtimes | `lemma-backend/app/modules/workspace/config.py` |
| Agents | `lemma-backend/app/modules/agent/config.py` |
| Chat surfaces | `lemma-backend/app/modules/agent_surfaces/config.py` |
| Connectors | `lemma-backend/app/modules/connectors/config.py` |
| Contacts: phone region, daily lines to a contact | `lemma-backend/app/modules/contacts/config.py` |
| Datastore and document processing | `lemma-backend/app/modules/datastore/config.py` |
| Hooks: body cap and delivery rates per hook | `lemma-backend/app/modules/datastore/config_hooks.py` |
| Pod bundles | `lemma-backend/app/modules/pod_bundle/config.py` |
| Apps, icons, schedules | `app/modules/{apps,icon,schedule}/config.py` |
| Outside MCP clients | `lemma-backend/app/modules/mcp_access/config.py` |
| Decisions | `lemma-backend/app/modules/decisions/config.py` |
| Work runtime | `lemma-backend/app/core/infrastructure/work/config.py` |

Settings whose description begins with `TEST HOOK ONLY` exist for the end-to-end
suite and should never be set in a real deployment.
