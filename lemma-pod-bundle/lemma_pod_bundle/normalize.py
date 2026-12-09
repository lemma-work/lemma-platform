"""Per-resource payload normalization and validation for pod bundles."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

from .apply_fields import (
    GRANT_HOLDER_DIRS,
    MACHINE_APPLY_FIELDS,
    SCHEDULE_BUNDLE_FIELDS,
    BundleConnector,
    names_an_account,
    read_bundle_connector,
    surface_without_outsider_access,
    without_time_schedule_filter,
)
from .diff import _is_system_table_column
from .layout import (
    FORMAT_VERSION,
    ROW_OWNER_COLUMN,
    _parse_function_headers,
    load_resource_payload,
)


@dataclass
class BundleValidationIssue:
    path: str
    message: str


def _strip_keys(payload: dict[str, Any], keys: set[str]) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key not in keys}


def _normalize_resource_permissions_payload(payload: dict[str, Any]) -> dict[str, Any]:
    grants = payload.get("grants", [])
    if not isinstance(grants, list):
        raise ValueError("Embedded permissions must be an object with a grants list.")
    if any(
        not isinstance(grant, dict) or "resource_name" not in grant for grant in grants
    ):
        raise ValueError("Permission grants must reference resources by resource_name.")
    return {"grants": grants}


def _split_resource_permissions_payload(
    payload: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    resource_payload = dict(payload)
    raw_permissions = resource_payload.pop("permissions", None)
    if raw_permissions is None:
        return resource_payload, None
    if not isinstance(raw_permissions, dict):
        raise ValueError("Embedded permissions must be an object with a grants list.")
    return resource_payload, _normalize_resource_permissions_payload(raw_permissions)


def _attach_permissions_payload(
    payload: dict[str, Any],
    permissions: dict[str, Any],
) -> dict[str, Any]:
    return {
        **payload,
        "permissions": _normalize_resource_permissions_payload(permissions),
    }


# Fields an agent bundle declares wholesale: a bundle that omits them means "no
# schema" / "no machine of its own". On update we send an explicit null so a
# stale value on the existing agent is cleared rather than silently retained
# (the backend leaves omitted fields untouched). agent_runtime is deliberately
# NOT in this set — templates strip it to preserve the target's pinned runtime.
_AGENT_CLEARABLE_SCHEMA_FIELDS = ("output_schema", "input_schema", "machine")


def _normalize_pod_payload(
    pod: dict[str, Any], *, format_version: int = FORMAT_VERSION
) -> dict[str, Any]:
    """``pod.json``. An exporter passes ``bundle_format_version`` of what it
    wrote, so a bundle with no connectors stays readable by a reader of 3.

    What the pod owns travels as ``outcome``, in a template's shape, only when
    it owns something. A reader that does not know the key skips it, as it
    skips ``lemma``: it adds nothing a reader of 3 would misread, so it does
    not move the format."""
    payload = {
        "format_version": format_version,
        "name": pod.get("name"),
        "description": pod.get("description"),
        "icon_url": pod.get("icon_url"),
    }
    config = pod.get("config")
    owned = config.get("outcome") if isinstance(config, dict) else None
    if (outcome := _outcome_payload(owned)) is not None:
        payload["outcome"] = outcome
    # The app the pod opens on, by name: one of the bundle's own `apps/<name>`.
    # Skipped by a reader that does not know it, like `outcome`.
    home = config.get("home_app") if isinstance(config, dict) else None
    if isinstance(home, str) and home.strip():
        payload["home_app"] = home.strip()
    return payload


#: What a pod owns, as ``pod.json -> outcome`` carries it: the keys a shipped
#: template writes. ``since`` and the tables its measure was checked against
#: belong to the pod that took it on, and are set again by the one importing it.
OUTCOME_KEYS = ("sentence", "kind", "target", "unit", "due", "measure")


def _outcome_payload(outcome: object) -> dict[str, Any] | None:
    """The ``outcome`` block for a pod that owns something, else ``None``."""
    if not isinstance(outcome, dict) or not outcome.get("sentence"):
        return None
    block: dict[str, Any] = {}
    for key in OUTCOME_KEYS:
        value = outcome.get(key)
        if value is None:
            continue
        # A client's typed response may hand back a date or an enum member.
        if hasattr(value, "isoformat"):
            value = value.isoformat()
        block[key] = getattr(value, "value", value)
    return block


# Audit/ownership columns dropped from seeded rows: the backend manages the
# timestamps, and a source-pod user_id would orphan ownership in the target pod
# (bulk-create assigns rows to the importer). The primary key is kept so any
# foreign-key references between seeded tables still resolve.
_SEED_STRIP_COLUMNS = frozenset({"created_at", "updated_at", ROW_OWNER_COLUMN})


def seed_strip_columns(columns: list[dict[str, Any]] | None) -> frozenset[str]:
    """The keys dropped from a table's seeded rows.

    ``_SEED_STRIP_COLUMNS``, less a ``user_id`` the table declares as its own
    column (a table without row-level security): that one is data, and
    dropping it lost the value on every export.
    """
    own = {
        str(column.get("name"))
        for column in columns or []
        if isinstance(column, dict) and not column.get("system")
    }
    return _SEED_STRIP_COLUMNS - own


def _normalize_table_payload(table: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "name": table.get("name"),
        "columns": table.get("columns") or [],
        "config": table.get("config"),
        "enable_rls": table.get("enable_rls", True),
        "primary_key_column": table.get("primary_key_column", "id"),
        "visibility": table.get("visibility"),
    }
    # Written only when set, so a bundle of ordinary tables reads as before.
    # Without them a contact-owned table came back from export as a plain one,
    # and its `contact_id` looked like a column the bundle had dropped.
    if table.get("contact_owned"):
        payload["contact_owned"] = True
        payload["contact_columns"] = list(table.get("contact_columns") or [])
    return {key: value for key, value in payload.items() if value is not None}


def _sanitize_table_payload_for_import(payload: dict[str, Any]) -> dict[str, Any]:
    sanitized = dict(payload)
    enable_rls = bool(payload.get("enable_rls", True))
    sanitized["columns"] = [
        column
        for column in payload.get("columns") or []
        if not _is_system_table_column(column, enable_rls=enable_rls)
    ]
    return sanitized


#: What each reserved column is for, and a name to use instead. The wording
#: matches the backend's table create (``datastore.domain.reserved_columns``),
#: so a bundle is refused at plan time with the sentence the create would give.
_RESERVED_FOR = {
    "created_at": ("the time a row was created", "source_created_at"),
    "updated_at": ("the time a row last changed", "source_updated_at"),
    ROW_OWNER_COLUMN: (
        "the row owner on tables with row-level security",
        "member_user_id",
    ),
}


def _declared_reserved_columns(payload: dict[str, Any]) -> list[str]:
    """System-managed column names the user declared explicitly in a table payload.

    Mirrors the backend rule (``materialize_table_columns``): ``created_at`` and
    ``updated_at`` are always reserved, while ``user_id`` is reserved only when RLS
    is enabled -- on a table without RLS it is an ordinary column, kept. Columns
    the backend itself emitted (marked ``system: true``, as in an exported
    bundle) are excluded so export -> import round-trips cleanly — those are
    stripped silently by ``_sanitize_table_payload_for_import``. What's left is a
    genuine author mistake the backend would reject, so we surface it instead of
    silently dropping the column.
    """
    enable_rls = bool(payload.get("enable_rls", True))
    declared: list[str] = []
    for column in payload.get("columns") or []:
        if bool(column.get("system")):
            continue
        name = str(column.get("name") or "")
        if (
            _is_system_table_column({"name": name}, enable_rls=enable_rls)
            and name not in declared
        ):
            declared.append(name)
    return declared


def reserved_column_message(table_name: str, column_name: str) -> str:
    purpose, instead = _RESERVED_FOR[column_name]
    return (
        f"Column '{column_name}' on table '{table_name}' is reserved for "
        f"{purpose}; rename it, e.g. '{instead}'."
    )


def reserved_column_refusal(table_name: str, payload: dict[str, Any]) -> str | None:
    """Why a table's manifest cannot be imported as written, or ``None``.

    A declared column with a reserved name is refused rather than dropped:
    dropped, the table was made without it, and every write naming it failed
    later with an error that pointed nowhere near the manifest.
    """
    clashes = sorted(_declared_reserved_columns(payload))
    if not clashes:
        return None
    return " ".join(reserved_column_message(table_name, name) for name in clashes)


# Server-owned fields on a function response that the create/update request does
# not accept. They must be stripped on BOTH sides: on export so a fresh bundle is
# clean, and again on import so a bundle written by an older exporter (which left
# them in) still applies. `revision_hash` is the one that used to slip through —
# the request model dropped it silently, which is exactly the class of quiet loss
# the importer now refuses.
_FUNCTION_SERVER_FIELDS = frozenset(
    {
        "id",
        "pod_id",
        "user_id",
        "created_at",
        "updated_at",
        "status",
        "code_path",
        "revision_hash",
        "input_schema",
        "output_schema",
        "config_schema",
        "allowed_actions",
    }
)


#: Whether contacts -- people outside the pod -- may start a function. It is a
#: definition field the API returns but neither function request takes: it is
#: set by its own call, by an editor who checked what strangers may reach. So a
#: bundle says it (``true`` only) and an importer reports it, never applies it.
CONTACTS_INVOKE_FIELD = "contacts_invoke"


def _normalize_function_payload(function: dict[str, Any]) -> dict[str, Any]:
    payload = _strip_keys(function, set(_FUNCTION_SERVER_FIELDS))
    # Written only when a function is kept from the assistant, so a bundle of
    # ordinary functions reads as before.
    if payload.get("assistant_invoke", True) is not False:
        payload.pop("assistant_invoke", None)
    # Written only when it is open, for the same reason. Exported as `false`
    # on every function, it was refused on import as a field the API has not.
    if payload.get(CONTACTS_INVOKE_FIELD) is not True:
        payload.pop(CONTACTS_INVOKE_FIELD, None)
    return payload


def _sanitize_function_payload_for_import(payload: dict[str, Any]) -> dict[str, Any]:
    return _strip_keys(payload, set(_FUNCTION_SERVER_FIELDS) | {CONTACTS_INVOKE_FIELD})


def functions_open_to_contacts(bundle_root: Path) -> list[str]:
    """One note per bundled function that was open to contacts where it came
    from, saying it is not open here and how to open it.

    Both importers say this, in these words, rather than opening it: letting
    strangers start a function is a pod's own decision, made by an editor who
    can see what the function reaches, not something a bundle decides.
    """
    notes: list[str] = []
    functions_root = bundle_root / "functions"
    if not functions_root.is_dir():
        return notes
    for resource_dir in sorted(p for p in functions_root.iterdir() if p.is_dir()):
        manifest = resource_dir / f"{resource_dir.name}.json"
        if not manifest.is_file():
            continue
        try:
            payload = load_resource_payload(
                resource_dir, resource_dir.name, resource_type="functions"
            )
        except ValueError, OSError:
            continue  # unreadable manifests are reported by validation
        if payload.get(CONTACTS_INVOKE_FIELD) is True:
            notes.append(
                f"Function '{resource_dir.name}' was open to contacts where it "
                "came from; it is not open here. Open it once you have checked "
                "what it reaches: `PUT /pods/{pod}/functions/"
                f'{resource_dir.name}/contacts` with {{"contacts_invoke": true}} '
                "(SDK `functions.set_contacts_invoke`)."
            )
    return notes


def surfaces_open_to_outsiders(bundle_root: Path) -> list[str]:
    """The notes ``surface_without_outsider_access`` gives for each bundled
    surface: what either importer will leave closed, said before it runs."""
    notes: list[str] = []
    surfaces_root = bundle_root / "surfaces"
    if not surfaces_root.is_dir():
        return notes
    for resource_dir in sorted(p for p in surfaces_root.iterdir() if p.is_dir()):
        if not (resource_dir / f"{resource_dir.name}.json").is_file():
            continue
        try:
            payload = load_resource_payload(
                resource_dir, resource_dir.name, resource_type="surfaces"
            )
        except ValueError, OSError:
            continue  # unreadable manifests are reported by validation
        name = str(payload.get("name") or resource_dir.name)
        notes += surface_without_outsider_access(payload, name)[1]
    return notes


def outsider_access_notes(bundle_root: Path) -> list[str]:
    """Everything an import leaves closed that was open to outsiders where it
    came from -- functions contacts could start, surfaces that answered them
    or wrote first -- as both importers say it before they run."""
    return functions_open_to_contacts(bundle_root) + surfaces_open_to_outsiders(
        bundle_root
    )


# Server-owned fields on an agent, stripped on BOTH sides for the reason
# _FUNCTION_SERVER_FIELDS spells out: on export so a fresh bundle is clean, and
# again on import so a bundle an older exporter wrote still applies.
#
# `kind` is the one that used to slip through, and it broke every bundle with an
# agent in it: export wrote the field, import refused it by name --
# "Unrecognized field(s) on agent" -- so a bundle this code produced could not be
# imported by it. It is not an authoring field. `kind` says which agents the pod
# came with, and neither `CreateAgentRequest` nor `UpdateAgentRequest` has
# anywhere to put it: an agent's kind is the receiving pod's to assign, exactly
# like the `user_id` and `pod_id` stripped alongside it. A bundle cannot carry a
# pod's own assistant at all (see `pod_bundle.domain.exportable`), so every agent
# a bundle does carry is a USER one and the field says nothing either way.
_AGENT_SERVER_FIELDS = frozenset(
    {
        "id",
        "pod_id",
        "user_id",
        "kind",
        "created_at",
        "updated_at",
        "allowed_actions",
    }
)


def _sanitize_agent_payload_for_import(payload: dict[str, Any]) -> dict[str, Any]:
    return _strip_keys(payload, set(_AGENT_SERVER_FIELDS))


def portable_machine_ref(ref: str | None, pod_id: str | None) -> str | None:
    """An agent's machine ref as it should read in another pod.

    ``pod:<this pod>/<name>`` becomes ``pod:<name>``: the importing pod's
    machine of that name, which the same bundle carries. Any other ref -- a
    person's own machine, another pod's -- is left as written.
    """
    if not ref or not pod_id:
        return ref
    for separator in ("/", ":"):
        prefix = f"pod:{pod_id}{separator}"
        if ref.startswith(prefix):
            return f"pod:{ref[len(prefix) :]}"
    return ref


def _normalize_agent_payload(
    agent: dict[str, Any], *, pod_id: str | None = None
) -> dict[str, Any]:
    payload = _strip_keys(agent, set(_AGENT_SERVER_FIELDS))
    if payload.get("machine"):
        payload["machine"] = portable_machine_ref(str(payload["machine"]), pod_id)
    # Make the structured-contract fields explicit in the bundle (as null when
    # unset) so the declarative intent is visible and a re-import faithfully
    # clears a schema the source agent no longer defines.
    for field in _AGENT_CLEARABLE_SCHEMA_FIELDS:
        payload.setdefault(field, None)
    return payload


_MACHINE_TEMPLATES = ("workspace", "workspace-docker")
_MACHINE_SIZE = re.compile(r"^[1-9][0-9]*x[1-9][0-9]*$")


def _normalize_machine_payload(machine: dict[str, Any]) -> dict[str, Any]:
    """A pod machine as a definition: what it is, not how it is running.

    ``display_name`` is written only when it says something the name does not;
    the server makes the name the display name when none is given.
    """
    payload = {
        key: machine.get(key)
        for key in sorted(MACHINE_APPLY_FIELDS)
        if machine.get(key) is not None
    }
    if payload.get("display_name") == payload.get("name"):
        payload.pop("display_name", None)
    return payload


def _validate_machine_payload(
    resource_dir: Path, resource_name: str, payload: dict[str, Any]
) -> list[BundleValidationIssue]:
    path = str(resource_dir / f"{resource_name}.json")
    issues: list[BundleValidationIssue] = []

    def issue(message: str) -> None:
        issues.append(BundleValidationIssue(path=path, message=message))

    unknown = sorted(set(payload) - MACHINE_APPLY_FIELDS)
    if unknown:
        issue(
            f"Unrecognized field(s) on machine '{resource_name}': "
            f"{', '.join(unknown)}. A machine takes "
            f"{', '.join(sorted(MACHINE_APPLY_FIELDS))}."
        )
    if payload.get("template") not in _MACHINE_TEMPLATES:
        issue(
            f"Machine '{resource_name}' needs a template: "
            f"{' or '.join(_MACHINE_TEMPLATES)}."
        )
    size = payload.get("size")
    if size is not None and not (
        isinstance(size, str) and _MACHINE_SIZE.match(size.strip().lower())
    ):
        issue(
            f"Machine '{resource_name}' size '{size}' is not <vcpu>x<memory GB>, like 2x4."
        )
    run_slots = payload.get("run_slots")
    if run_slots is not None and (
        isinstance(run_slots, bool) or not isinstance(run_slots, int) or run_slots < 1
    ):
        issue(f"Machine '{resource_name}' run_slots must be a whole number, 1 or more.")
    return issues


def _normalize_workflow_payload(workflow: dict[str, Any]) -> dict[str, Any]:
    payload = _strip_keys(
        workflow,
        {"id", "pod_id", "created_at", "updated_at", "is_active", "allowed_actions"},
    )
    payload.setdefault("nodes", [])
    payload.setdefault("edges", [])
    return payload


def _normalize_schedule_payload(schedule: dict[str, Any]) -> dict[str, Any]:
    """A schedule as a definition, with where-it-ran-last left behind.

    The rule is what a schedule *is*, not how a particular installation's copy
    of it has been getting on: when it last fired, when it next will, what it
    returned, how many times it has failed, why it was paused, and whether it is
    still hearing from its server all belong to the pod it ran in, never to the
    pod it is being copied into. So it keeps ``SCHEDULE_BUNDLE_FIELDS`` and
    nothing else. The deny-list this replaced drifted from the API twice, and
    each time export wrote runtime state that import refused by name.

    ``account_id`` is kept only when it names one: the API returns the
    deprecated field as null on every schedule, and a null copied through made
    both importers leave every exported schedule out (``names_an_account``). A
    real one still reaches ``_assert_no_account_ids``, which fails the export.

    `provider_trigger_id` and `installation_id` belong to the same category as
    the runtime state and hide one level deeper, inside `config`.
    """
    stripped = {
        key: value
        for key, value in schedule.items()
        if key in SCHEDULE_BUNDLE_FIELDS
        or (key == "account_id" and names_an_account(schedule))
    }
    # Both of these name something the *source* organization owns, and an
    # imported schedule that kept either would answer to that organization's
    # events rather than the importer's.
    #
    # `provider_trigger_id` is a subscription the source org's account
    # provisioned. `installation_id` is worse: for a GitHub App it *is* the
    # tenant filter -- webhook matching is containment against
    # `{source, installation_id, event}` -- so a bundle carrying it hands the
    # importer schedules wired to the publisher's installation. Observed on a
    # real round trip: the bundle asked for the account as a variable and then
    # baked `installation_id` in beside it.
    #
    # Neither needs carrying. Both are re-derived when the importing pod's
    # account provisions the trigger, from that account.
    config = stripped.get("config")
    portable = {"provider_trigger_id", "installation_id"}
    if isinstance(config, dict) and portable & set(config):
        stripped = {**stripped, "config": _strip_keys(config, portable)}
    # A filter on a time schedule was never asked and is refused on import.
    stripped, _ = without_time_schedule_filter(stripped)
    return stripped


#: What the API returns about a schedule's life in its pod, which exporters
#: before ``SCHEDULE_BUNDLE_FIELDS`` copied into bundles. Stripped on import so
#: those bundles still apply rather than being refused field by field.
_SCHEDULE_SERVER_FIELDS = frozenset(
    {
        "id",
        "pod_id",
        "user_id",
        "created_at",
        "updated_at",
        "agent_id",
        "workflow_id",
        "allowed_actions",
        "last_run_at",
        "next_run_at",
        "consecutive_failures",
        "is_internal",
        "last_error",
        "last_fire_status",
        "last_fired_at",
        "last_run_id",
        "paused_by_failures",
        "paused_reason",
        "next_fire_at",
        "next_fire_at_local",
        "listening",
    }
)


def _sanitize_schedule_payload_for_import(payload: dict[str, Any]) -> dict[str, Any]:
    sanitized = _strip_keys(payload, set(_SCHEDULE_SERVER_FIELDS))
    if "account_id" in sanitized and not names_an_account(sanitized):
        sanitized.pop("account_id")
    return sanitized


def _normalize_pod_connector_payload(connector: dict[str, Any]) -> dict[str, Any]:
    """A pod connector as a bundle carries it: what it is, never what it runs as.

    Fed the API's pod connector response (``GET /pods/{pod}/connectors``). Its
    slug is the directory name. Everything that names the source organization
    is left behind -- the installation (``auth_config_id``,
    ``installation_name``), the shared account (``shared_pod_account_id``,
    ``shared_account``), who declared it -- because the importer maps the
    catalog connector to an installation of their own org and chooses the
    shared account, if any, themselves.
    """
    mode = str(connector.get("mode") or "").upper()
    payload: dict[str, Any] = {
        "connector": connector.get("connector_id") or connector.get("connector"),
        "mode": mode,
        "required": bool(connector.get("required")),
    }
    purpose = str(connector.get("purpose") or "").strip()
    if purpose:
        payload["purpose"] = purpose
    visibility = str(connector.get("visibility") or "POD").upper()
    if visibility != "POD":
        payload["visibility"] = visibility
    return payload


def load_bundle_connectors(bundle_root: Path) -> list[BundleConnector]:
    """Every pod connector a bundle declares, by slug, checked.

    Raises ``ValueError`` naming the first connector that is malformed: a
    bundle whose connectors cannot be read cannot be imported safely, because
    whatever refers to them would be bound to nothing.
    """
    connectors_root = bundle_root / "connectors"
    if not connectors_root.is_dir():
        return []
    found: list[BundleConnector] = []
    for resource_dir in sorted(
        (path for path in connectors_root.iterdir() if path.is_dir()),
        key=lambda path: path.name,
    ):
        manifest = resource_dir / f"{resource_dir.name}.json"
        if not manifest.is_file():
            raise ValueError(
                f"connector '{resource_dir.name}': missing {manifest.name}"
            )
        payload = load_resource_payload(resource_dir, resource_dir.name)
        found.append(read_bundle_connector(resource_dir.name, payload))
    return found


def referenced_connector_slugs(bundle_root: Path) -> dict[str, list[str]]:
    """Which bundled resources name which pod connector slug.

    A schedule or surface names the one it runs through (``pod_connector``); an
    agent's or a function's grant is on one (``resource_type: connector``).
    Keyed by slug, each with the ``<type>/<name>`` of what refers to it, so an importer
    can say what a connector it cannot declare would leave unbound.
    """
    refs: dict[str, list[str]] = {}

    def note(slug: object, where: str) -> None:
        if isinstance(slug, str) and slug.strip():
            refs.setdefault(slug.strip(), []).append(where)

    for resource_type in ("schedules", "surfaces", *GRANT_HOLDER_DIRS):
        type_root = bundle_root / resource_type
        if not type_root.is_dir():
            continue
        for resource_dir in sorted(p for p in type_root.iterdir() if p.is_dir()):
            if not (resource_dir / f"{resource_dir.name}.json").is_file():
                continue
            payload = load_resource_payload(resource_dir, resource_dir.name)
            where = f"{resource_type}/{resource_dir.name}"
            note(payload.get("pod_connector"), where)
            permissions = payload.get("permissions")
            holder = permissions if isinstance(permissions, dict) else payload
            for grant in holder.get("grants") or []:
                if isinstance(grant, dict) and grant.get("resource_type") in (
                    "connector",
                    "CONNECTOR",
                ):
                    note(grant.get("resource_name"), where)
    return refs


def _normalize_surface_payload(surface: dict[str, Any]) -> dict[str, Any]:
    platform = str(surface.get("platform") or surface.get("surface_type") or "").upper()
    config = surface.get("config") or {}

    behavior_config: dict[str, Any] = {}
    channels: list[dict[str, Any]] = []
    for channel in config.get("channels") or []:
        if not isinstance(channel, dict) or channel.get("enabled") is False:
            continue
        # A channel is a place the surface's one agent may be spoken to, so
        # only the place travels. It used to carry `agent_name` as well, back
        # when one bot could serve several agents.
        entry = {
            key: channel[key]
            for key in ("channel_id", "channel_name")
            if channel.get(key)
        }
        if entry:
            channels.append(entry)
    if channels:
        behavior_config["channels"] = channels
    identity = config.get("identity") or {}
    identity_entry = {
        key: identity[key]
        for key in ("allowed_domains", "allowed_email_addresses")
        if identity.get(key)
    }
    if identity_entry:
        behavior_config["identity"] = identity_entry
    telegram = config.get("telegram") or {}
    app_name = str(telegram.get("app_name") or "").strip()
    if app_name:
        behavior_config["telegram"] = {"app_name": app_name}
    # The approved template a closed 24-hour window is reopened with. Without
    # it an imported WhatsApp surface refuses every message to a member who has
    # not written in a day, where the exported one held it and asked them back.
    whatsapp = config.get("whatsapp") or {}
    template = str(whatsapp.get("reengage_template") or "").strip()
    if template:
        whatsapp_entry = {"reengage_template": template}
        language = str(whatsapp.get("language") or "").strip()
        if language:
            whatsapp_entry["language"] = language
        behavior_config["whatsapp"] = whatsapp_entry
    # Whom a surface answers and whether it may write first, always written,
    # defaults included: importing onto an existing surface updates it, and an
    # update keeps every setting it is not given, so a default left out never
    # reset a target that answered people its source refused.
    send_policy = config.get("send_policy") or {}
    behavior_config["send_policy"] = {
        "allow_send": send_policy.get("allow_send") is True
    }
    slack_app = str((config.get("slack") or {}).get("app_name") or "").strip()
    if slack_app:
        behavior_config["slack"] = {"app_name": slack_app}
    groups = config.get("groups") or {}
    behavior_config["groups"] = {
        "answers_outsiders": groups.get("answers_outsiders") is not False
    }
    # Whom it answers travels; who looks after those conversations is a member
    # of the source pod, and becomes whoever imports it (the server's default).
    answer = str((config.get("contacts") or {}).get("answer") or "off").lower()
    behavior_config["contacts"] = {"answer": answer}

    status = str(surface.get("status") or "").upper()
    # Prefer the surface's own pod-unique name so several surfaces of the same
    # platform (e.g. two Slack bots) round-trip as distinct resources instead of
    # collapsing onto the platform slug and dropping all but one. Falls back to the
    # lowercased platform for a legacy surface with no explicit name.
    resolved_name = str(surface.get("name") or "").strip() or platform.lower()
    payload: dict[str, Any] = {
        "name": resolved_name,
        "platform": platform,
        "default_agent_name": surface.get("agent_name"),
        "credential_mode": surface.get("credential_mode"),
        # The pod connector the surface runs through, by slug: portable as it
        # is, since the importing pod's connector decides the account.
        "pod_connector": surface.get("pod_connector"),
        "is_enabled": status != "INACTIVE",
    }
    if behavior_config:
        payload["config"] = behavior_config
    return {key: value for key, value in payload.items() if value is not None}


def _surface_platform_from_payload(payload: dict[str, Any], resource_name: str) -> str:
    return str(payload.get("platform") or resource_name).upper()


def _surface_name_from_payload(payload: dict[str, Any], resource_name: str) -> str:
    """The surface's pod-unique name, resolved the way the server-side applier
    resolves it: the payload's own name, else the lowercased platform.

    Surfaces are keyed by this name, not by platform — a pod may run two Slack
    surfaces. The bundle directory name is deliberately not a fallback, so that
    importing a bundle through the CLI lands the same surfaces as importing the
    same bundle through the API.
    """
    name = str(payload.get("name") or "").strip()
    return (name or _surface_platform_from_payload(payload, resource_name)).lower()


# Server-owned app fields, stripped on export and again on import (see
# _FUNCTION_SERVER_FIELDS for why both). `url` is derived from the deployment and
# is not a create/update field.
_APP_SERVER_FIELDS = frozenset(
    {
        "id",
        "pod_id",
        "user_id",
        "created_at",
        "updated_at",
        "status",
        "url",
        "current_release_id",
        "source_archive_path",
        "allowed_actions",
    }
)


def _normalize_app_payload(app: dict[str, Any]) -> dict[str, Any]:
    return _strip_keys(app, set(_APP_SERVER_FIELDS))


def _sanitize_app_payload_for_import(payload: dict[str, Any]) -> dict[str, Any]:
    return _strip_keys(payload, set(_APP_SERVER_FIELDS))


def _validate_function_payload(
    resource_dir: Path,
    resource_name: str,
    payload: dict[str, Any],
) -> list[BundleValidationIssue]:
    issues: list[BundleValidationIssue] = []
    code = payload.get("code")
    if not isinstance(code, str) or not code.strip():
        issues.append(
            BundleValidationIssue(
                path=str(resource_dir), message="Function code is required."
            )
        )
        return issues

    try:
        ast.parse(code, filename=str(resource_dir / "code.py"))
    except SyntaxError as exc:
        issues.append(
            BundleValidationIssue(
                path=str(resource_dir / "code.py"),
                message=f"Python syntax error: {exc.msg} at line {exc.lineno}",
            )
        )
        return issues

    headers = _parse_function_headers(code)
    required_headers = ["input_type_name", "output_type_name", "function_name"]
    if payload.get("config_schema") is not None:
        required_headers.append("config_type_name")

    for header_name in required_headers:
        actual_value = headers.get(header_name)
        if not actual_value:
            issues.append(
                BundleValidationIssue(
                    path=str(resource_dir / "code.py"),
                    message=f"Missing required header #{header_name}.",
                )
            )
    function_name_in_code = headers.get("function_name")
    if function_name_in_code and function_name_in_code != resource_name:
        issues.append(
            BundleValidationIssue(
                path=str(resource_dir / "code.py"),
                message=f"Invalid #function_name header: expected '{resource_name}'.",
            )
        )
    return issues
