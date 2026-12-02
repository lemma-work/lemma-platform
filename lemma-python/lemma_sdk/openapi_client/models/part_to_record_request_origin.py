from enum import Enum


class PartToRecordRequestOrigin(str, Enum):
    ADOPTED = "adopted"
    CREATED = "created"

    def __str__(self) -> str:
        return str(self.value)
