"""Tests for time helpers, 9 static datasets, hard-constraint validator, FCFS baseline, metrics, and CSP solvers."""

from planner.backtracking import solve_backtracking
from planner.cpsat_solver import solve_cpsat
from planner.datasets import list_dataset_keys, load_dataset, load_scenario
from planner.fcfs import solve_fcfs
from planner.metrics import compute_metrics
from planner.models import (
    Appointment,
    Doctor,
    Request,
    Schedule,
    hhmm_to_minutes,
    minutes_to_ampm,
    minutes_to_hhmm,
)
from planner.validate import validate_schedule


def _sample_setup() -> tuple[list[Doctor], list[Request]]:
    doctors = [
        Doctor(id="D1", name="Dr. A", skill="general", shift_start=0, shift_end=120),
        Doctor(id="D2", name="Dr. B", skill="dental", shift_start=30, shift_end=120),
    ]
    requests = [
        Request("R1", "Ali", "General", 15, "general", earliest=0, latest=60, priority=1, arrival=0),
        Request("R2", "Sara", "General", 15, "general", earliest=0, latest=60, priority=3, arrival=5),
    ]
    return doctors, requests


def test_time_conversions():
    assert minutes_to_hhmm(0) == "09:00"
    assert minutes_to_hhmm(90) == "10:30"
    assert minutes_to_hhmm(480) == "17:00"
    assert minutes_to_ampm(0) == "09:00 AM"
    assert minutes_to_ampm(240) == "01:00 PM"
    assert hhmm_to_minutes("09:00") == 0
    assert hhmm_to_minutes("13:15") == 255


def test_all_nine_static_datasets_exist_and_load():
    keys = list_dataset_keys()
    assert len(keys) == 9
    for shift, size, path in keys:
        assert path.exists()
        scen = load_dataset(shift, size)
        assert scen.shift == shift and scen.size == size
        assert len(scen.doctors) >= 3 and len(scen.requests) >= 15
        assert load_scenario(path).to_dict() == scen.to_dict()


def test_validator_catches_each_hard_constraint():
    doctors, requests = _sample_setup()

    good = Schedule([Appointment("R1", "D1", 0, 15), Appointment("R2", "D1", 15, 30)])
    assert validate_schedule(good, doctors, requests) == []

    overlap = Schedule([Appointment("R1", "D1", 0, 15), Appointment("R2", "D1", 10, 25)])
    assert any("Overlap" in v for v in validate_schedule(overlap, doctors, requests))

    wrong_skill = Schedule([Appointment("R1", "D2", 30, 45)], waitlist=["R2"])
    assert any("Skill mismatch" in v for v in validate_schedule(wrong_skill, doctors, requests))

    outside_window = Schedule([Appointment("R1", "D1", 50, 65)], waitlist=["R2"])
    assert any("Window violation" in v for v in validate_schedule(outside_window, doctors, requests))

    outside_shift = Schedule([Appointment("R1", "D1", 110, 125)], waitlist=["R2"])
    assert any("Shift violation" in v for v in validate_schedule(outside_shift, doctors, requests))


def test_fcfs_passes_validator_on_all_nine_datasets():
    for _, _, path in list_dataset_keys():
        scenario = load_scenario(path)
        sched = solve_fcfs(scenario.doctors, scenario.requests)
        assert validate_schedule(sched, scenario.doctors, scenario.requests) == []


def test_metrics_wait_and_reschedule_cost():
    _, requests = _sample_setup()
    s1 = Schedule([Appointment("R1", "D1", 10, 25), Appointment("R2", "D1", 25, 40)])
    s2 = Schedule([Appointment("R1", "D1", 10, 25), Appointment("R2", "D1", 35, 50)])
    m = compute_metrics(s2, requests, previous=s1)
    assert m.served == 2 and m.missed == 0
    assert m.urgent_avg_wait_min == 10.0
    assert m.moves == 1 and m.minutes_shifted == 10


def test_csp_solvers_pass_validator():
    for shift, size in [("morning", "small"), ("half_day", "medium"), ("full_day", "medium")]:
        scen = load_dataset(shift=shift, size=size)
        bt = solve_backtracking(scen.doctors, scen.requests, time_limit_s=2.0)
        cp = solve_cpsat(scen.doctors, scen.requests, time_limit_s=3.0)
        assert validate_schedule(bt, scen.doctors, scen.requests) == []
        assert validate_schedule(cp, scen.doctors, scen.requests) == []


def test_csp_beats_fcfs_on_urgent_priority_and_tight_windows():
    doctors = [Doctor(id="D1", name="Dr. General", skill="general", shift_start=0, shift_end=60)]
    requests = [
        Request("R_routine", "Routine Pat", "Consult", 20, "general", earliest=0, latest=60, priority=3, arrival=0),
        Request("R_urgent", "Urgent Pat", "Consult", 20, "general", earliest=0, latest=20, priority=1, arrival=5),
    ]

    fcfs_sched = solve_fcfs(doctors, requests)
    bt_sched = solve_backtracking(doctors, requests)
    cp_sched = solve_cpsat(doctors, requests)

    assert validate_schedule(fcfs_sched, doctors, requests) == []
    assert validate_schedule(bt_sched, doctors, requests) == []
    assert validate_schedule(cp_sched, doctors, requests) == []

    fcfs_m = compute_metrics(fcfs_sched, requests)
    assert fcfs_m.missed == 1 and fcfs_m.urgent_missed == 1
    assert compute_metrics(bt_sched, requests).served == 2
    assert compute_metrics(cp_sched, requests).served == 2


def test_mrv_fc_expands_fewer_nodes_than_plain_backtracking():
    doctors = [Doctor(id="D1", name="Dr. General", skill="general", shift_start=0, shift_end=90)]
    requests = [
        Request("R1", "P1", "Consult", 20, "general", earliest=0, latest=90, priority=3, arrival=0),
        Request("R2", "P2", "Consult", 20, "general", earliest=0, latest=90, priority=3, arrival=5),
        Request("R3", "P3", "Consult", 20, "general", earliest=0, latest=25, priority=1, arrival=10),
        Request("R4", "P4", "Consult", 20, "general", earliest=20, latest=45, priority=2, arrival=10),
    ]
    with_mrv = solve_backtracking(doctors, requests, use_mrv_fc=True)
    without_mrv = solve_backtracking(doctors, requests, use_mrv_fc=False)

    assert validate_schedule(with_mrv, doctors, requests) == []
    assert validate_schedule(without_mrv, doctors, requests) == []
    assert with_mrv.nodes_expanded < without_mrv.nodes_expanded
