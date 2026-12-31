"""A* informed search to repair a schedule with minimal disruption after an event."""

from __future__ import annotations

import heapq
import time

from planner.backtracking import build_domains
from planner.models import (
    MOVE_PENALTY,
    PRIORITY_LABELS,
    PRIORITY_WEIGHTS,
    UNSERVED_PENALTY,
    Appointment,
    Doctor,
    Request,
    Schedule,
    minutes_to_hhmm,
)


def format_diff(
    before: Schedule,
    after: Schedule,
    requests: list[Request],
    doctors: list[Doctor] | None = None,
    removed_ids: set[str] | None = None,
) -> list[str]:
    """Build human-readable before/after diff lines between two schedules."""
    req_map = {r.id: r for r in requests}
    doc_names = {d.id: d.name for d in (doctors or [])}
    prev_map = before.assigned_map()
    next_map = after.assigned_map()
    removed = removed_ids or set()
    lines: list[str] = []

    def dlabel(did: str) -> str:
        return doc_names.get(did, did)

    for rid in sorted(removed):
        req = req_map.get(rid)
        who = f"{req.patient_name} ({rid})" if req else rid
        if rid in prev_map:
            a = prev_map[rid]
            lines.append(
                f"Removed: {who} — freed {dlabel(a.doctor_id)} {minutes_to_hhmm(a.start)}-{minutes_to_hhmm(a.end)}"
            )
        else:
            lines.append(f"Removed from Waiting List: {who}")

    for rid in sorted((set(prev_map) | set(next_map)) - removed):
        p = prev_map.get(rid)
        n = next_map.get(rid)
        req = req_map.get(rid)
        prio = PRIORITY_LABELS.get(req.priority, f"P{req.priority}") if req else ""
        label = f"{req.patient_name} ({rid}, {prio})" if req else rid
        if p is None and n is not None:
            lines.append(
                f"Booked: {label} -> {dlabel(n.doctor_id)} {minutes_to_hhmm(n.start)}-{minutes_to_hhmm(n.end)}"
            )
        elif p is not None and n is None:
            lines.append(
                f"Moved to Waiting List: {label} (was {dlabel(p.doctor_id)} "
                f"{minutes_to_hhmm(p.start)}-{minutes_to_hhmm(p.end)})"
            )
        elif p is not None and n is not None and (p.doctor_id != n.doctor_id or p.start != n.start):
            lines.append(
                f"Rescheduled: {label}: {dlabel(p.doctor_id)} {minutes_to_hhmm(p.start)}-{minutes_to_hhmm(p.end)} "
                f"-> {dlabel(n.doctor_id)} {minutes_to_hhmm(n.start)}-{minutes_to_hhmm(n.end)}"
            )

    return lines or ["No schedule changes needed."]


def select_repair_candidates(
    current: Schedule,
    doctors: list[Doctor],
    requests: list[Request],
    displaced_ids: set[str] | None = None,
    new_request_id: str | None = None,
    freed_skill: str | None = None,
    max_candidates: int = 8,
) -> list[str]:
    """Pick the small local set of requests that A* may place or shift."""
    req_map = {r.id: r for r in requests}
    prev_map = current.assigned_map()
    chosen: list[str] = []

    def add(rid: str) -> None:
        if rid in req_map and rid not in chosen:
            chosen.append(rid)

    if new_request_id:
        add(new_request_id)
    for rid in sorted(displaced_ids or set(), key=lambda r: (req_map[r].priority, r)):
        add(rid)

    wait_sorted = sorted(
        [rid for rid in current.waitlist if rid in req_map],
        key=lambda r: (
            0 if (freed_skill and req_map[r].skill_needed == freed_skill) else 1,
            req_map[r].priority,
            req_map[r].earliest,
            r,
        ),
    )
    for rid in wait_sorted:
        if len(chosen) >= max_candidates:
            break
        add(rid)

    target_skill = freed_skill or (req_map[new_request_id].skill_needed if new_request_id in req_map else None)
    if target_skill and len(chosen) < max_candidates:
        movable = [
            appt.request_id
            for appt in current.appointments
            if appt.request_id in req_map
            and req_map[appt.request_id].skill_needed == target_skill
            and (
                appt.start > req_map[appt.request_id].earliest
                or (new_request_id and req_map[new_request_id].priority < req_map[appt.request_id].priority)
            )
        ]
        movable.sort(key=lambda r: (-req_map[r].priority, -(prev_map[r].start - req_map[r].earliest), r))
        for rid in movable:
            if len(chosen) >= max_candidates:
                break
            add(rid)

    chosen.sort(key=lambda r: (req_map[r].priority, req_map[r].earliest, r))
    return chosen


