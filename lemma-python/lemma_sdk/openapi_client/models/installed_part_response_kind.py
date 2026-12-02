from enum import Enum


class InstalledPartResponseKind(str, Enum):
    AGENT = "AGENT"
    APP = "APP"
    FUNCTION = "FUNCTION"
    SCHEDULE = "SCHEDULE"
    SURFACE = "SURFACE"
    TABLE = "TABLE"
    WORKFLOW = "WORKFLOW"

    def __str__(self) -> str:
        return str(self.value)
