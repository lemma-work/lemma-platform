"""Holding a workload's grant on a table the pod does not have yet."""

from dataclasses import dataclass, field

from app.core.authorization.context import ResourceType
from app.core.authorization.table_grant_holds import (
    merged_by_table,
    split_waiting_grants,
)


@dataclass(frozen=True)
class Grant:
    resource_type: ResourceType
    resource_name: str
    permission_ids: list[str] = field(default_factory=list)


class Targets:
    def __init__(self, present):
        self._present = set(present)

    async def exists(self, resource_type, name):
        return (resource_type, name) in self._present


async def test_only_a_grant_on_a_missing_table_waits():
    here = Grant(ResourceType.DATASTORE_TABLE, "orders", ["datastore.table.read"])
    later = Grant(ResourceType.DATASTORE_TABLE, "later", ["datastore.table.read"])
    # Anything else missing is not held: the write refuses it, by name.
    function = Grant(ResourceType.FUNCTION, "nowhere", ["function.execute"])

    ready, waiting = await split_waiting_grants(
        Targets({(ResourceType.DATASTORE_TABLE, "orders")}), [here, later, function]
    )

    assert ready == [here, function]
    assert waiting == [later]


def test_grants_on_one_table_are_held_as_one():
    held = merged_by_table(
        [
            Grant(ResourceType.DATASTORE_TABLE, "later", ["datastore.table.read"]),
            Grant(
                ResourceType.DATASTORE_TABLE,
                "later",
                ["datastore.table.read", "datastore.record.write"],
            ),
            Grant(ResourceType.DATASTORE_TABLE, "other", []),
        ]
    )

    assert held == {
        "later": ["datastore.table.read", "datastore.record.write"],
        "other": [],
    }
