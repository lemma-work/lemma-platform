from enum import Enum


class UninstallStepResponseAction(str, Enum):
    DELETE = "DELETE"
    DETACH = "DETACH"
    KEEP = "KEEP"

    def __str__(self) -> str:
        return str(self.value)
