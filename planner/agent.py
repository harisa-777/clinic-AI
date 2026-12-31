"""PEAS goal/utility-based scheduling agent: perceive events, decide repair vs re-solve, dry-run & commit."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from planner import db
from planner.cpsat_solver import solve_cpsat
from planner.models import Doctor, Event, Request, Scenario, Schedule
from planner.repair_astar import format_diff, repair_schedule_astar, select_repair_candidates
from planner.validate import validate_schedule

PEAS_SPEC: dict[str, str] = {
    "Performance": "Minimise missed appointments (especially urgent), patient wait time, and rescheduling disruption.",
    "Environment": "Clinic appointment day: dynamic, partially observable (unannounced cancellations & walk-ins), discrete 5-min slots.",
    "Actuators": "Compute dry-run schedule diff, commit validated schedule to SQLite, undo to previous snapshot, export .ics.",
    "Sensors": "Event stream (cancel, walk_in, doctor_away), current SQLite schedule, waitlist, and doctor shifts.",
}

LARGE_DISRUPTION_THRESHOLD = 3


@dataclass
class AgentDecision:
    event: Event
    strategy: str  # "astar_repair" or "cpsat_resolve"
    proposed_schedule: Schedule
    updated_scenario: Scenario
    diff_lines: list[str]
    applied: bool = False


def handle_event(
    scenario: Scenario,
    current_schedule: Schedule,
    event: Event,
    disruption_threshold: int = LARGE_DISRUPTION_THRESHOLD,
) -> AgentDecision:
    """Perceive an event, choose A* local repair vs CP-SAT re-solve, and return a validated dry-run decision."""
    doctors = [Doctor(**d.__dict__) for d in scenario.doctors]
    requests = [Request(**r.__dict__) for r in scenario.requests]
    removed_ids: set[str] = set()

    if event.type == "cancel":
        rid = str(event.payload["request_id"])
        target_req = next((r for r in requests if r.id == rid), None)
        if target_req is None:
            raise ValueError(f"Request '{rid}' not found.")
        removed_ids.add(rid)
        requests = [r for r in requests if r.id != rid]
        working = Schedule(
            appointments=[a for a in current_schedule.appointments if a.request_id != rid],
            waitlist=[w for w in current_schedule.waitlist if w != rid],
            method=current_schedule.method,
        )
        candidates = select_repair_candidates(working, doctors, requests, freed_skill=target_req.skill_needed)
        proposed = repair_schedule_astar(working, doctors, requests, candidates)
        strategy = "astar_repair"

    elif event.type == "walk_in":
        new_req = Request(**event.payload["request"])
        requests.append(new_req)
        working = Schedule(
            appointments=list(current_schedule.appointments),
            waitlist=list(current_schedule.waitlist) + [new_req.id],
            method=current_schedule.method,
        )
        candidates = select_repair_candidates(working, doctors, requests, new_request_id=new_req.id)
        proposed = repair_schedule_astar(working, doctors, requests, candidates)
        strategy = "astar_repair"

    elif event.type == "doctor_away":
        doc_id = str(event.payload["doctor_id"])
        from_min = int(event.payload.get("from_min", 0))
        doc = next((d for d in doctors if d.id == doc_id), None)
        if doc is None:
            raise ValueError(f"Doctor '{doc_id}' not found.")
        doc.shift_end = max(doc.shift_start, min(doc.shift_end, from_min))

        displaced = {
            a.request_id for a in current_schedule.appointments if a.doctor_id == doc_id and a.end > doc.shift_end
        }
        working = Schedule(
            appointments=[a for a in current_schedule.appointments if a.request_id not in displaced],
            waitlist=list(current_schedule.waitlist) + sorted(displaced),
            method=current_schedule.method,
        )

        if len(displaced) > disruption_threshold:
            proposed = solve_cpsat(doctors, requests, time_limit_s=5.0, previous=current_schedule)
            strategy = "cpsat_resolve"
        else:
            candidates = select_repair_candidates(working, doctors, requests, displaced_ids=displaced)
            proposed = repair_schedule_astar(working, doctors, requests, candidates)
            strategy = "astar_repair"
    else:
        raise ValueError(f"Unsupported event type '{event.type}'.")

    updated_scenario = Scenario(scenario.name, scenario.shift, scenario.size, doctors, requests)
    violations = validate_schedule(proposed, doctors, requests)
    if violations:
        raise RuntimeError(f"Agent produced invalid schedule: {violations}")

    diff_lines = format_diff(
        current_schedule, proposed, scenario.requests + requests, doctors=doctors, removed_ids=removed_ids
    )
    return AgentDecision(event, strategy, proposed, updated_scenario, diff_lines, applied=False)


def commit_decision(
    decision: AgentDecision,
    db_path: str | Path = db.DEFAULT_DB_PATH,
) -> AgentDecision:
    """Persist an approved AgentDecision into SQLite (recording an undo snapshot)."""
    db.commit_state(
        decision.updated_scenario,
        decision.proposed_schedule,
        note=f"{decision.event.type}:{decision.strategy}",
        event=decision.event,
        db_path=db_path,
    )
    decision.applied = True
    return decision
