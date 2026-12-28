"""Every shipped template imports into an empty pod against today's schema.

``test_outcome_templates`` checks a template as a card on the shelf. This
checks it as a bundle: the archive a start packs from it, planned the way an
import plans it, and each part read the way its apply step reads it. A template
is only exercised when somebody starts a Lemma from it, so a field the API
stopped taking, a reserved column, or a cron the scheduler cannot read would
otherwise be found by that person, part-way through their first minute.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from crontab import CronTab
from lemma_pod_bundle import (
    SCHEDULE_BUNDLE_FIELDS,
    extract_bundle,
    load_resource_payload,
)
from lemma_pod_bundle.apply_fields import is_past_one_time_schedule
from lemma_pod_bundle.layout import RESOURCE_DIRS, TABLE_DATA_FILE
from lemma_pod_bundle.normalize import reserved_column_refusal

from app.modules.datastore.contracts import ColumnSchema
from app.modules.pod_bundle.domain.state import StepAction, StepKind
from app.modules.pod_bundle.infrastructure.plan_builder import PlanBuilder
from app.modules.pod_bundle.infrastructure.templates import (
    pack_template,
    shipped_template_names,
)
from app.modules.pod_bundle.tests.unit.test_plan_builder import FakeExisting
from app.modules.schedule.contracts import ScheduleCreateEntity, ScheduleType

TEMPLATES = shipped_template_names()


@pytest.fixture(params=TEMPLATES)
def template(request, tmp_path) -> tuple[str, Path]:
    """The template as a start stages it: packed, then extracted."""
    name = request.param
    return name, extract_bundle(pack_template(name), tmp_path / name)


def _parts(root: Path, resource_type: str) -> list[tuple[str, dict]]:
    type_root = root / resource_type
    if not type_root.is_dir():
        return []
    return [
        (path.name, load_resource_payload(path, path.name, resource_type=resource_type))
        for path in sorted(type_root.iterdir())
        if path.is_dir()
    ]


def test_there_are_templates_to_check():
    assert TEMPLATES


def test_a_template_holds_only_what_a_bundle_carries(template):
    _, root = template
    unknown = {
        path.name
        for path in root.iterdir()
        if path.is_dir() and path.name not in RESOURCE_DIRS
    }
    assert unknown == set()


async def test_a_template_plans_into_an_empty_pod_creating_everything(template):
    name, root = template

    plan = await PlanBuilder(FakeExisting()).build_plan(bundle_root=root)

    assert plan.warnings == [], name
    assert plan.steps, name
    assert {step.action for step in plan.steps} == {StepAction.CREATE}, name
    assert not any(step.error for step in plan.steps), name
    planned = {(step.kind, step.name) for step in plan.steps}
    for table, _ in _parts(root, "tables"):
        assert (StepKind.TABLE, table) in planned
    for schedule, _ in _parts(root, "schedules"):
        assert (StepKind.SCHEDULE, schedule) in planned


def test_every_table_is_one_the_datastore_creates(template):
    name, root = template
    for table, payload in _parts(root, "tables"):
        assert payload["name"] == table, (name, table)
        assert reserved_column_refusal(table, payload) is None, (name, table)
        # What the TABLE step validates each column as.
        columns = [ColumnSchema.model_validate(c) for c in payload["columns"]]
        names = {column.name for column in columns}
        assert payload.get("primary_key_column", "id") in names, (name, table)
        data = root / "tables" / table / TABLE_DATA_FILE
        if data.is_file():
            with data.open(encoding="utf-8") as handle:
                header = next(csv.reader(handle))
            assert set(header) <= names, (name, table, set(header) - names)


def test_every_schedule_is_one_the_scheduler_creates(template):
    name, root = template
    for schedule, payload in _parts(root, "schedules"):
        assert set(payload) <= SCHEDULE_BUNDLE_FIELDS, (
            name,
            schedule,
            set(payload) - SCHEDULE_BUNDLE_FIELDS,
        )
        assert not is_past_one_time_schedule(payload), (name, schedule)
        # As the SCHEDULE step builds it.
        entity = ScheduleCreateEntity.model_validate(
            {
                **payload,
                "name": schedule,
                "schedule_type": ScheduleType(str(payload["schedule_type"])),
                "user_id": "00000000-0000-0000-0000-000000000001",
            }
        )
        if entity.schedule_type is ScheduleType.TIME:
            CronTab(str(entity.config["cron"]))
            ZoneInfo(str(entity.config.get("timezone") or "UTC"))
        assert entity.agent_name or entity.workflow_name, (name, schedule)


def test_every_bundled_skill_names_itself(template):
    """A skill is found by its folder and its front matter; the two must agree."""
    name, root = template
    skills = root / "files" / "skills"
    for skill in sorted(path for path in skills.iterdir() if path.is_dir()):
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        match = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", text)
        assert match, (name, skill.name)
        assert match.group(1).strip() == skill.name, (name, skill.name)
