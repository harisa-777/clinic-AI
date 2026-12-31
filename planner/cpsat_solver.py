"""OR-Tools CP-SAT scheduler (explored tool #1)."""

from __future__ import annotations

import time

from ortools.sat.python import cp_model

from planner.backtracking import UNSERVED_PENALTY
from planner.metrics import PRIORITY_WEIGHTS
from planner.models import SLOT_MINUTES, Appointment, Doctor, Request, Schedule


def solve_cpsat(
    doctors: list[Doctor],
    requests: list[Request],
    time_limit_s: float = 10.0,
    previous: Schedule | None = None,
    move_penalty: int = 120,
) -> Schedule:
    """Solve clinic scheduling with one optional interval per compatible (request, doctor).

    Start times are snapped to 5-minute slot units so the model stays compact and solves
    even 100+ request days in milliseconds.
    """
    t0 = time.perf_counter()
    model = cp_model.CpModel()
    prev_map = previous.assigned_map() if previous else {}

    # Work in 5-minute slot integers so start times are automatically slot-aligned
    doc_assign_vars: dict[tuple[str, str], tuple[cp_model.IntVar, cp_model.IntVar]] = {}
    doctor_intervals: dict[str, list[cp_model.IntervalVar]] = {d.id: [] for d in doctors}
    objective_terms: list[cp_model.LinearExpr] = []

    for req in requests:
        dur_slots = req.duration // SLOT_MINUTES
        earliest_slot = req.earliest // SLOT_MINUTES
        weight = PRIORITY_WEIGHTS.get(req.priority, 1) * SLOT_MINUTES
        prev_appt = prev_map.get(req.id)
        req_lits: list[cp_model.IntVar] = []

        for doc in doctors:
            if doc.skill != req.skill_needed:
                continue
            low_min = max(req.earliest, doc.shift_start)
            high_min = min(req.latest, doc.shift_end) - req.duration
            if high_min < low_min:
                continue

            low_slot = low_min // SLOT_MINUTES
            high_slot = high_min // SLOT_MINUTES

            lit = model.new_bool_var(f"use_{req.id}_{doc.id}")
            start_slot = model.new_int_var(low_slot, high_slot, f"s_{req.id}_{doc.id}")
            end_slot = model.new_int_var(
                low_slot + dur_slots, high_slot + dur_slots, f"e_{req.id}_{doc.id}"
            )
            model.add(end_slot == start_slot + dur_slots)
            interval = model.new_optional_interval_var(
                start_slot, dur_slots, end_slot, lit, f"iv_{req.id}_{doc.id}"
            )

            doc_assign_vars[(req.id, doc.id)] = (lit, start_slot)
            doctor_intervals[doc.id].append(interval)
            req_lits.append(lit)

            # Wait cost = weight * (start_slot - earliest_slot) when lit == 1
            wait_slots = model.new_int_var(0, high_slot - earliest_slot, f"w_{req.id}_{doc.id}")
            model.add(wait_slots == start_slot - earliest_slot).only_enforce_if(lit)
            model.add(wait_slots == 0).only_enforce_if(lit.negated())
            objective_terms.append(weight * wait_slots)

            if prev_appt is not None:
                prev_slot = prev_appt.start // SLOT_MINUTES
                if prev_appt.doctor_id != doc.id:
                    # Switching doctor incurs move_penalty + shift distance
                    shift_slots = model.new_int_var(0, 200, f"sh_{req.id}_{doc.id}")
                    diff = model.new_int_var(-200, 200, f"df_{req.id}_{doc.id}")
                    model.add(diff == start_slot - prev_slot).only_enforce_if(lit)
                    model.add(diff == 0).only_enforce_if(lit.negated())
                    model.add_abs_equality(shift_slots, diff)
                    objective_terms.append(move_penalty * lit + SLOT_MINUTES * shift_slots)
                else:
                    moved = model.new_bool_var(f"mv_{req.id}_{doc.id}")
                    model.add(start_slot != prev_slot).only_enforce_if([lit, moved])
                    model.add(start_slot == prev_slot).only_enforce_if([lit, moved.negated()])
                    model.add(moved == 0).only_enforce_if(lit.negated())

                    shift_slots = model.new_int_var(0, 200, f"sh_{req.id}_{doc.id}")
                    diff = model.new_int_var(-200, 200, f"df_{req.id}_{doc.id}")
                    model.add(diff == start_slot - prev_slot).only_enforce_if(lit)
                    model.add(diff == 0).only_enforce_if(lit.negated())
                    model.add_abs_equality(shift_slots, diff)
                    objective_terms.append(move_penalty * moved + SLOT_MINUTES * shift_slots)

        unserved = model.new_bool_var(f"unserved_{req.id}")
        model.add(sum(req_lits) + unserved == 1)
        miss_cost = UNSERVED_PENALTY.get(req.priority, 800) + (move_penalty if prev_appt else 0)
        objective_terms.append(miss_cost * unserved)

    for doc in doctors:
        if doctor_intervals[doc.id]:
            model.add_no_overlap(doctor_intervals[doc.id])

    model.minimize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_search_workers = 1
    status = solver.solve(model)

    appointments: list[Appointment] = []
    waitlist: list[str] = []

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for req in requests:
            placed = False
            for doc in doctors:
                pair = doc_assign_vars.get((req.id, doc.id))
                if pair is not None and solver.boolean_value(pair[0]):
                    start_min = int(solver.value(pair[1])) * SLOT_MINUTES
                    appointments.append(
                        Appointment(
                            request_id=req.id,
                            doctor_id=doc.id,
                            start=start_min,
                            end=start_min + req.duration,
                        )
                    )
                    placed = True
                    break
            if not placed:
                waitlist.append(req.id)
    else:
        waitlist = [r.id for r in requests]

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return Schedule(
        appointments=appointments,
        waitlist=waitlist,
        solve_time_ms=elapsed_ms,
        nodes_expanded=int(solver.num_branches),
        method="cpsat",
    )
