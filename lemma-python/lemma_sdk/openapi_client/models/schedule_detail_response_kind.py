from enum import Enum


class ScheduleDetailResponseKind(str, Enum):
    PERSONAL = "PERSONAL"
    PER_MEMBER = "PER_MEMBER"
    TEAM = "TEAM"

    def __str__(self) -> str:
        return str(self.value)
