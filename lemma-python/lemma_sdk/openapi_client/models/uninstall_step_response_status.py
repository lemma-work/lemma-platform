from enum import Enum


class UninstallStepResponseStatus(str, Enum):
    DONE = "DONE"
    FAILED = "FAILED"
    KEPT = "KEPT"
    PLANNED = "PLANNED"

    def __str__(self) -> str:
        return str(self.value)
