"""Schedule quality and rescheduling cost metrics."""

from __future__ import annotations

from dataclasses import dataclass

from planner.models import Request, Schedule

PRIORITY_WEIGHTS: dict[int, int] = {1: 6, 2: 3, 3: 1}


@dataclass
class MetricsSummary:
    total_requests: int
    served: int
    missed: int
    urgent_missed: int
    avg_wait_min: float
    urgent_avg_wait_min: float
    weighted_wait: int
    moves: int
    minutes_shifted: int
    solve_time_ms: float


def compute_metrics(
    schedule: Schedule,
    requests: list[Request],
    previous: Schedule | None = None,
    ignore_request_ids: set[str] | None = None,
) -> MetricsSummary:
    """Compute core schedule metrics and optional rescheduling cost vs a previous schedule."""
    req_map = {r.id: r for r in requests}
    assigned = schedule.assigned_map()

    waits: list[int] = []
    urgent_waits: list[int] = []
    weighted_wait = 0

    for rid, appt in assigned.items():
        req = req_map.get(rid)
        if req is None:
            continue
        wait = max(0, appt.start - req.earliest)
        waits.append(wait)
        if req.priority == 1:
            urgent_waits.append(wait)
        weighted_wait += PRIORITY_WEIGHTS.get(req.priority, 1) * wait

    urgent_missed = sum(1 for rid in schedule.waitlist if rid in req_map and req_map[rid].priority == 1)

    moves = 0
    minutes_shifted = 0
    if previous is not None:
        ignored = ignore_request_ids or set()
        prev_map = previous.assigned_map()
        for rid, prev_appt in prev_map.items():
            if rid in ignored:
                continue
            curr_appt = assigned.get(rid)
            if curr_appt is None:
                moves += 1
            elif curr_appt.doctor_id != prev_appt.doctor_id or curr_appt.start != prev_appt.start:
                moves += 1
                minutes_shifted += abs(curr_appt.start - prev_appt.start)

    avg_wait = (sum(waits) / len(waits)) if waits else 0.0
    urgent_avg = (sum(urgent_waits) / len(urgent_waits)) if urgent_waits else 0.0

    return MetricsSummary(
        total_requests=len(requests),
        served=len(assigned),
        missed=len(schedule.waitlist),
        urgent_missed=urgent_missed,
        avg_wait_min=round(avg_wait, 2),
        urgent_avg_wait_min=round(urgent_avg, 2),
        weighted_wait=weighted_wait,
        moves=moves,
        minutes_shifted=minutes_shifted,
        solve_time_ms=round(schedule.solve_time_ms, 2),
    )
