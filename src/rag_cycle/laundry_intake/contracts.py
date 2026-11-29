from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Record:
    ticket: str
    group: str
    zone: str
    observed: datetime
    received: datetime
    readings: tuple[float, ...]
    actual: float | None
    verified: datetime | None
    revision: int
