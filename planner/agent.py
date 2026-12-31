"""PEAS goal/utility-based scheduling agent: perceive events, decide repair vs re-solve, propose/approve/undo."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from planner import db
from planner.cpsat_solver import solve_cpsat
from planner.models import Appointment, Doctor, Event, Request, Scenario, Schedule
from planner.repair_astar import format_diff, repair_schedule_astar, select_repair_candidates
from planner.validate import validate_schedule

PEAS_SPEC: dict[str, str] = {
    "Performance": "Minimise missed appointments (especially urgent), patient wait time, and rescheduling disruption.",
    "Environment": "Clinic appointment day: dynamic, partially observable (unannounced cancellations & walk-ins), discrete 5-min slots.",
    "Actuators": "Propose schedule diff (dry-run), apply approved schedule to SQLite, undo to previous snapshot, export .ics.",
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
    applied: bool


def handle_event(
    scenario: Scenario,
    current_schedule: Schedule,
    event: Event,
    disruption_threshold: int = LARGE_DISRUPTION_THRESHOLD,
) -> AgentDecision:
    """Perceive an event, choose A* local repair vs CP-SAT re-solve, and return a validated proposal."""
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
        working_sched = Schedule(
            appointments=[a for a in current_schedule.appointments if a.request_id != rid],
            waitlist=[w for w in current_schedule.waitlist if w != rid],
            method=current_schedule.method,
        )
        candidates = select_repair_candidates(
            working_sched, doctors, requests, freed_skill=target_req.skill_needed
        )
        proposed = repair_schedule_astar(working_sched, doctors, requests, candidates)
        strategy = "astar_repair"

    elif event.type == "walk_in":
        new_req = Request(**event.payload["request"])
        requests.append(new_req)
        working_sched = Schedule(
            appointments=list(current_schedule.appointments),
            waitlist=list(current_schedule.waitlist) + [new_req.id],
            method=current_schedule.method,
        )
        candidates = select_repair_candidates(
            working_sched, doctors, requests, new_request_id=new_req.id
        )
        proposed = repair_schedule_astar(working_sched, doctors, requests, candidates)
        strategy = "astar_repair"

    elif event.type == "doctor_away":
        doc_id = str(event.payload["doctor_id"])
        from_min = int(event.payload.get("from_min", 0))
        doc = next((d for d in doctors if d.id == doc_id), None)
        if doc is None:
            raise ValueError(f"Doctor '{doc_id}' not found.")
        doc.shift_end = min(doc.shift_end, from_min)

        displaced = {
            a.request_id
            for a in current_schedule.appointments
            if a.doctor_id == doc_id and a.end > doc.shift_end
        }
        working_sched = Schedule(
            appointments=[a for a in current_schedule.appointments if a.request_id not in displaced],
            waitlist=list(current_schedule.waitlist) + sorted(displaced),
            method=current_schedule.method,
        )

        if len(displaced) > disruption_threshold:
            proposed = solve_cpsat(doctors, requests, time_limit_s=5.0, previous=current_schedule)
            strategy = "cpsat_resolve"
        else:
            candidates = select_repair_candidates(
                working_sched, doctors, requests, displaced_ids=displaced
            )
            proposed = repair_schedule_astar(working_sched, doctors, requests, candidates)
            strategy = "astar_repair"
    else:
        raise ValueError(f"Unsupported event type '{event.type}'.")

    updated_scenario = Scenario(
        name=scenario.name,
        shift=scenario.shift,
        size=scenario.size,
        doctors=doctors,
        requests=requests,
    )
    violations = validate_schedule(proposed, doctors, requests)
    if violations:
        raise RuntimeError(f"Agent produced invalid schedule: {violations}")

    diff_lines = format_diff(
        current_schedule,
        proposed,
        scenario.requests + requests,
        doctors=doctors,
        removed_ids=removed_ids,
    )
    return AgentDecision(
        event=event,
        strategy=strategy,
        proposed_schedule=proposed,
        updated_scenario=updated_scenario,
        diff_lines=diff_lines,
        applied=False,
    )


def apply_or_stage_decision(
    decision: AgentDecision,
    approve: bool = False,
    db_path: str | Path = db.DEFAULT_DB_PATH,
) -> AgentDecision:
    """Either stage a dry-run proposal in SQLite or commit the update immediately."""
    note = f"{decision.event.type}:{decision.strategy}"
    if not approve:
        db.stage_pending_proposal(
            decision.updated_scenario,
            decision.proposed_schedule,
            decision.event,
            note=note,
            diff_lines=decision.diff_lines,
            db_path=db_path,
        )
        return decision

    db.commit_state(
        decision.updated_scenario,
        decision.proposed_schedule,
        note=note,
        event=decision.event,
        db_path=db_path,
    )
    decision.applied = True
    return decision


def approve_pending(db_path: str | Path = db.DEFAULT_DB_PATH) -> Schedule | None:
    """Apply the currently staged dry-run proposal in SQLite."""
    data = db.load_pending_proposal(db_path=db_path)
    if data is None:
        return None

    sched = Schedule(
        appointments=[Appointment(**a) for a in data["appointments"]],
        waitlist=list(data["waitlist"]),
        method=data.get("method", ""),
    )
    scenario = Scenario.from_dict(data["scenario"])
    ev_dict = data.get("event")
    ev = Event(type=ev_dict["type"], payload=ev_dict["payload"]) if ev_dict else None
    db.commit_state(scenario, sched, note=data.get("note", "approved"), event=ev, db_path=db_path)
    return sched
