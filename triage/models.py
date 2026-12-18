from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Set


class WardType(Enum):
    ICU = "ICU"
    SURGERY = "SURGERY"
    PEDIATRIC = "PEDIATRIC"
    GENERAL = "GENERAL"
    ISOLATION = "ISOLATION"


class Status(Enum):
    WAITING = "WAITING"
    EN_ROUTE = "EN_ROUTE"
    TREATING = "TREATING"
    DISCHARGED = "DISCHARGED"


@dataclass
class Patient:
    pid: str
    name: str
    age: int
    complaint: str
    symptoms: List[str]
    esi: int                      # 1 = most urgent ... 5 = least urgent
    ward_type: WardType           # preferred ward type
    infectious: bool
    arrival: float                # minutes since simulation start
    status: Status = Status.WAITING
    ward: Optional[str] = None
    route: List[str] = field(default_factory=list)
    first_placed: Optional[float] = None
    arrive_at: float = 0.0
    discharge_at: float = 0.0
    transfers: int = 0


@dataclass
class Ward:
    name: str
    wtype: WardType
    capacity: int
    patients: Set[str] = field(default_factory=set)

    @property
    def free(self) -> int:
        return self.capacity - len(self.patients)

    @property
    def load(self) -> float:
        return len(self.patients) / self.capacity
