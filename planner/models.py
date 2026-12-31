"""Core data models, shared scheduling constants, and 5-minute slot time helpers."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

DAY_START = 0  # 09:00 = 0 minutes
DAY_END = 480  # 17:00 = 480 minutes (8 hours)
SLOT_MINUTES = 5

# Shared objective weights & labels (single source of truth across solvers, metrics, and UI)
PRIORITY_WEIGHTS: dict[int, int] = {1: 6, 2: 3, 3: 1}
UNSERVED_PENALTY: dict[int, int] = {1: 20000, 2: 13000, 3: 10000}
MOVE_PENALTY = 120

PRIORITY_LABELS: dict[int, str] = {1: "Emergency", 2: "Priority", 3: "Standard"}
SKILL_LABELS: dict[str, str] = {
    "general": "General Medicine",
    "dental": "Dentistry",
    "lab": "Laboratory",
}


def minutes_to_hhmm(minutes: int) -> str:
    """Convert minutes from 09:00 into 24-hour HH:MM string."""
    total = 9 * 60 + minutes
    return f"{total // 60:02d}:{total % 60:02d}"


def minutes_to_ampm(minutes: int) -> str:
    """Convert minutes from 09:00 into 12-hour HH:MM AM/PM string."""
    total = 9 * 60 + minutes
    h24 = (total // 60) % 24
    mins = total % 60
    suffix = "AM" if h24 < 12 else "PM"
    h12 = 12 if h24 % 12 == 0 else h24 % 12
    return f"{h12:02d}:{mins:02d} {suffix}"


def hhmm_to_minutes(hhmm: str) -> int:
    """Convert HH:MM string (00:00–23:59) into minutes from 09:00."""
    if not isinstance(hhmm, str) or ":" not in hhmm:
        raise ValueError(f"Invalid time format '{hhmm}'. Use HH:MM.")
    parts = hhmm.strip().split(":")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError(f"Invalid time format '{hhmm}'. Use HH:MM.")
    hours, mins = int(parts[0]), int(parts[1])
    if not (0 <= hours <= 23 and 0 <= mins <= 59):
        raise ValueError(f"Time out of range '{hhmm}'. Hours must be 00–23 and minutes 00–59.")
    return (hours * 60 + mins) - 9 * 60


@dataclass
class Doctor:
    id: str
    name: str
    skill: str
    shift_start: int = DAY_START
    shift_end: int = DAY_END


@dataclass
class Request:
    id: str
    patient_name: str
    service: str
    duration: int
    skill_needed: str
    earliest: int
    latest: int
    priority: int  # 1 = emergency, 2 = priority, 3 = standard
    arrival: int


@dataclass
class Appointment:
    request_id: str
    doctor_id: str
    start: int
    end: int


@dataclass
class Schedule:
    appointments: list[Appointment] = field(default_factory=list)
    waitlist: list[str] = field(default_factory=list)
    solve_time_ms: float = 0.0
    nodes_expanded: int = 0
    method: str = ""

    def assigned_map(self) -> dict[str, Appointment]:
        return {appt.request_id: appt for appt in self.appointments}


@dataclass
class Event:
    type: str  # "cancel", "walk_in", "doctor_away"
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class Scenario:
    name: str
    shift: str
    size: str
    doctors: list[Doctor]
    requests: list[Request]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Scenario:
        return cls(
            name=data["name"],
            shift=str(data.get("shift", "full_day")),
            size=str(data.get("size", "medium")),
            doctors=[Doctor(**d) for d in data["doctors"]],
            requests=[Request(**r) for r in data["requests"]],
        )
