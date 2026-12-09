"""What the CLI's own import tells the server about the bundle it installed.

`lemma pods import` applies a bundle from here, resource by resource, so the
server never sees which parts the bundle brought. Once the import lands, the
parts it noted (``import_pod_bundle``'s ``record_part``) are recorded under the
bundle's key, the same key the server's import uses, so an upgrade or an
uninstall finds the install whichever path made it.

A part the pod already had is recorded ``adopted`` unless this bundle's
install already records it ``created`` (``lemma_pod_bundle.installs.
part_origin``, the server import's rule too): rewriting the pod's own table
does not make it the bundle's to delete later.

An import of a key already installed is an upgrade. Parts the previous version
recorded and this one no longer names are removed by the server's own rules,
read from its uninstall plan (a dry run), never decided here: the server alone
can fingerprint a part, so only it can say whether somebody edited one since.
Only the dropped parts the plan would DELETE are deleted; a table only with
``drop_data``, otherwise it stays with its rows.

A bundle is known only by its ``pod.json`` name, so an unrelated bundle of the
same name reads as an upgrade. The removals are therefore shown and confirmed
first (``confirm``; ``--yes`` on the command), and nothing is removed without
that yes. Once confirmed the plan is asked for again, right before removing,
and only what it still deletes is deleted: a part edited while the person was
reading the list is kept.

Every dropped part the upgrade dealt with -- removed, detached, or kept by the
plan -- is then forgotten by the install, as the server's own upgrade forgets
it: a detached table must not be dropped by a later ``uninstall --drop-data``,
and a stale record must not count another bundle's part of the same name as
held by this one.

A part the new version still names is rewritten, edited or not: this import is
the builder redeploying their own bundle, and the bundle is the source. That is
where it parts from the server's install, which keeps a part somebody edited in
the pod. So the import names every part it is about to overwrite that was
edited since it was installed (:func:`edited_parts`), before it overwrites it.

Recording is advisory: an import that landed is not failed by a record that did
not, so every failure here becomes a warning.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from lemma_pod_bundle.installs import OWNED_PART_KINDS, bundle_version, part_origin
from lemma_pod_bundle.jsonc import loads_jsonc
from lemma_sdk.errors import LemmaAPIError, LemmaNotFoundError
from lemma_sdk.pod import Pod
from lemma_sdk.resources.bundle_installs import InstalledPart, PartRef

from ..cli_core.io import to_plain

#: The kinds an upgrade removes, and the bundle directory each lives in. A
#: schedule, an app and a surface are kept by the server's rules
#: (``REMOVABLE_KINDS``), so a dry run only needs to look for these.
_REMOVABLE_DIRS: Mapping[str, str] = {
    "TABLE": "tables",
    "FUNCTION": "functions",
    "AGENT": "agents",
    "WORKFLOW": "workflows",
}

PartKey = tuple[str, str]

#: Shown the labels of the parts an upgrade would delete; says whether to.
ConfirmRemoval = Callable[[Sequence[str]], bool]


@dataclass
class UpgradeOutcome:
    """What an upgrade did with the parts its new version no longer names."""

    removed: list[str] = field(default_factory=list)
    detached: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, list[str]]:
        return {
            "removed": self.removed,
            "detached": self.detached,
            "kept": self.kept,
        }


def _label(kind: str, name: str) -> str:
    return f"{kind}:{name}"


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _sequence(value: object) -> Sequence[object]:
    return value if isinstance(value, list) else []


def _part_keys(parts: Iterable[object]) -> set[PartKey]:
    keys: set[PartKey] = set()
    for item in parts:
        part = _mapping(item)
        kind, name = part.get("kind"), part.get("name")
        if isinstance(kind, str) and isinstance(name, str):
            keys.add((kind, name))
    return keys


def edited_parts(previous: Mapping[str, object] | None) -> list[PartKey]:
    """The recorded parts somebody changed in the pod since they were installed.

    ``edited`` is the server's answer: the part's fingerprint now differs from
    the one recorded. A part the pod no longer has has none.
    """
    edited: list[PartKey] = []
    for item in _sequence(previous.get("parts")) if previous else ():
        part = _mapping(item)
        kind, name = part.get("kind"), part.get("name")
        if (
            isinstance(kind, str)
            and isinstance(name, str)
            and part.get("edited") is True
        ):
            edited.append((kind, name))
    return edited


def recorded_origins(previous: Mapping[str, object] | None) -> dict[PartKey, str]:
    """The origin the previous install records for each of its parts."""
    origins: dict[PartKey, str] = {}
    for item in _sequence(previous.get("parts")) if previous else ():
        part = _mapping(item)
        kind, name, origin = part.get("kind"), part.get("name"), part.get("origin")
        if all(isinstance(value, str) for value in (kind, name, origin)):
            origins[(str(kind), str(name))] = str(origin)
    return origins


def origin_of(
    origins: Mapping[PartKey, str], kind: str, name: str, *, existed: bool
) -> str:
    """How this import records a part it wrote: see ``part_origin``."""
    return part_origin(existed=existed, recorded_origin=origins.get((kind, name)))


def overwrite_note(kind: str, name: str) -> str:
    """The warning for an edited part this import is about to overwrite."""
    return (
        f"{kind.lower()} '{name}' was changed in the pod since the bundle installed "
        "it; this import overwrites that change with the bundle's version."
    )


def config_overwrite_note(name: str) -> str:
    """The warning for a function whose config in the pod the import replaces."""
    return (
        f"function '{name}' has a config in the pod that differs from the "
        "bundle's; this import overwrites it with the bundle's config."
    )


def manifest_version(source_dir: Path) -> str | None:
    """``pod.json -> version``, sent with the record when the bundle has one."""
    path = source_dir / "pod.json"
    if not path.is_file():
        return None
    try:
        manifest = loads_jsonc(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return bundle_version(manifest) if isinstance(manifest, dict) else None


def previous_install(
    pod_sdk: Pod, key: str
) -> tuple[Mapping[str, object] | None, str | None]:
    """The install already recorded under ``key`` and a warning, if any.

    ``(None, None)``: not installed, a plain install. ``(None, warning)``: the
    server could not say, so nothing is removed on the strength of a guess.
    """
    try:
        return _mapping(to_plain(pod_sdk.bundle_installs.get(key))), None
    except LemmaNotFoundError:
        return None, None
    except Exception as exc:  # noqa: BLE001 — never fail an import over its record
        return None, (
            f"could not read whether bundle '{key}' is already installed ({exc}); "
            "parts an earlier version installed are left in place."
        )


def _server_label(kind: str, name: str) -> str:
    """How the server names a part it cannot find: ``function 'triage'``."""
    return f"{kind.lower()} '{name}'"


def _missing_labels(exc: Exception) -> set[str]:
    """The parts a record was refused for lacking (``BUNDLE_INSTALL_PART_UNKNOWN``)."""
    if not isinstance(exc, LemmaAPIError) or exc.code != "BUNDLE_INSTALL_PART_UNKNOWN":
        return set()
    details = exc.details if isinstance(exc.details, Mapping) else {}
    missing = details.get("missing")
    return {str(item) for item in missing} if isinstance(missing, list) else set()


def record_install(
    pod_sdk: Pod,
    key: str,
    parts: Sequence[Mapping[str, object]],
    *,
    version: str | None,
) -> str | None:
    """Record ``parts`` under ``key``; a warning when not all of them were.

    The server records all or nothing, and refuses the lot for one part the
    pod lacks. That used to leave the whole install unrecorded -- and a later
    server import of the bundle then kept every part as the pod's own -- so
    the parts it names are left out and the rest recorded, once more."""
    body = [
        cast(
            InstalledPart,
            {
                "kind": str(part["kind"]),
                "name": str(part["name"]),
                "origin": part["origin"],
            },
        )
        for part in parts
    ]
    left_out: list[str] = []
    try:
        try:
            pod_sdk.bundle_installs.record_parts(key, body, version=version)
        except Exception as exc:
            missing = _missing_labels(exc)
            if not missing:
                raise
            left_out = sorted(missing)
            body = [
                p for p in body if _server_label(p["kind"], p["name"]) not in missing
            ]
            if not body:
                raise
            pod_sdk.bundle_installs.record_parts(key, body, version=version)
    except Exception as exc:  # noqa: BLE001 — the import itself landed
        return (
            f"RECORDING FAILED: the import landed, but recording it as bundle "
            f"'{key}' failed ({exc}). An upgrade, a server install or `lemma pods "
            "uninstall` of this bundle will treat its parts as the pod's own. "
            "Import again to record them, or hand them to the bundle with "
            f"`lemma pods installed claim {key} --part KIND:name`."
        )
    if left_out:
        return (
            f"recorded bundle '{key}' without {', '.join(left_out)}: the pod has "
            "no part of that name now, so it is not the bundle's to upgrade or "
            "remove."
        )
    return None


def record_unfinished_import(
    pod_sdk: Pod, key: str | None, parts: Sequence[Mapping[str, object]]
) -> str | None:
    """Record what an import that stopped part-way already wrote, as the
    bundle's, with no version: importing it again then finishes those parts
    rather than finding them as the pod's own. The note to print, if any."""
    if not key or not parts:
        return None
    note = record_install(pod_sdk, key, parts, version=None)
    if note:
        return note
    return (
        f"the import stopped part-way; the {len(parts)} part(s) it wrote are "
        f"recorded as bundle '{key}', so importing it again finishes them."
    )


