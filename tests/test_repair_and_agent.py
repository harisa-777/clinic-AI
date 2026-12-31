from pathlib import Path

from planner import db
from planner.agent import apply_or_stage_decision, approve_pending, handle_event
from planner.models import Appointment, Doctor, Event, Request, Scenario, Schedule
from planner.repair_astar import repair_schedule_astar
from planner.validate import validate_schedule


def test_astar_matches_ucs_cost_and_expands_fewer_or_equal_nodes():
    doctors = [Doctor("D1", "Dr. Gen", "general", 0, 120)]
    requests = [
        Request("R1", "P1", "Consult", 20, "general", earliest=0, latest=80, priority=1, arrival=0),
        Request("R2", "P2", "Consult", 20, "general", earliest=0, latest=100, priority=2, arrival=0),
        Request("R3", "P3", "Consult", 20, "general", earliest=20, latest=120, priority=3, arrival=0),
        Request("R4", "P4", "Consult", 20, "general", earliest=40, latest=120, priority=2, arrival=0),
    ]
    current = Schedule(
        appointments=[
            Appointment("R2", "D1", 20, 40),
            Appointment("R3", "D1", 40, 60),
        ],
        waitlist=["R1", "R4"],
    )
    cands = ["R1", "R2", "R3", "R4"]

    astar_sched = repair_schedule_astar(current, doctors, requests, cands, use_heuristic=True)
    ucs_sched = repair_schedule_astar(current, doctors, requests, cands, use_heuristic=False)

    assert validate_schedule(astar_sched, doctors, requests) == []
    assert validate_schedule(ucs_sched, doctors, requests) == []
    assert len(astar_sched.appointments) == len(ucs_sched.appointments) == 4
    assert astar_sched.nodes_expanded <= ucs_sched.nodes_expanded


def test_agent_dry_run_approve_and_undo(tmp_path: Path):
    db_file = tmp_path / "agent.db"
    doctors = [Doctor("D1", "Dr. Gen", "general", 0, 60)]
    requests = [
        Request("R1", "P1", "Consult", 20, "general", earliest=0, latest=20, priority=2, arrival=0),
        Request("R2", "P2", "Consult", 20, "general", earliest=20, latest=40, priority=3, arrival=0),
        Request("R3", "P3", "Consult", 20, "general", earliest=0, latest=20, priority=1, arrival=5),
    ]
    scen = Scenario("tiny", "morning", "small", doctors, requests)
    initial = Schedule(
        appointments=[
            Appointment("R1", "D1", 0, 20),
            Appointment("R2", "D1", 20, 40),
        ],
        waitlist=["R3"],
        method="fcfs",
    )
    db.init_scenario(scen, db_path=db_file)
    db.save_schedule(initial, note="init", db_path=db_file, scenario=scen)

    decision = handle_event(scen, initial, Event(type="cancel", payload={"request_id": "R1"}))
    apply_or_stage_decision(decision, approve=False, db_path=db_file)

    still_initial = db.load_schedule(db_path=db_file)
    assert "R1" in still_initial.assigned_map()
    assert "R3" in still_initial.waitlist

    approved = approve_pending(db_path=db_file)
    assert approved is not None
    assert "R3" in approved.assigned_map()
    assert "R1" not in approved.assigned_map()
    after_scen = db.load_current_scenario(db_path=db_file)
    assert validate_schedule(approved, after_scen.doctors, after_scen.requests) == []

    restored = db.undo_last_schedule(db_path=db_file)
    assert restored is not None
    assert "R1" in restored.assigned_map()
    assert "R3" in restored.waitlist
    restored_scen = db.load_current_scenario(db_path=db_file)
    assert validate_schedule(restored, restored_scen.doctors, restored_scen.requests) == []


def test_agent_escalates_large_doctor_away_to_cpsat():
    doctors = [
        Doctor("D1", "Dr. 1", "general", 0, 120),
        Doctor("D2", "Dr. 2", "general", 0, 120),
    ]
    requests = [
        Request(f"R{i}", f"P{i}", "Consult", 20, "general", earliest=0, latest=120, priority=2, arrival=0)
        for i in range(5)
    ]
    scen = Scenario("away", "morning", "small", doctors, requests)
    initial = Schedule(
        appointments=[
            Appointment("R0", "D1", 0, 20),
            Appointment("R1", "D1", 20, 40),
            Appointment("R2", "D1", 40, 60),
            Appointment("R3", "D1", 60, 80),
            Appointment("R4", "D1", 80, 100),
        ],
        waitlist=[],
        method="cpsat",
    )
    decision = handle_event(scen, initial, Event(type="doctor_away", payload={"doctor_id": "D1", "from_min": 20}))
    assert decision.strategy == "cpsat_resolve"
    assert validate_schedule(
        decision.proposed_schedule, decision.updated_scenario.doctors, decision.updated_scenario.requests
    ) == []
    assert len(decision.proposed_schedule.appointments) == 5
