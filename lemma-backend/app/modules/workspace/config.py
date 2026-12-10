"""Workspace module configuration.

Everything about provisioning and reaching a sandbox. The names are the
module's own -- `WORKSPACE_*`, plus `FUNCTION_*` for the function runtime and
`E2B_*` / `FLOO_*` for those providers' credentials.
"""

from typing import Annotated, Literal, Optional

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.core.settings_env import dotenv_path


class WorkspaceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=dotenv_path(),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Which fabric sandboxes are rented from ---------------------------
    # Docker is the default because it needs no credentials and no network.
    provider: Literal["docker", "e2b", "floo", "lemma_local"] = Field(
        default="docker",
        validation_alias=AliasChoices("WORKSPACE_PROVIDER"),
        description="Sandbox provider used by the workspace module",
    )

    # --- Images and profiles ----------------------------------------------
    workspace_image: str = Field(
        default="lemma-workspace:dev",
        validation_alias=AliasChoices("WORKSPACE_IMAGE"),
        description="Container image backing workspace sandboxes",
    )
    function_image: str = Field(
        default="lemma-function:dev",
        validation_alias=AliasChoices("FUNCTION_IMAGE"),
        description="Container image backing function runtime sandboxes",
    )
    owner_tag: str = Field(
        default="",
        description=(
            "Marks sandboxes as belonging to this stack, so a sweep here "
            "cannot reach another stack's on the same Docker daemon. Set it "
            "wherever one machine runs two stacks at once -- the e2e harness "
            "sets its own. Empty means unstamped and unscoped, which is what "
            "every container created before this label existed looks like."
        ),
    )
    runtime_bundle_dir: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_RUNTIME_BUNDLE_DIR"),
        description=(
            "Directory holding the first-party runtime bundle this backend "
            "installs into workspace sandboxes. Normally unset: the bundle "
            "ships inside the backend image at /app/runtime-bundle, so a "
            "rollback of the backend is a rollback of the bundle. In "
            "development, `make runtime-bundle` builds one and prints the "
            "export line for this setting. Unset and with no bundle in the "
            "image there is simply nothing to install, and a sandbox keeps "
            "running the copy baked into its own image — which is what every "
            "sandbox does today. Point it elsewhere only to test a bundle you "
            "built by hand: decoupling the two is how a backend and its "
            "sandboxes come to disagree about the code they are running."
        ),
    )
    host_cli_root: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_HOST_CLI_ROOT"),
        description=(
            "Desktop only: the folder holding the `lemma` CLI shipped with this "
            "backend (its `bin/lemma`), which host-execution commands on the "
            "user's Mac find first on their PATH, so they run the CLI of this "
            "release rather than whatever the user installed. Set by the host "
            "pack; unset, commands use the user's own PATH."
        ),
    )
    browser_in_linux_sandbox: bool = Field(
        default=False,
        validation_alias=AliasChoices("WORKSPACE_BROWSER_IN_LINUX_SANDBOX"),
        description=(
            "Desktop only: keep the agent's browser in the Linux sandbox VM "
            "instead of the headless Chrome the Agent Host runs on the Mac. "
            "Off by default: on a Mac whose Agent Host reports a browser, the "
            "browser tool, `web_fetch` rendering, sign-in and the live view all "
            "use the Mac's. The opt-in Linux sandbox setting turns this on."
        ),
    )
    workspace_profile_name: str = Field(
        default="workspace-python-v1",
        validation_alias=AliasChoices("WORKSPACE_PROFILE_NAME"),
        description="Immutable workspace profile name",
    )
    workspace_profile_digest: str = Field(
        # Bumped when the workspace image changes, so a sandbox built from the
        # previous one is replaced. Last moved for the GitHub CLI; deliberately
        # not for the browser work: on E2B a replacement destroys the person's
        # disk and browser profile (what #744 avoided), and the relay ships in
        # the runtime bundle anyway; the scripts arrive on the next recreate.
        default=f"sha256:{'3' * 64}",
        pattern=r"^sha256:[0-9a-f]{64}$",
        validation_alias=AliasChoices("WORKSPACE_PROFILE_DIGEST"),
        description="Immutable workspace profile digest",
    )
    function_profile_name: str = Field(
        default="function-python-v1",
        validation_alias=AliasChoices("FUNCTION_PROFILE_NAME"),
        description="Immutable function profile name",
    )
    function_profile_digest: str = Field(
        default=f"sha256:{'2' * 64}",
        pattern=r"^sha256:[0-9a-f]{64}$",
        validation_alias=AliasChoices("FUNCTION_PROFILE_DIGEST"),
        description="Immutable function profile digest",
    )

    # --- Credentials and access -------------------------------------------
    # Signs the per-container token the in-sandbox runtime accepts. Nothing can
    # be provisioned without it.
    runtime_credential_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_RUNTIME_CREDENTIAL_KEY"),
        description="At least 32 bytes; signs in-sandbox runtime credentials",
    )
    port_access_url: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_PORT_ACCESS_URL"),
        description=(
            "Public base URL for signed sandbox port access. Defaults to "
            "api_url; set when the proxy is reached on a different origin."
        ),
    )

    # --- Reclamation -------------------------------------------------------
    process_max_lifetime_seconds: int = Field(
        default=3600,
        validation_alias=AliasChoices("WORKSPACE_PROCESS_MAX_LIFETIME_SECONDS"),
        description=(
            "How long a process started by exec_command may run before the "
            "runtime terminates it. Separate from a tool call's wait window: a "
            "build is allowed to outlive the call that started it, but not to "
            "outlive the conversation and pin the sandbox forever. Generous on "
            "purpose — this is a leak guard, not a command budget."
        ),
    )
    machines_api_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("MACHINES_API_ENABLED"),
        description=(
            "Serve `/machines`. Off answers every machine route with 404, for "
            "a deployment rolling the frontend before the API."
        ),
    )
    pod_machines_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("POD_MACHINES_ENABLED"),
        description="Let pod editors create machines their pod's agents share.",
    )
    compute_billing_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("COMPUTE_BILLING_ENABLED"),
        description=(
            "Enforce compute allowances: warn at 80% and 95%, refuse new work "
            "at 100% and release running machines after a grace period. "
            "Metering is always on; this only decides whether it stops "
            "anything."
        ),
    )
    machine_preview_domain: str | None = Field(
        default=None,
        validation_alias=AliasChoices("MACHINE_PREVIEW_DOMAIN"),
        description=(
            "The domain previews are served under, as `p-<id>.<domain>` "
            "(e.g. `machines.lemma.work`). Needs wildcard DNS and a wildcard "
            "certificate pointing at the API. Unset turns previews off."
        ),
    )
    machine_preview_scheme: str = Field(
        default="https",
        validation_alias=AliasChoices("MACHINE_PREVIEW_SCHEME"),
        description="`https`, or `http` for a local stack on `*.localhost`.",
    )
    machine_preview_max_ttl_seconds: int = Field(
        default=24 * 3600,
        ge=60,
        validation_alias=AliasChoices("MACHINE_PREVIEW_MAX_TTL_SECONDS"),
        description="The longest a `link` preview may live before it stops answering.",
    )
    machine_size_migration_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("MACHINE_SIZE_MIGRATION_ENABLED"),
        description=(
            "Move default machines still at the legacy 1x2 size to the plan's "
            "default size on their next idle release, carrying their home and "
            "logins. Turn on only once login backups are live."
        ),
    )
    machine_disk_prune_fraction: float = Field(
        default=0.75,
        ge=0.1,
        le=1.0,
        validation_alias=AliasChoices("MACHINE_DISK_PRUNE_FRACTION"),
        description=(
            "Disk use at which the janitor prunes a shared machine: finished "
            "runs first, then Docker images and build cache."
        ),
    )
    machine_disk_refuse_fraction: float = Field(
        default=0.9,
        ge=0.1,
        le=1.0,
        validation_alias=AliasChoices("MACHINE_DISK_REFUSE_FRACTION"),
        description="Disk use at which a shared machine refuses new runs.",
    )
    machine_service_idle_seconds: int = Field(
        default=4 * 3600,
        ge=60,
        validation_alias=AliasChoices("MACHINE_SERVICE_IDLE_SECONDS"),
        description=(
            "How long a running service keeps its machine awake without "
            "writing any output. Past it the idle sweep may release the "
            "machine; the service starts again when the machine does."
        ),
    )
    idle_release_seconds: int = Field(
        default=900,
        validation_alias=AliasChoices("WORKSPACE_IDLE_RELEASE_SECONDS"),
        description=(
            "Release a sandbox unused for this long. Releasing stops compute "
            "and keeps the disk, so being wrong costs a slower next tool call "
            "rather than lost work. 0 disables the sweep."
        ),
    )
    sweep_interval_seconds: int = Field(
        default=300,
        ge=30,
        validation_alias=AliasChoices("WORKSPACE_SWEEP_INTERVAL_SECONDS"),
        description=(
            "How often idle release and orphan reclaim run, as a periodic work "
            "item. Orphan reclaim is what stops a container or paid sandbox "
            "outliving the row that owned it, so this is a cost control."
        ),
    )

    # --- Docker ------------------------------------------------------------
    docker_socket_path: str = Field(
        default="/var/run/docker.sock",
        validation_alias=AliasChoices("WORKSPACE_DOCKER_SOCKET_PATH"),
        description="Docker Engine unix socket used to provision sandboxes",
    )
    docker_private_network: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_DOCKER_PRIVATE_NETWORK"),
        description="Docker network to attach sandboxes to instead of publishing ports",
    )
    docker_allow_mutable_images: bool = Field(
        default=False,
        validation_alias=AliasChoices("WORKSPACE_DOCKER_ALLOW_MUTABLE_IMAGES"),
        description=(
            "Allow sandbox images pinned by tag rather than sha256 digest. "
            "Development only: a moving tag means the image that ran is not "
            "the image that was reviewed."
        ),
    )
    # Lets a sandbox reach the backend on the host: without it, provisioning
    # succeeds and fetching a function artifact or calling back fails.
    add_host_gateway: bool = Field(
        default=False,
        validation_alias=AliasChoices("WORKSPACE_ADD_HOST_GATEWAY"),
        description="Map the host gateway into sandboxes under host_alias",
    )
    host_alias: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_HOST_ALIAS"),
        description="Hostname sandboxes use to reach the host running the backend",
    )

    # --- Browser sandbox proxying -------------------------------------------
    browser_proxy_urls: Annotated[list[SecretStr], NoDecode] = Field(
        default_factory=list,
        validation_alias=AliasChoices("WORKSPACE_BROWSER_PROXY_URLS"),
        description=(
            "Comma-separated pool of proxy URLs, credentials inline where the "
            "proxy needs them (e.g. http://user:pass@residential-proxy.example:8080). "
            "One entry is chosen per sandbox by rendezvous hashing on its id, "
            "so the same sandbox keeps the same proxy across restarts, resumes "
            "and replacement -- session cookies bound to an address log a "
            "person out when it hops, and this feature exists for login walls. "
            "The choice is delivered as a file the sandbox reads at every "
            "browser start, not baked into its environment at create: emptying "
            "this pool withdraws the proxy from sandboxes that already have "
            "one, with no restart and nothing to replace. agent-browser parses "
            "out the credentials before putting the server on Chrome's command "
            "line and answers Chrome's CDP `Fetch.authRequired` with them "
            "itself, so a credentialed proxy needs nothing further here. "
            "`SecretStr`, not `str`: a proxy URL names infrastructure an "
            "operator may not want in a log line, same as any other credential "
            "in this file."
        ),
    )

    @field_validator("browser_proxy_urls", mode="before")
    @classmethod
    def _split_browser_proxy_urls(cls, value: object) -> object:
        """A comma-separated env string, or already a list -- either works.

        `BaseSettings` reads a `list[...]` field from an env var as JSON by
        default (`WORKSPACE_BROWSER_PROXY_URLS=["http://a:8080"]`), which is
        not how an operator writes any other list-shaped setting in this
        codebase (`LEMMA_OPENAI_MODEL_NAMES` and friends are comma-separated)
        -- and fails outright on a plain comma-separated value before this
        validator ever runs. `NoDecode` on the field turns that JSON decode
        off so the raw string reaches here instead; splitting by hand then
        keeps `WORKSPACE_BROWSER_PROXY_URLS=http://a:8080,http://b:8080`
        consistent with the rest of the codebase's convention.
        """
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    # --- The live browser view ----------------------------------------------
    # WebRTC is rolled out per user: team, then a pod, then a percentage, then
    # everyone. A user outside the rollout gets VNC, which every image has.
    browser_stream: Literal["vnc", "webrtc", "auto"] = Field(
        default="vnc",
        validation_alias=AliasChoices("BROWSER_STREAM"),
        description=(
            "How a user in the rollout watches their browser: `vnc` always, "
            "`webrtc` with no fallback (for testing the streamer alone), or "
            "`auto` -- WebRTC, falling back to VNC when it cannot connect in "
            "five seconds. Users outside the rollout get `vnc`."
        ),
    )
    browser_stream_users: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        validation_alias=AliasChoices("BROWSER_STREAM_USERS"),
        description="Comma-separated user ids always in the WebRTC rollout",
    )
    browser_stream_percent: int = Field(
        default=0,
        ge=0,
        le=100,
        validation_alias=AliasChoices("BROWSER_STREAM_PERCENT"),
        description=(
            "Share of other users in the WebRTC rollout, chosen by a stable "
            "hash of the user id so a person does not flip between transports"
        ),
    )
    browser_native_density: bool = Field(
        default=True,
        validation_alias=AliasChoices("BROWSER_NATIVE_DENSITY"),
        description=(
            "Stream a high-density screen at twice its pixels on machines with "
            "at least two vCPUs. Chrome at DPR 2 takes a whole vCPU on its own, "
            "so a one-vCPU machine always streams at 1x."
        ),
    )
    turn_provider: Literal["none", "cloudflare", "coturn"] = Field(
        default="none",
        validation_alias=AliasChoices("TURN_PROVIDER"),
        description=(
            "Where WebRTC media is relayed. Both the machine and the viewer "
            "are relay-only, so without a TURN provider WebRTC is off and "
            "everyone watches over VNC."
        ),
    )
    cloudflare_turn_key_id: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("CLOUDFLARE_TURN_KEY_ID"),
        description="Cloudflare Realtime TURN key id",
    )
    cloudflare_turn_api_token: Optional[SecretStr] = Field(
        default=None,
        validation_alias=AliasChoices("CLOUDFLARE_TURN_API_TOKEN"),
        description="Cloudflare Realtime TURN key's API token",
    )
    coturn_urls: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        validation_alias=AliasChoices("COTURN_URLS"),
        description=(
            "Comma-separated coturn ICE URLs. Must include a `turns:` URL on "
            "port 443: UDP can be dropped by a sandbox fabric or a corporate "
            "network, and TLS on 443 is the transport that still gets through."
        ),
    )
    coturn_secret: Optional[SecretStr] = Field(
        default=None,
        validation_alias=AliasChoices("COTURN_SECRET"),
        description="coturn's `static-auth-secret`, for REST credentials",
    )
    turn_credential_ttl_seconds: int = Field(
        default=3600,
        ge=60,
        le=86_400,
        validation_alias=AliasChoices("TURN_CREDENTIAL_TTL_SECONDS"),
        description=(
            "How long the TURN credentials minted for one connection last, on "
            "both ends. A relay may check them again when an allocation is "
            "refreshed, so this bounds how long one view can stay connected "
            "before it reconnects, which mints fresh ones; short enough that a "
            "credential copied out of a browser is soon worthless. A view "
            "reconnecting within a minute is handed the same ones again "
            "rather than minting more."
        ),
    )

    @field_validator("browser_stream_users", "coturn_urls", mode="before")
    @classmethod
    def _split_comma_lists(cls, value: object) -> object:
        """Comma-separated, like `browser_proxy_urls`, and for its reason."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    # --- E2B ---------------------------------------------------------------
    e2b_api_key: Optional[SecretStr] = Field(
        default=None,
        validation_alias=AliasChoices("E2B_API_KEY"),
        description="E2B API key",
    )
    e2b_workspace_template: str = Field(
        default="lemma-workspace",
        validation_alias=AliasChoices("E2B_WORKSPACE_TEMPLATE"),
        description="E2B template backing workspace sandboxes",
    )
    e2b_function_template: str = Field(
        default="lemma-function",
        validation_alias=AliasChoices("E2B_FUNCTION_TEMPLATE"),
        description="E2B template backing function runtime sandboxes",
    )
    e2b_workspace_template_size: str = Field(
        default="1x2048",
        pattern=r"^[1-9][0-9]*x[1-9][0-9]*$",
        validation_alias=AliasChoices("E2B_WORKSPACE_TEMPLATE_SIZE"),
        description=(
            "The size E2B_WORKSPACE_TEMPLATE was built at, keyed like "
            "E2B_WORKSPACE_SIZE_TEMPLATES. A plan selling this size is served "
            "from it with no template of its own. The default is what "
            "`build_templates.py` builds when E2B_WORKSPACE_CPU_COUNT and "
            "E2B_WORKSPACE_MEMORY_MB are unset."
        ),
    )
    e2b_workspace_size_templates: dict[str, str] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("E2B_WORKSPACE_SIZE_TEMPLATES"),
        description=(
            "Workspace templates by size, as JSON keyed `{cpu}x{memory_mb}`, "
            'e.g. {"2x4096": "lemma-workspace-2x4"}. E2B fixes CPU and '
            "memory when a template is built, so a deployment whose plans sell "
            "sizes builds one template per size and names them here. A size "
            "with no entry is served from E2B_WORKSPACE_TEMPLATE."
        ),
    )
    e2b_docker_template: str = Field(
        default="lemma-workspace-docker",
        validation_alias=AliasChoices("E2B_DOCKER_TEMPLATE"),
        description=(
            "E2B template backing `workspace-docker` machines: the workspace "
            "with dockerd, compose and buildx. Pod machines that run a stack "
            "are built from it."
        ),
    )
    e2b_docker_size_templates: dict[str, str] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("E2B_DOCKER_SIZE_TEMPLATES"),
        description=(
            "`workspace-docker` templates by size, as JSON keyed "
            '`{cpu}x{memory_mb}`, e.g. {"8x16384": "lemma-workspace-docker-8x16"}. '
            "A size with no entry is served from E2B_DOCKER_TEMPLATE."
        ),
    )
    e2b_domain: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("E2B_DOMAIN"),
        description="E2B API domain override",
    )
    e2b_metadata_namespace: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("E2B_METADATA_NAMESPACE"),
        description=(
            "Namespace for every metadata key the E2B provider writes and "
            "queries. A provider is blind to sandboxes labelled by another "
            "namespace, which is what makes it safe to point one deployment at "
            "an account that also holds another's workspaces.\n\n"
            "This is a safety boundary, not a preference, and it deliberately "
            "has no shared default. The orphan sweep destroys any provider "
            "object it can identify as ours but cannot find a sandbox row for, "
            "and another deployment's sandboxes have no row here -- so sharing "
            "this value across deployments means each one deletes the other's "
            "live workspaces. It did: dev and prod held separate API keys for "
            "one E2B team, both fell back to the same default, and each "
            "destroyed the other's sandboxes every five minutes.\n\n"
            "Unset, it is derived from ENVIRONMENT by "
            "``provider_factory.resolve_metadata_namespace``, which refuses to "
            "derive one for `local` or `testing` because every developer and "
            "every CI run would share it."
        ),
    )

    # --- Floo --------------------------------------------------------------
    # Remote sandboxes beside E2B, for deployments with no Docker socket.
    floo_api_key: Optional[SecretStr] = Field(
        default=None,
        validation_alias=AliasChoices("FLOO_API_KEY", "FLOO_KEY"),
        description="Floo API key",
    )
    floo_org_id: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("FLOO_ORG_ID"),
        description="Floo org a person's API key acts in; an org key needs none",
    )
    floo_app_name: str = Field(
        default="lemma",
        validation_alias=AliasChoices("FLOO_APP_NAME"),
        description=(
            "Floo app this deployment's sandboxes are created under. This is "
            "the orphan sweep's boundary, as E2B_METADATA_NAMESPACE is there: "
            "give every deployment sharing one Floo org its own app name, or "
            "each will reap the other's sandboxes as orphans."
        ),
    )
    floo_workspace_image: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("FLOO_WORKSPACE_IMAGE"),
        description=(
            "Registry image backing workspace sandboxes on Floo, e.g. "
            "ghcr.io/lemma-work/lemma-workspace@sha256:... Unset, "
            "WORKSPACE_IMAGE is used when it names a registry image."
        ),
    )
    floo_function_image: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("FLOO_FUNCTION_IMAGE"),
        description=(
            "Registry image backing function runtime sandboxes on Floo. "
            "Unset, FUNCTION_IMAGE is used when it names a registry image."
        ),
    )

    # --- Lemma Desktop's native bridge into its VZ/WSL guest ---------------
    # Written by lemma-stack/config/render.py and locald's native host pack.
    local_runtime_cli: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_LOCAL_RUNTIME_CLI"),
        description="Executable bridging to the Lemma Desktop guest runtime",
    )
    local_tunnel_socket: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_LOCAL_TUNNEL_SOCKET"),
        description=(
            "Unix socket reaching the Lemma Desktop guest's sandbox ports over "
            "vsock. When set, connections to the addresses the guest reports "
            "for its sandboxes go through it instead of the network, which "
            "macOS gates behind a Local Network permission."
        ),
    )
    local_vm_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("WORKSPACE_LOCAL_VM_ENABLED"),
        description=(
            "False when Lemma Desktop runs without its VM (the Linux sandbox "
            "off): lemma_local lists nothing and refuses to create sandboxes, "
            "saying how to turn it on."
        ),
    )
    local_callback_required: bool = Field(
        default=False,
        validation_alias=AliasChoices("WORKSPACE_LOCAL_CALLBACK_REQUIRED"),
        description="Require the guest to reach the backend before reporting ready",
    )
    local_callback_url: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WORKSPACE_LOCAL_CALLBACK_URL"),
        description="URL the guest calls back on",
    )

    # --- Functions on this Mac (docs/architecture/desktop-host-functions.md);
    # set by locald, read via `services/function_runtime_target.py`.
    #: `auto`: `host` on Desktop on macOS, else `sandbox`.
    function_runtime_target: Literal["auto", "host", "sandbox"] = Field(
        "auto", validation_alias=AliasChoices("FUNCTION_RUNTIME_TARGET")
    )
    #: The host pack's CPython; unset, this backend's interpreter.
    host_function_python: Optional[str] = Field(
        None, validation_alias=AliasChoices("WORKSPACE_HOST_FUNCTION_PYTHON")
    )
    #: The pack's `function-runtime/`; unset, this backend's source.
    host_function_runtime_path: Optional[str] = Field(
        None, validation_alias=AliasChoices("WORKSPACE_HOST_FUNCTION_RUNTIME_PATH")
    )
    #: Parent of each pod's folder, its only writable place.
    host_function_root: Optional[str] = Field(
        None, validation_alias=AliasChoices("WORKSPACE_HOST_FUNCTION_ROOT")
    )
    #: `none` runs unconfined: for tests where Seatbelt is absent.
    host_function_confinement: Literal["seatbelt", "none"] = Field(
        "seatbelt", validation_alias=AliasChoices("WORKSPACE_HOST_FUNCTION_CONFINEMENT")
    )

    # Moved from `app/core/config.py`: the callback URLs the sandbox uses to
    # reach back into the platform, read only by this module.
    workspace_callback_api_url: Optional[str] = Field(
        default=None,
        description=(
            "URL workspace sandboxes use to reach this API (e.g. http://backend:8000 "
            "when sandboxes share a container network). No hostname inference "
            "or rewriting is performed when absent."
        ),
    )
    workspace_callback_auth_url: Optional[str] = Field(
        default=None,
        description=(
            "Explicit auth frontend URL reachable from workspace sandboxes; "
            "no hostname rewriting is performed when absent."
        ),
    )
    workspace_callback_frontend_url: Optional[str] = Field(
        default=None,
        description=(
            "Explicit frontend origin reachable from workspace sandboxes; "
            "no hostname rewriting is performed when absent."
        ),
    )
    desktop_agent_host_config_path: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("DESKTOP_AGENT_HOST_CONFIG_PATH"),
        description=(
            "Lemma Desktop only, set by locald: the config file of the Agent "
            "Host running on this same Mac. The host ids of its pairings are "
            "what tell that host apart from any other host paired to this "
            "backend, and only a user it is paired to is given the loopback "
            "relay. Unset means no sandbox gets the relay."
        ),
    )


workspace_settings = WorkspaceSettings()