def part_ref(kind: str, name: str) -> PartRef:
    """A part by kind and name, as the record and claim endpoints take one;
    the server refuses a kind it does not record."""
    return cast(PartRef, {"kind": kind, "name": name})


def parse_part_refs(values: Iterable[str]) -> list[PartRef]:
    """``KIND:name`` arguments as part references; ``ValueError`` names a
    malformed one."""
    refs: list[PartRef] = []
    for value in values:
        kind, sep, name = value.partition(":")
        kind = kind.strip().upper()
        if not sep or not name.strip() or kind not in OWNED_PART_KINDS:
            raise ValueError(
                f"--part {value!r}: expected KIND:name, KIND one of "
                f"{', '.join(sorted(OWNED_PART_KINDS))}."
            )
        refs.append(part_ref(kind, name.strip()))
    return refs


def _deleter(pod_sdk: Pod, kind: str) -> Callable[[str], object] | None:
    if kind == "TABLE":
        return pod_sdk.tables.delete
    if kind == "FUNCTION":
        return pod_sdk.functions.delete
    if kind == "AGENT":
        return pod_sdk.agents.delete
    if kind == "WORKFLOW":
        return pod_sdk.workflows.delete
    return None


def _dropped_steps(
    pod_sdk: Pod, key: str, dropped: set[PartKey], *, drop_data: bool
) -> list[Mapping[str, object]]:
    """The server's uninstall plan, narrowed to the dropped parts, in its
    order (what refers to a part goes before the part)."""
    plan = _mapping(
        to_plain(
            pod_sdk.bundle_installs.uninstall(key, drop_data=drop_data, dry_run=True)
        )
    )
    steps = [_mapping(step) for step in _sequence(plan.get("steps"))]
    return [
        step
        for step in steps
        if (str(step.get("kind")), str(step.get("name"))) in dropped
    ]


