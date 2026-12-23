"""Every module boot hook is named here, with why it is allowed on the boot path.

A lifespan hook runs before a process serves anything, on every replica, on
every restart. One that walks the data -- a backfill over every pod schema, a
repair over every row -- is cheap on the day it is written and grows with every
pod created afterwards, until it is the slowest thing the process does and
nothing says so. That is how a grant backfill came to own most of API startup.

Adding a hook means adding a line below, and the line has to say why the hook
does not scale with data. A backfill does not belong here at all: it belongs in
a migration, or in a worker job. See the boot-hook note in AGENTS.md.
"""

from __future__ import annotations

from app.core.registry.contract import LemmaModule
from app.core.registry.installed import OSS_MODULES

#: ``<process>:<module>.<hook>`` -> why it may run at boot.
ALLOWED_BOOT_HOOKS: dict[str, str] = {
    "api:identity._close_user_cache": "shutdown only; closes Redis clients",
    "api:datastore._preload_local_embeddings": (
        "loads one embedding model (or starts it in the background); "
        "independent of stored data"
    ),
    "api:datastore._row_role": (
        "looks up one database role, and creates it where the login skips row "
        "policies; the same one statement however many pods there are"
    ),
    "api:agent._report_system_model_pricing": (
        "compares the static model catalog with the static price table"
    ),
    "api:agent._drain_agent_host_links": "shutdown only; drains live links",
    "api:function._close_runtime_http_clients": "shutdown only; closes HTTP clients",
    "api:agent_surfaces._webhook_security_lifespan": (
        "logs webhook security settings; releases the stranger-window client on shutdown"
    ),
    "api:agent_surfaces._telegram_manager_webhook_lifespan": (
        "starts one background registration task; does not await it"
    ),
    "api:workspace._close_workspace_clients": "shutdown only; closes sandbox clients",
    "worker:identity._configure_supertokens": "in-process SDK configuration",
    "worker:datastore._close_datastore_engine": "shutdown only; disposes the engine",
    "worker:datastore._preload_local_embeddings": (
        "loads one embedding model (or starts it in the background); "
        "independent of stored data"
    ),
    "worker:datastore._row_role": (
        "looks up one database role, and creates it where the login skips row "
        "policies; the same one statement however many pods there are"
    ),
    "worker:datastore._change_handoff": (
        "starts the change-handoff loop and its LISTEN connection; reads nothing"
    ),
    "worker:schedule._reconcile_failure_breakers": (
        "reads only schedules already past the failure threshold, which the "
        "breaker keeps near empty"
    ),
    "worker:agent._report_system_model_pricing": (
        "compares the static model catalog with the static price table"
    ),
    "worker:agent._warm_turn_imports": (
        "imports a fixed list of modules and starts the tokenizer build in the "
        "background; reads no stored data"
    ),
    "worker:function._close_runtime_http_clients": (
        "shutdown only; closes HTTP clients"
    ),
}


def _hook_name(hook: object) -> str:
    return getattr(hook, "__name__", type(hook).__name__)


def registered_boot_hooks(modules: tuple[LemmaModule, ...]) -> set[str]:
    hooks: set[str] = set()
    for module in modules:
        hooks.update(f"api:{module.name}.{_hook_name(h)}" for h in module.api_lifespans)
        hooks.update(
            f"worker:{module.name}.{_hook_name(h)}" for h in module.worker_lifespans
        )
    return hooks


def test_every_boot_hook_is_allowlisted_with_a_reason() -> None:
    unlisted = registered_boot_hooks(OSS_MODULES) - ALLOWED_BOOT_HOOKS.keys()
    assert not unlisted, (
        f"boot hooks without an entry in ALLOWED_BOOT_HOOKS: {sorted(unlisted)}. "
        "A boot hook must not scale with data -- backfills go in a migration or "
        "a worker job. If it genuinely does not, add it with the reason."
    )


def test_the_allowlist_names_only_hooks_that_exist() -> None:
    """A stale entry is a free pass waiting for the next hook of that name."""
    stale = ALLOWED_BOOT_HOOKS.keys() - registered_boot_hooks(OSS_MODULES)
    assert not stale, f"remove these from ALLOWED_BOOT_HOOKS: {sorted(stale)}"


def test_every_reason_says_something() -> None:
    assert all(reason.strip() for reason in ALLOWED_BOOT_HOOKS.values())
