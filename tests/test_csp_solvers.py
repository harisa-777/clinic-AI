from planner.backtracking import solve_backtracking
from planner.cpsat_solver import solve_cpsat
from planner.datasets import load_dataset
from planner.fcfs import solve_fcfs
from planner.metrics import compute_metrics
from planner.models import Doctor, Request
from planner.validate import validate_schedule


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
    bt_m = compute_metrics(bt_sched, requests)
    cp_m = compute_metrics(cp_sched, requests)

    assert fcfs_m.missed == 1 and fcfs_m.urgent_missed == 1
    assert bt_m.missed == 0 and bt_m.served == 2
    assert cp_m.missed == 0 and cp_m.served == 2


def test_mrv_fc_expands_fewer_or_equal_nodes_than_plain_backtracking():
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