def _deletes(steps: Sequence[Mapping[str, object]]) -> list[PartKey]:
    return [
        (str(step.get("kind")), str(step.get("name")))
        for step in steps
        if step.get("action") == "DELETE"
    ]


def _removal_label(kind: str, name: str) -> str:
    what = f"{kind.lower()} '{name}'"
    return f"{what} and all its rows" if kind == "TABLE" else what


def remove_dropped_parts(
    pod_sdk: Pod,
    key: str,
    previous: Mapping[str, object],
    current: Iterable[Mapping[str, object]],
    *,
    drop_data: bool,
    confirm: ConfirmRemoval | None = None,
) -> UpgradeOutcome:
    """Remove what the previous version recorded and this one no longer names,
    as far as the server's plan allows and ``confirm`` agrees to. Without a
    ``confirm`` (or with a no) nothing is removed and nothing is forgotten."""
    outcome = UpgradeOutcome()
    dropped = _part_keys(_sequence(previous.get("parts"))) - _part_keys(current)
    if not dropped:
        return outcome
    try:
        steps = _dropped_steps(pod_sdk, key, dropped, drop_data=drop_data)
        confirmed = set(_deletes(steps))
        if confirmed and not (
            confirm is not None
            and confirm([_removal_label(*part) for part in sorted(confirmed)])
        ):
            outcome.kept.extend(
                f"{_label(*part)} (removal not confirmed)" for part in sorted(dropped)
            )
            outcome.warnings.append(
                f"bundle '{key}' no longer names {len(confirmed)} part(s) an "
                "earlier version installed; they were not removed because the "
                "removal was not confirmed. Import again with --yes to remove "
                f"them, or keep them and `lemma pods uninstall {key}` later."
            )
            return outcome
        if confirmed:
            # Asked again right before removing: a part edited while the list
            # was on screen is no longer one the plan deletes.
            steps = _dropped_steps(pod_sdk, key, dropped, drop_data=drop_data)
    except Exception as exc:  # noqa: BLE001 — the import itself landed
        outcome.warnings.append(
            f"could not plan removing {len(dropped)} part(s) bundle '{key}' no "
            f"longer names ({exc}); they are left in place."
        )
        outcome.kept.extend(_label(kind, name) for kind, name in sorted(dropped))
        return outcome
    failed: set[PartKey] = set()
    for step in steps:
        kind, name = str(step.get("kind")), str(step.get("name"))
        action, reason = step.get("action"), str(step.get("reason") or "")
        label = _label(kind, name)
        delete = _deleter(pod_sdk, kind)
        if action == "DETACH":
            outcome.detached.append(label)
            outcome.warnings.append(
                f"table '{name}' is no longer in bundle '{key}': kept with its rows. "
                "Import again with --drop-data to delete it."
            )
        elif action != "DELETE" or delete is None or (kind, name) not in confirmed:
            # Not confirmed: newly planned for deletion since the list was
            # shown. Kept, and still recorded, for a later run to decide.
            if action == "DELETE":
                failed.add((kind, name))
                reason = "not in the confirmed list"
            outcome.kept.append(f"{label} ({reason})" if reason else label)
        else:
            try:
                delete(name)
            except LemmaNotFoundError:
                pass
            except LemmaAPIError as exc:
                failed.add((kind, name))
                outcome.kept.append(f"{label} (removing it failed: {exc.message})")
                outcome.warnings.append(
                    f"could not remove {kind.lower()} '{name}': {exc}"
                )
                continue
            outcome.removed.append(label)
    _forget_dealt_with(pod_sdk, key, steps, failed, outcome)
    return outcome


