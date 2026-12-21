# syntax=docker/dockerfile:1

# Stage 1: Build stage with uv
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim AS builder

# Set working directory
WORKDIR /app

# Enable bytecode compilation for faster startup
ENV UV_COMPILE_BYTECODE=1
# Use copy mode to avoid hardlink warnings across filesystems
ENV UV_LINK_MODE=copy

# Install git for git dependencies
RUN apt-get update && apt-get install -y git

# Build from the monorepo root:
#   docker build -f lemma-backend/Dockerfile .

# Copy dependency files first for better layer caching
COPY lemma-backend/pyproject.toml lemma-backend/uv.lock ./

# Copy local path dependencies and repo-native skills.
COPY lemma-pod-bundle /lemma-pod-bundle
COPY lemma-skills ./lemma-skills

# Install dependencies into /app/.venv. The local extra ships MarkItDown in the
# backend image for the managed all-in-one composition. gcp-kms is the Cloud KMS
# client: without it an image configured with SECRET_KEY_PROVIDER=gcp_kms cannot
# start, and the extra was optional only so a pip install stays lean.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --extra local --extra gcp-kms

# The vocabulary behind the token counter (`cl100k_base`, named in
# `history_tokens` and `core/embeddings/token_counter`), fetched once here.
# Otherwise every new container downloads it the first time anything counts
# tokens, which for a worker is in the middle of an agent turn. `tiktoken` reads
# `TIKTOKEN_CACHE_DIR` and checks the file's hash before using it; the runtime
# stage sets the same path.
ENV TIKTOKEN_CACHE_DIR=/app/.tiktoken-cache
RUN .venv/bin/python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

# Copy backend application code
COPY lemma-backend/ ./

# Sync the project itself, and fail the build if the KMS client did not land.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra local --extra gcp-kms && \
    .venv/bin/python -c "import google.cloud.kms, google.api_core.retry"

# The first-party Python this backend installs into its workspace sandboxes:
# the CLI, the SDK, the skills and the browser relay, built from the same source
# tree as the backend itself.
#
# That coupling is the whole point. On E2B the sandbox is the disk, so a sandbox
# cannot be replaced to give it newer code -- it is sent the code instead, and
# what it is sent has to be what this server expects to talk to. Shipping the
# bundle *inside this image* makes that a property of the build rather than
# something an operator has to remember: a deploy moves both together, and a
# rollback rolls both back. Publishing it separately would reintroduce exactly
# the two-artifact promotion this change exists to remove.
#
# Built from `/` rather than the repository's own shape: `lemma-cli/setup.py`
# vendors `../lemma-skills` and `../lemma-pod-bundle` at build time, so the
# first-party projects have to sit beside each other.
COPY lemma-python /lemma-python
COPY lemma-cli /lemma-cli
COPY lemma-skills /lemma-skills
RUN --mount=type=cache,target=/root/.cache/uv \
    python scripts/build_runtime_bundle.py \
        --out-dir /runtime-bundle \
        --repo-root / \
        --backend-root /app

# Stage 2: Runtime stage
FROM python:3.14-slim-bookworm

# Take the base image's security updates. `python:3.14-slim-bookworm` is
# rebuilt on its own schedule, so a Debian advisory published between rebuilds
# lands in this image and fails the vulnerability scan on a PR that did not
# touch it -- which is how three pcre2 CVEs (CVE-2026-86145, -89157, -89161,
# all fixed in 10.42-1+deb12u1) arrived here.
#
# `upgrade`, not a pinned version: pinning means editing this line for every
# future advisory, and the pin is stale the moment it is written. The base
# already lists `bookworm-security` in its deb822 sources, so nothing is added
# here -- writing a legacy `.list` beside those conflicts on `Signed-By` and
# fails the build.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends libjemalloc2 \
    && ln -s "$(find /usr/lib -name libjemalloc.so.2 | head -1)" /usr/local/lib/libjemalloc.so.2 \
    && test -e /usr/local/lib/libjemalloc.so.2 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Function dependency resolution happens before a revision becomes READY. The
# runtime image keeps the same pinned uv binary as the build stage; invocation
# sandboxes never contain a package manager.
COPY --from=builder /usr/local/bin/uv /usr/local/bin/uv

# Remove the base image's pip. Function dependency resolution goes through
# `uv pip`, which is uv's own implementation and needs nothing here; the system
# pip exists only because python:slim ships it. Its *vendored* msgpack and
# setuptools are the only HIGH findings left in this image, and no dependency
# of ours can move them -- they are pip's, not the application's.
RUN rm -rf /usr/local/lib/python3.14/site-packages/pip \
           /usr/local/lib/python3.14/site-packages/pip-*.dist-info \
           /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.14

# Create non-root user for security
# -d /home/appuser: explicitly set home directory
# -m: create the home directory
RUN groupadd -r appuser && useradd -r -g appuser -d /home/appuser -m appuser

# Create cache directory for composio with proper permissions
RUN mkdir -p /app/.composio && chown -R appuser:appuser /app/.composio

# Copy virtual environment from builder
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv
# The tokenizer vocabulary fetched in the builder; `TIKTOKEN_CACHE_DIR` below.
COPY --from=builder --chown=appuser:appuser /app/.tiktoken-cache /app/.tiktoken-cache
# uv installs monorepo path dependencies as editable links, so the linked
# source has to survive into the runtime image or importing lemma_pod_bundle
# fails once the builder stage is discarded. `sandbox_runtime` needs no such
# line: it lives inside lemma-backend/, which is copied wholesale below.
COPY --from=builder --chown=appuser:appuser /lemma-pod-bundle /lemma-pod-bundle
# Copy skills from the builder stage explicitly instead of relying on the blanket repo copy.
COPY --from=builder --chown=appuser:appuser /app/lemma-skills /app/lemma-skills

