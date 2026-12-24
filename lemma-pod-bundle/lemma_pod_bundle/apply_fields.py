"""Field allow-lists for applying a bundled surface/schedule resource.

Single source of truth for "which exported fields actually reach the
create/update call": the backend's apply job (``pod_bundle/infrastructure/
applier.py``) and lemma-cli's direct-import path build their request bodies
from these same constants, so the two importers can't silently drift on which
fields survive an import (e.g. one dropping ``pod_connector`` while the other
keeps it), and what a bundled pod connector may say.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SURFACE_APPLY_FIELDS = frozenset(
    {
        "pod_connector",
        "config",
        "credential_mode",
        "default_agent_name",
        "is_enabled",
    }
)


def surface_without_outsider_access(
    payload: Mapping[str, Any], name: str
) -> tuple[dict[str, Any], list[str]]:
    """A bundled surface's payload, minus any setting that would widen who it
    talks to, and a note per setting left out.

    Both importers apply it, for the reason ``functions_open_to_contacts``
    gives: answering strangers, writing to people first, or answering
    outsiders in a group is the importing pod's own decision, made by an
    editor -- not something a bundle or template decides, nor something that
    should land on whoever ran the import to look after. Settings that close a
    surface still apply, so importing onto an existing surface can narrow it
    but never open it; a setting left out leaves a new surface at its closed
    default and an existing one as it was.
    """
    result = dict(payload)
    config = result.get("config")
    if not isinstance(config, Mapping):
        return result, []
    config = dict(config)
    notes: list[str] = []
    turn_on = f"`lemma surfaces upsert {name} --data '{{\"config\": {{...}}}}'`"
    contacts = config.get("contacts")
    if isinstance(contacts, Mapping):
        answer = str(contacts.get("answer") or "off").lower()
        if answer != "off":
            config.pop("contacts")
            notes.append(
                f"Surface '{name}' answered {answer} contacts where it came from; "
                "it does not here. Turn that on once you have decided who looks "
                f'after those chats: {turn_on} with "contacts": '
                f'{{"answer": "{answer}"}}.'
            )
    send_policy = config.get("send_policy")
    if isinstance(send_policy, Mapping) and send_policy.get("allow_send") is True:
        config.pop("send_policy")
        notes.append(
            f"Surface '{name}' could write to people first where it came from; "
            f'it cannot here. Turn that on with {turn_on} with "send_policy": '
            '{"allow_send": true}.'
        )
    groups = config.get("groups")
    if isinstance(groups, Mapping) and groups.get("answers_outsiders") is not False:
        # The default, so a new surface answers them anyway; left out so an
        # existing surface that refuses them keeps refusing.
        config.pop("groups")
    if config:
        result["config"] = config
    else:
        result.pop("config")
    return result, notes


#: The surface config blocks that feature one of the pod's apps by name.
SURFACE_APP_BLOCKS = ("slack", "telegram")


def surface_app_names(payload: Mapping[str, Any]) -> set[str]:
    """The pod apps a bundled surface features (Slack's App Home, Telegram's
    Mini App), by name."""
    config = payload.get("config")
    if not isinstance(config, Mapping):
        return set()
    names = set()
    for block in SURFACE_APP_BLOCKS:
        entry = config.get(block)
        if isinstance(entry, Mapping) and str(entry.get("app_name") or "").strip():
            names.add(str(entry["app_name"]).strip())
    return names


def surface_without_unready_apps(
    payload: Mapping[str, Any], name: str, ready: set[str]
) -> tuple[dict[str, Any], list[str]]:
    """A bundled surface's payload without an app it features that is not a
    deployed app of this pod (``ready``), and a warning per app left out.

    The server refuses a surface naming such an app. An app the import itself
    created is often still building when its surface is created, so failing
    the whole import there would make the bundle's own app the reason it
    could not be imported.
    """
    result = dict(payload)
    config = result.get("config")
    if not isinstance(config, Mapping):
        return result, []
    config = dict(config)
    warnings: list[str] = []
    for block in SURFACE_APP_BLOCKS:
        entry = config.get(block)
        if not isinstance(entry, Mapping):
            continue
        app = str(entry.get("app_name") or "").strip()
        if app and app not in ready:
            config.pop(block)
            warnings.append(
                f"Surface '{name}' features the app '{app}', which is not a "
                "deployed app of this pod yet; it was left out. Once the app is "
                f"deployed: `lemma surfaces upsert {name} --data "
                f'\'{{"config": {{"{block}": {{"app_name": "{app}"}}}}}}\'`.'
            )
    if config:
        result["config"] = config
    else:
        result.pop("config", None)
    return result, warnings


SCHEDULE_APPLY_FIELDS = frozenset(
    {
        "name",
        "schedule_type",
        "config",
        "instruction",
        "agent_name",
        "workflow_name",
        "pod_connector",
        "connector_trigger_id",
        "filter_instruction",
        "filter_output_schema",
        # A DATASTORE schedule that also fires on rows people outside the pod
        # add. Both create requests take it; neither importer used to send it,
        # so an imported schedule silently stopped seeing those rows.
        "include_outside_rows",
        "visibility",
        # Mine, the team's, or each member's own. A PER_MEMBER schedule
        # imported as TEAM would run everyone's job as the importer.
        "kind",
    }
)

#: What a schedule *is*, as a bundle carries it: the create fields, and
#: whether it is on (applied by a follow-up update). Everything else the API
#: returns is how one pod's copy has been getting on -- when it next fires, why
#: it was paused, whether it is still hearing from its server -- and is left
#: behind. An allow-list, because the deny-list it replaced drifted twice:
#: each new runtime field was exported, and then refused by name on import.
SCHEDULE_BUNDLE_FIELDS = SCHEDULE_APPLY_FIELDS | {"is_active"}


def names_an_account(payload: Mapping[str, Any]) -> bool:
    """Whether a schedule or surface manifest names a connected account.

    Only a bundle written before pod connectors does, with an id or a
    ``${var}`` for one -- which may have been resolved to nothing, and still
    names an account the importer chose not to give. ``"account_id": null``
    names nothing: the API returns the deprecated field as null on every
    schedule, and an exporter that copied it through wrote it into every
    schedule it exported. Read as an account, it left every one of them out
    on import.
    """
    return payload.get("account_id") is not None


#: What a bundled pod connector says, and all it says (``connectors/<slug>/
#: <slug>.json``). ``connector`` is the catalog connector (``gmail``), never an
#: installation or an account: which org installation it maps to, and which
#: account a SHARED one runs as, are the importer's choices in their own org.
#: ``visibility`` is written only when it is not the default POD.
POD_CONNECTOR_FIELDS = frozenset(
    {"connector", "mode", "required", "purpose", "visibility"}
)
#: ``APP`` acts as the importing organization's GitHub App: nobody's account,
#: so an importer chooses neither an installation's account nor a shared one.
POD_CONNECTOR_MODES = frozenset({"PER_MEMBER", "SHARED", "APP"})
#: The catalog connectors an APP connector may be: the one whose app Lemma
#: acts as on an organization's behalf.
APP_MODE_CONNECTORS = frozenset({"github"})
POD_CONNECTOR_VISIBILITIES = frozenset({"POD", "RESTRICTED"})
#: The backend's own slug rule (``connectors.domain.pod_connector``): what reads
#: the same in a URL, a file name and a tool argument.
POD_CONNECTOR_SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


@dataclass(frozen=True, slots=True)
class BundleConnector:
    """One pod connector a bundle declares, read and checked."""

    slug: str
    connector: str
    mode: str
    required: bool = False
    purpose: str | None = None
    visibility: str = "POD"

    @property
    def is_shared(self) -> bool:
        return self.mode == "SHARED"

    @property
    def is_app(self) -> bool:
        return self.mode == "APP"


def read_bundle_connector(slug: str, payload: Mapping[str, Any]) -> BundleConnector:
    """A bundled pod connector, or ``ValueError`` saying what is wrong with it.

    Both importers (the backend's plan and the CLI's direct import) read a
    connector through this, so the two cannot disagree about what a valid one
    is. Unknown keys are refused rather than ignored: an id that names one
    organization's installation or account has no meaning in another, and a
    bundle that carries one was not made by an exporter of this format.
    """
    if not POD_CONNECTOR_SLUG_PATTERN.match(slug):
        raise ValueError(
            f"connector '{slug}': a slug is lowercase letters, digits, '-' or "
            "'_', starting with a letter or digit, at most 63 characters"
        )
    unknown = sorted(set(payload) - POD_CONNECTOR_FIELDS)
    if unknown:
        raise ValueError(
            f"connector '{slug}': unexpected field(s) {', '.join(unknown)}. A "
            "bundled connector names the catalog connector and its mode; the "
            "installation and any shared account are chosen on import."
        )
    connector = str(payload.get("connector") or "").strip()
    if not connector:
        raise ValueError(
            f"connector '{slug}': `connector` (the catalog id, e.g. gmail) is required"
        )
    mode = str(payload.get("mode") or "").strip().upper()
    if mode not in POD_CONNECTOR_MODES:
        raise ValueError(
            f"connector '{slug}': `mode` must be PER_MEMBER, SHARED or APP, not "
            f"{payload.get('mode')!r}"
        )
    if mode == "APP" and connector.lower() not in APP_MODE_CONNECTORS:
        raise ValueError(
            f"connector '{slug}': `mode` APP acts as the organization's GitHub "
            f"App, so its connector is github, not {connector!r}"
        )
    visibility = str(payload.get("visibility") or "POD").strip().upper()
    if visibility not in POD_CONNECTOR_VISIBILITIES:
        raise ValueError(
            f"connector '{slug}': `visibility` must be POD or RESTRICTED, not "
            f"{payload.get('visibility')!r}"
        )
    if mode == "APP" and visibility != "POD":
        raise ValueError(
            f"connector '{slug}': an APP connector is visible to the whole pod"
        )
    required = payload.get("required", False)
    if not isinstance(required, bool):
        raise ValueError(f"connector '{slug}': `required` must be true or false")
    purpose = payload.get("purpose")
    if purpose is not None and not isinstance(purpose, str):
        raise ValueError(f"connector '{slug}': `purpose` must be text")
    return BundleConnector(
        slug=slug,
        connector=connector,
        mode=mode,
        required=required,
        purpose=(purpose or "").strip() or None,
        visibility=visibility,
    )


#: The resource directories whose manifests carry grants, under
#: ``permissions.grants``: what an agent and a function may do on their own.
GRANT_HOLDER_DIRS = ("agents", "functions")

#: Everything a bundled machine says about itself. The disk, the instance and
#: who made it belong to the pod it came from; the grants that let an agent or
#: a function use it travel on that agent or function, by machine name.
MACHINE_APPLY_FIELDS = frozenset(
    {"name", "display_name", "template", "size", "run_slots"}
)

#: What a TIME schedule may not carry: there is no event for a filter to judge.
TIME_SCHEDULE_FILTER_FIELDS = ("filter_instruction", "filter_output_schema")


def without_time_schedule_filter(
    payload: Mapping[str, Any],
) -> tuple[dict[str, Any], bool]:
    """A schedule payload with any filter left off a TIME schedule.

    Returns the payload and whether a filter was dropped. A time schedule fires
    on the clock, so a filter on one was never asked, and the server now refuses
    a new one; a bundle exported before that may still carry it. Dropping it,
    and saying so, keeps those bundles importable with nothing lost.
    """
    copied = dict(payload)
    if str(copied.get("schedule_type") or "").upper() != "TIME":
        return copied, False
    dropped = any(copied.get(field) for field in TIME_SCHEDULE_FILTER_FIELDS)
    for field in TIME_SCHEDULE_FILTER_FIELDS:
        copied.pop(field, None)
    return copied, dropped


def is_past_one_time_schedule(
    payload: Mapping[str, Any], *, now: datetime | None = None
) -> bool:
    """A TIME schedule that runs once (``scheduled_at``, no cron), at a moment
    that is not ahead. It already fired, or was missed, in the pod it came
    from; the server refuses to create one, so an importer leaves it out and
    says so rather than failing part-way. A bare wall-clock time is read in
    the schedule's own ``timezone``, as the server reads it."""
    if str(payload.get("schedule_type") or "").upper() != "TIME":
        return False
    config = payload.get("config")
    if not isinstance(config, Mapping) or config.get("cron"):
        return False
    at = config.get("scheduled_at")
    if not isinstance(at, str):
        return False
    try:
        moment = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return False
    if moment.tzinfo is None:
        try:
            zone = ZoneInfo(str(config.get("timezone") or "UTC"))
        except ValueError, ZoneInfoNotFoundError:
            zone = ZoneInfo("UTC")
        moment = moment.replace(tzinfo=zone)
    return moment <= (now or datetime.now(timezone.utc))