def _forget_dealt_with(
    pod_sdk: Pod,
    key: str,
    steps: Sequence[Mapping[str, object]],
    failed: set[PartKey],
    outcome: UpgradeOutcome,
) -> None:
    """Forget the dropped parts this upgrade dealt with. One whose removal
    failed, or was not confirmed, stays recorded, so a later upgrade or an
    uninstall can try it again."""
    forget = [
        part_ref(kind, name)
        for kind, name in (
            (str(step.get("kind")), str(step.get("name"))) for step in steps
        )
        if (kind, name) not in failed
    ]
    if not forget:
        return
    try:
        pod_sdk.bundle_installs.record_parts(key, [], forget=forget)
    except Exception as exc:  # noqa: BLE001 — the import itself landed
        outcome.warnings.append(
            f"could not forget {len(forget)} part(s) bundle '{key}' no longer has "
            f"({exc}); `lemma pods uninstall {key}` may still act on them."
        )


def preview_dropped_parts(
    pod_sdk: Pod, key: str, source_dir: Path, *, drop_data: bool
) -> tuple[dict[str, list[str]] | None, str | None]:
    """What an import of ``source_dir`` would remove, for a dry run.

    Only the kinds an upgrade removes are compared: a dry run plans from the
    bundle's directories, and those four are named by theirs."""
    previous, warning = previous_install(pod_sdk, key)
    if previous is None:
        return None, warning
    named = {
        (kind, path.name)
        for kind, folder in _REMOVABLE_DIRS.items()
        if (source_dir / folder).is_dir()
        for path in (source_dir / folder).iterdir()
        if path.is_dir()
    }
    dropped = {
        part
        for part in _part_keys(_sequence(previous.get("parts")))
        if part[0] in _REMOVABLE_DIRS and part not in named
    }
    preview: dict[str, list[str]] = {"remove": [], "detach": [], "keep": []}
    if not dropped:
        return preview, None
    try:
        steps = _dropped_steps(pod_sdk, key, dropped, drop_data=drop_data)
    except Exception as exc:  # noqa: BLE001 — a preview, never a failure
        return None, f"could not plan the upgrade of bundle '{key}' ({exc})."
    for step in steps:
        label = _label(str(step.get("kind")), str(step.get("name")))
        action = step.get("action")
        if action == "DELETE":
            preview["remove"].append(label)
        elif action == "DETACH":
            preview["detach"].append(label)
        else:
            preview["keep"].append(f"{label} ({step.get('reason')})")
    return preview, None


__all__ = [
    "ConfirmRemoval",
    "UpgradeOutcome",
    "config_overwrite_note",
    "edited_parts",
    "manifest_version",
    "origin_of",
    "overwrite_note",
    "preview_dropped_parts",
    "previous_install",
    "record_install",
    "recorded_origins",
    "remove_dropped_parts",
]
