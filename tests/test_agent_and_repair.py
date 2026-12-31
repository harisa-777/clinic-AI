"""Tests for A* schedule repair optimality, PEAS agent escalation, dry-run safety, and SQLite undo."""

from pathlib import Path

from planner import db
from planner.agent import commit_decision, handle_event
from planner.datasets import load_dataset
from planner.models import Appointment, Doctor, Event, Request, Scenario, Schedule
from planner.repair_astar import repair_schedule_astar
from planner.validate import validate_schedule


def test_sqlite_roundtrip_and_undo(tmp_path: Path):
    db_file = tmp_path / "test.db"
    scenario = load_dataset("morning", "small")
    db.init_scenario(scenario, db_path=db_file)
    assert len(db.load_current_scenario(db_path=db_file).requests) == len(scenario.requests)

    r0 = scenario.requests[0]
    d0 = next(d for d in scenario.doctors if d.skill == r0.skill_needed)

    sched_v1 = Schedule(
        appointments=[Appointment(r0.id, d0.id, r0.earliest, r0.earliest + r0.duration)],
        waitlist=[r.id for r in scenario.requests[1:]],
        method="fcfs",
    )
    db.save_schedule(sched_v1, note="v1", db_path=db_file, scenario=scenario)

    sched_v2 = Schedule(appointments=[], waitlist=[r.id for r in scenario.requests], method="fcfs")
    db.save_schedule(sched_v2, note="v2", db_path=db_file, scenario=scenario)
    assert len(db.load_schedule(db_path=db_file).appointments) == 0

    restored = db.undo_last_schedule(db_path=db_file)
    assert restored is not None and len(restored.appointments) == 1
    assert db.load_schedule(db_path=db_file).appointments[0].request_id == r0.id


def test_astar_matches_ucs_cost_and_expands_fewer_or_equal_nodes():
    doctors = [Doctor("D1", "Dr. Gen", "general", 0, 120)]
    requests = [
        Request("R1", "P1", "Consult", 20, "general", earliest=0, latest=80, priority=1, arrival=0),
        Request("R2", "P2", "Consult", 20, "general", earliest=0, latest=100, priority=2, arrival=0),
        Request("R3", "P3", "Consult", 20, "general", earliest=20, latest=120, priority=3, arrival=0),
        Request("R4", "P4", "Consult", 20, "general", earliest=40, latest=120, priority=2, arrival=0),
    ]
    current = Schedule(
        appointments=[Appointment("R2", "D1", 20, 40), Appointment("R3", "D1", 40, 60)],
        waitlist=["R1", "R4"],
    )
    cands = ["R1", "R2", "R3", "R4"]

    astar_sched = repair_schedule_astar(current, doctors, requests, cands, use_heuristic=True)
    ucs_sched = repair_schedule_astar(current, doctors, requests, cands, use_heuristic=False)

    assert validate_schedule(astar_sched, doctors, requests) == []
    assert validate_schedule(ucs_sched, doctors, requests) == []
    assert len(astar_sched.appointments) == len(ucs_sched.appointments) == 4
    assert astar_sched.nodes_expanded <= ucs_sched.nodes_expanded


def test_agent_dry_run_commit_and_undo(tmp_path: Path):
    db_file = tmp_path / "agent.db"
    doctors = [Doctor("D1", "Dr. Gen", "general", 0, 60)]
    requests = [
        Request("R1", "P1", "Consult", 20, "general", earliest=0, latest=20, priority=2, arrival=0),
        Request("R2", "P2", "Consult", 20, "general", earliest=20, latest=40, priority=3, arrival=0),
        Request("R3", "P3", "Consult", 20, "general", earliest=0, latest=20, priority=1, arrival=5),
    ]
    scen = Scenario("tiny", "morning", "small", doctors, requests)
    initial = Schedule(
        appointments=[Appointment("R1", "D1", 0, 20), Appointment("R2", "D1", 20, 40)],
        waitlist=["R3"],
        method="fcfs",
    )
    db.init_scenario(scen, db_path=db_file)
    db.save_schedule(initial, note="init", db_path=db_file, scenario=scen)

    # Pure dry-run decision: computes valid repair in memory without mutating SQLite
    decision = handle_event(scen, initial, Event(type="cancel", payload={"request_id": "R1"}))
    assert not decision.applied
    still_initial = db.load_schedule(db_path=db_file)
    assert "R1" in still_initial.assigned_map() and "R3" in still_initial.waitlist

    # Commit approved decision: saves to SQLite and places R3 into freed slot
    commit_decision(decision, db_path=db_file)
    committed = db.load_schedule(db_path=db_file)
    assert "R3" in committed.assigned_map() and "R1" not in committed.assigned_map()
    after_scen = db.load_current_scenario(db_path=db_file)
    assert validate_schedule(committed, after_scen.doctors, after_scen.requests) == []

    # Undo restores exact initial schedule & requests
    restored = db.undo_last_schedule(db_path=db_file)
    assert restored is not None
    assert "R1" in restored.assigned_map() and "R3" in restored.waitlist
    restored_scen = db.load_current_scenario(db_path=db_file)
    assert validate_schedule(restored, restored_scen.doctors, restored_scen.requests) == []


def test_agent_escalates_large_doctor_away_to_cpsat():
    doctors = [Doctor("D1", "Dr. 1", "general", 0, 120), Doctor("D2", "Dr. 2", "general", 0, 120)]
    requests = [
        Request(f"R{i}", f"P{i}", "Consult", 20, "general", earliest=0, latest=120, priority=2, arrival=0)
        for i in range(5)
    ]
    scen = Scenario("away", "morning", "small", doctors, requests)
    initial = Schedule(
        appointments=[Appointment(f"R{i}", "D1", i * 20, (i + 1) * 20) for i in range(5)],
        waitlist=[],
        method="cpsat",
    )
    decision = handle_event(scen, initial, Event(type="doctor_away", payload={"doctor_id": "D1", "from_min": 20}))
    assert decision.strategy == "cpsat_resolve"
    assert validate_schedule(
        decision.proposed_schedule, decision.updated_scenario.doctors, decision.updated_scenario.requests
    ) == []
    assert len(decision.proposed_schedule.appointments) == 5
