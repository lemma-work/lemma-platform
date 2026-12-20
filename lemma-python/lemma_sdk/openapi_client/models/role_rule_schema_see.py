from enum import Enum


class RoleRuleSchemaSee(str, Enum):
    ALL = "ALL"
    NONE = "NONE"
    OWN = "OWN"

    def __str__(self) -> str:
        return str(self.value)