def repair_schedule_astar(
    current: Schedule,
    doctors: list[Doctor],
    requests: list[Request],
    candidate_ids: list[str],
    use_heuristic: bool = True,
) -> Schedule:
    """Run A* search over local schedule modifications for `candidate_ids` (or UCS when `use_heuristic=False`)."""
    t0 = time.perf_counter()
    req_map = {r.id: r for r in requests}
    cand_set = set(candidate_ids)
    prev_map = current.assigned_map()

    fixed_appts = [a for a in current.appointments if a.request_id not in cand_set and a.request_id in req_map]
    fixed_waitlist = [rid for rid in current.waitlist if rid not in cand_set and rid in req_map]

    fixed_busy: dict[str, list[tuple[int, int]]] = {d.id: [] for d in doctors}
    for appt in fixed_appts:
        if appt.doctor_id in fixed_busy:
            fixed_busy[appt.doctor_id].append((appt.start, appt.end))

    raw_domains = build_domains(doctors, [req_map[rid] for rid in candidate_ids])
    domains: dict[str, list[tuple[str, int, int]]] = {}
    min_possible_cost: list[int] = []

    for rid in candidate_ids:
        req = req_map[rid]
        weight = PRIORITY_WEIGHTS.get(req.priority, 1)
        prev = prev_map.get(rid)
        options: list[tuple[str, int, int]] = []

        for doc_id, start in raw_domains[rid]:
            end = start + req.duration
            if any(start < fe and fs < end for fs, fe in fixed_busy[doc_id]):
                continue
            step_cost = weight * (start - req.earliest)
            if prev is not None and (prev.doctor_id != doc_id or prev.start != start):
                step_cost += MOVE_PENALTY + abs(start - prev.start)
            options.append((doc_id, start, step_cost))

        options.sort(key=lambda item: (item[2], item[1], item[0]))
        domains[rid] = options

        unserved_cost = UNSERVED_PENALTY.get(req.priority, 10000) + (MOVE_PENALTY if prev is not None else 0)
        min_possible_cost.append(min([opt[2] for opt in options] + [unserved_cost]))

    n = len(candidate_ids)
    suffix_lb = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix_lb[i] = suffix_lb[i + 1] + min_possible_cost[i]

    def h(idx: int) -> int:
        return suffix_lb[idx] if use_heuristic else 0

    counter = 0
    pq: list[tuple[int, int, int, int, tuple[tuple[str, str, int, int], ...]]] = [(h(0), 0, counter, 0, ())]
    nodes_expanded = 0
    best_placed: tuple[tuple[str, str, int, int], ...] = ()

    while pq:
        _, g_val, _, idx, placed = heapq.heappop(pq)
        if idx == n:
            best_placed = placed
            break

        nodes_expanded += 1
        rid = candidate_ids[idx]
        req = req_map[rid]
        prev = prev_map.get(rid)

        for doc_id, start, step_cost in domains[rid]:
            end = start + req.duration
            if any(p_doc == doc_id and start < p_end and p_start < end for _, p_doc, p_start, p_end in placed):
                continue
            new_g = g_val + step_cost
            counter += 1
            heapq.heappush(
                pq,
                (new_g + h(idx + 1), new_g, counter, idx + 1, placed + ((rid, doc_id, start, end),)),
            )

        unserved_cost = UNSERVED_PENALTY.get(req.priority, 10000) + (MOVE_PENALTY if prev is not None else 0)
        new_g = g_val + unserved_cost
        counter += 1
        heapq.heappush(pq, (new_g + h(idx + 1), new_g, counter, idx + 1, placed))

    new_appts = list(fixed_appts) + [
        Appointment(rid, doc_id, start, end) for rid, doc_id, start, end in best_placed
    ]
    placed_ids = {rid for rid, _, _, _ in best_placed}
    new_waitlist = list(fixed_waitlist) + [rid for rid in candidate_ids if rid not in placed_ids]

    return Schedule(
        appointments=new_appts,
        waitlist=new_waitlist,
        solve_time_ms=(time.perf_counter() - t0) * 1000.0,
        nodes_expanded=nodes_expanded,
        method="astar_repair" if use_heuristic else "ucs_repair",
    )
