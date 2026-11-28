from enum import Enum


class UninstallStepResponseStatus(str, Enum):
    DONE = "DONE"
    FAILED = "FAILED"
    PLANNED = "PLANNED"

    def __str__(self) -> str:
        return str(self.value)
