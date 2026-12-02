from enum import Enum


class InstalledPartResponseOrigin(str, Enum):
    ADOPTED = "adopted"
    CREATED = "created"

    def __str__(self) -> str:
        return str(self.value)
