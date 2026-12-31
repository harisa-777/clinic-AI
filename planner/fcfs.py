"""Plain First-Come-First-Served (FCFS) baseline scheduler."""

from __future__ import annotations

import time

from planner.models import SLOT_MINUTES, Appointment, Doctor, Request, Schedule


def _is_free(intervals: list[tuple[int, int]], start: int, end: int) -> bool:
    for s, e in intervals:
        if start < e and s < end:
            return False
    return True


def solve_fcfs(doctors: list[Doctor], requests: list[Request]) -> Schedule:
    """Sort requests by arrival order and place each in the earliest free compatible slot."""
    t0 = time.perf_counter()

    ordered = sorted(requests, key=lambda r: (r.arrival, r.id))
    busy: dict[str, list[tuple[int, int]]] = {d.id: [] for d in doctors}

    appointments: list[Appointment] = []
    waitlist: list[str] = []

    for req in ordered:
        best_choice: tuple[int, str] | None = None
        for doc in doctors:
            if doc.skill != req.skill_needed:
                continue
            low = max(req.earliest, doc.shift_start)
            high = min(req.latest, doc.shift_end) - req.duration
            for start in range(low, high + 1, SLOT_MINUTES):
                end = start + req.duration
                if _is_free(busy[doc.id], start, end):
                    candidate = (start, doc.id)
                    if best_choice is None or candidate < best_choice:
                        best_choice = candidate
                    break

        if best_choice is None:
            waitlist.append(req.id)
        else:
            chosen_start, chosen_doc = best_choice
            chosen_end = chosen_start + req.duration
            busy[chosen_doc].append((chosen_start, chosen_end))
            appointments.append(
                Appointment(
                    request_id=req.id,
                    doctor_id=chosen_doc,
                    start=chosen_start,
                    end=chosen_end,
                )
            )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return Schedule(
        appointments=appointments,
        waitlist=waitlist,
        solve_time_ms=elapsed_ms,
        nodes_expanded=len(ordered),
        method="fcfs",
    )