# Copy backend application code
COPY --chown=appuser:appuser lemma-backend/ ./

# The copy above is wholesale, so the image also received 616 test modules plus
# the load-test harness, docs, manifests and sandbox image definitions. Nothing
# in the container runs any of them -- CI runs the suite from a checkout, and the
# compose files use `uvicorn app.app:app` and `python -m app.worker`. They cost
# image size, they widen what an attacker who lands a shell can read, and until
# this line they were also being byte-compiled below, which put the startup cost
# of 616 files nobody imports onto the step meant to reduce startup cost.
#
# `migrations/` and `scripts/` stay: alembic runs inside the container, and the
# operational scripts are meant to be reachable there.
RUN rm -rf /app/load_tests /app/docs /app/sandbox-images /app/manifests \
    && find /app/app /app/sandbox_runtime -type d -name tests -prune -exec rm -rf {} + \
    && rm -rf /app/app/modules/test_support /app/app/core/test_utils.py /app/conftest.py

# Precompile the application's own bytecode.
#
# `UV_COMPILE_BYTECODE=1` in the builder stage does this for dependencies, which
# is why site-packages ships .pyc — openai alone has 1,497 of them. The
# application's own 1,157 modules were copied in as source and never compiled,
# so every process start parsed and compiled all of them, and
# `PYTHONDONTWRITEBYTECODE=1` below then threw the result away. Measured at 3.2s
# per start inside a warm container, and the api's cold start spends 38.2s of
# its 52s before it logs a line at all.
#
# That cost was paid by every replica, on every deploy, every restart and every
# scale-up. `PYTHONDONTWRITEBYTECODE` only stops Python *writing* a cache; it
# still reads one that is already there, so the flag can stay.
#
# `unchecked-hash` because the image is immutable: Python trusts the .pyc
# without stat-ing its source, which saves a syscall per module and, more
# importantly, cannot be invalidated by whatever mtime the COPY layer left
# behind.
RUN python -m compileall -q --invalidation-mode unchecked-hash \
        /app/app /app/sandbox_runtime \
    && chown -R appuser:appuser /app/app /app/sandbox_runtime

# What the backend installs into a workspace sandbox, built in the stage above
# from this image's own sources. Absent, `runtime_bundle()` returns None and
# sandboxes simply keep the copy baked into their own image -- which is what
# every sandbox ran before this existed, so a broken build here degrades rather
# than breaks.
COPY --from=builder --chown=appuser:appuser /runtime-bundle /app/runtime-bundle

# Browser SDK bundle served at /public/sdk/lemma-client.js for no-build apps.
# settings.resolve_browser_sdk_path() looks here first in the container.
COPY --chown=appuser:appuser lemma-typescript/public/lemma-client.js /app/browser-sdk/lemma-client.js
# Opt-in web components bundle served at /public/sdk/lemma-ui.js (<lemma-agent-task>
# / <lemma-agent-thread>). settings.resolve_browser_ui_path() looks here first.
COPY --chown=appuser:appuser lemma-typescript/public/lemma-ui.js /app/browser-sdk/lemma-ui.js
# The private-app sign-in page's script, inlined into that page so it loads
# none of the SDK. settings.resolve_app_access_script_path() looks here first.
COPY --chown=appuser:appuser lemma-typescript/public/lemma-app-access.js /app/browser-sdk/lemma-app-access.js

# Set environment variables
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    COMPOSIO_CACHE_DIR=/app/.composio \
    TIKTOKEN_CACHE_DIR=/app/.tiktoken-cache \
    HOME=/home/appuser

# jemalloc instead of glibc malloc. glibc gives each thread its own arena and
# rarely returns a fragmented one to the OS, so every transient spike (a large
# bulk write, a document parse in the thread pool) became a permanent new RSS
# floor -- the step pattern the API and worker pods showed for weeks. jemalloc
# returns dirty pages on a timer. memory_sampler logs at startup whether the
# preload took, since a missing library fails silently.
ENV LD_PRELOAD=/usr/local/lib/libjemalloc.so.2 \
    MALLOC_CONF=background_thread:true,dirty_decay_ms:5000,muzzy_decay_ms:5000,narenas:4

# The source commit this image was built from.
#
# `ENVIRONMENT=production` refuses to start without a valid one
# (`app/core/log/log.py::validate_release_identity`), and it is a property of
# the image rather than of the deployment that runs it — a self-hosted compose
# stack pulling a published image has no way to know the SHA otherwise, and was
# forced to run as `development` to boot at all. Every log line and the
# OpenTelemetry Resource carry it as `service.version` / `release.sha`.
#
# Deliberately the last layer that changes: it takes a different value on every
# commit, so anything below it would be rebuilt every time.
ARG LEMMA_RELEASE_SHA=""
ENV LEMMA_RELEASE_SHA=${LEMMA_RELEASE_SHA}

# Switch to non-root user
USER appuser

# Expose application port
EXPOSE 8000
# Run the application
# The largest websocket message read (app/core/server_limits.py): passed below,
# and set for any command that runs uvicorn from this image without it.
ENV UVICORN_WS_MAX_SIZE=1048576
# permessage-deflate off (server_limits.WS_PER_MESSAGE_DEFLATE), likewise.
ENV UVICORN_WS_PER_MESSAGE_DEFLATE=false
CMD ["uvicorn", "app.app:app", "--host", "0.0.0.0", "--port", "8000", "--ws-max-size", "1048576", "--ws-per-message-deflate", "false", "--no-access-log"]
