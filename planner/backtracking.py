"""Hand-written CSP solver using Backtracking + MRV + Forward Checking (branch & bound)."""

from __future__ import annotations

import time

from planner.metrics import PRIORITY_WEIGHTS
from planner.models import SLOT_MINUTES, Appointment, Doctor, Request, Schedule

UNSERVED_PENALTY: dict[int, int] = {1: 20000, 2: 13000, 3: 10000}


def build_domains(
    doctors: list[Doctor],
    requests: list[Request],
) -> dict[str, list[tuple[str, int]]]:
    """Node-consistent domain D_r of valid (doctor_id, start) slots, ordered by earliest start."""
    domains: dict[str, list[tuple[str, int]]] = {}
    for req in requests:
        slots: list[tuple[str, int]] = []
        for doc in doctors:
            if doc.skill != req.skill_needed:
                continue
            low = max(req.earliest, doc.shift_start)
            high = min(req.latest, doc.shift_end) - req.duration
            for start in range(low, high + 1, SLOT_MINUTES):
                slots.append((doc.id, start))
        slots.sort(key=lambda item: (item[1], item[0]))
        domains[req.id] = slots
    return domains


def solve_backtracking(
    doctors: list[Doctor],
    requests: list[Request],
    time_limit_s: float = 5.0,
    use_mrv_fc: bool = True,
) -> Schedule:
    """Solve clinic scheduling CSP with branch-and-bound backtracking.

    - Variables: one per request (assigned to a (doctor, start) slot or None = waitlisted).
    - MRV: pick unassigned request with highest priority, breaking ties by smallest domain.
    - Forward checking: prune overlapping slots from remaining unassigned domains.
    """
    t0 = time.perf_counter()
    deadline = t0 + time_limit_s

    req_map = {r.id: r for r in requests}
    domains = build_domains(doctors, requests)
    unassigned: set[str] = {r.id for r in requests}

    best_assignment: dict[str, tuple[str, int] | None] | None = None
    best_cost = float("inf")
    nodes = 0

    current: dict[str, tuple[str, int] | None] = {}

    def conflicts_with_current(rid: str, doc_id: str, start: int) -> bool:
        end = start + req_map[rid].duration
        for other_id, val in current.items():
            if val is None or val[0] != doc_id:
                continue
            o_start = val[1]
            o_end = o_start + req_map[other_id].duration
            if start < o_end and o_start < end:
                return True
        return False

    def select_unassigned(active_domains: dict[str, list[tuple[str, int]]]) -> str:
        if use_mrv_fc:
            return min(
                unassigned,
                key=lambda rid: (req_map[rid].priority, len(active_domains[rid]), req_map[rid].earliest, rid),
            )
        return min(unassigned, key=lambda rid: rid)

    def backtrack(cost_so_far: int, active_domains: dict[str, list[tuple[str, int]]]) -> None:
        nonlocal best_assignment, best_cost, nodes

        if cost_so_far >= best_cost:
            return
        if best_assignment is not None and time.perf_counter() >= deadline:
            return

        if not unassigned:
            best_cost = cost_so_far
            best_assignment = dict(current)
            return

        nodes += 1
        rid = select_unassigned(active_domains)
        req = req_map[rid]
        weight = PRIORITY_WEIGHTS.get(req.priority, 1)
        unassigned.remove(rid)

        # Try feasible (doctor, start) slots in earliest-wait order first
        for doc_id, start in active_domains[rid]:
            if not use_mrv_fc and conflicts_with_current(rid, doc_id, start):
                continue

            step_cost = weight * (start - req.earliest)
            if cost_so_far + step_cost >= best_cost:
                continue

            current[rid] = (doc_id, start)
            if use_mrv_fc:
                end = start + req.duration
                next_domains: dict[str, list[tuple[str, int]]] = {}
                for other_id in unassigned:
                    o_dur = req_map[other_id].duration
                    next_domains[other_id] = [
                        (d, s)
                        for (d, s) in active_domains[other_id]
                        if d != doc_id or not (start < s + o_dur and s < end)
                    ]
                backtrack(cost_so_far + step_cost, next_domains)
            else:
                backtrack(cost_so_far + step_cost, active_domains)

            if best_assignment is not None and time.perf_counter() >= deadline:
                break

        # Also allow leaving request on waitlist at UNSERVED_PENALTY
        miss_cost = UNSERVED_PENALTY.get(req.priority, 800)
        if cost_so_far + miss_cost < best_cost and not (
            best_assignment is not None and time.perf_counter() >= deadline
        ):
            current[rid] = None
            backtrack(cost_so_far + miss_cost, active_domains)

        current.pop(rid, None)
        unassigned.add(rid)

    backtrack(0, domains)

    appointments: list[Appointment] = []
    waitlist: list[str] = []
    chosen = best_assignment or {r.id: None for r in requests}
    for req in requests:
        val = chosen.get(req.id)
        if val is None:
            waitlist.append(req.id)
        else:
            doc_id, start = val
            appointments.append(
                Appointment(
                    request_id=req.id,
                    doctor_id=doc_id,
                    start=start,
                    end=start + req.duration,
                )
            )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return Schedule(
        appointments=appointments,
        waitlist=waitlist,
        solve_time_ms=elapsed_ms,
        nodes_expanded=nodes,
        method="backtrack",
    )
