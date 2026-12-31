from planner.datasets import list_dataset_keys, load_scenario
from planner.fcfs import solve_fcfs
from planner.metrics import compute_metrics
from planner.models import Appointment, Doctor, Request, Schedule
from planner.validate import validate_schedule


def _sample_setup():
    doctors = [
        Doctor(id="D1", name="Dr. A", skill="general", shift_start=0, shift_end=120),
        Doctor(id="D2", name="Dr. B", skill="dental", shift_start=30, shift_end=120),
    ]
    requests = [
        Request("R1", "Ali", "General", 15, "general", earliest=0, latest=60, priority=1, arrival=0),
        Request("R2", "Sara", "General", 15, "general", earliest=0, latest=60, priority=3, arrival=5),
    ]
    return doctors, requests


def test_validator_catches_each_hard_constraint():
    doctors, requests = _sample_setup()

    good = Schedule(
        appointments=[
            Appointment("R1", "D1", 0, 15),
            Appointment("R2", "D1", 15, 30),
        ]
    )
    assert validate_schedule(good, doctors, requests) == []

    overlap = Schedule(
        appointments=[
            Appointment("R1", "D1", 0, 15),
            Appointment("R2", "D1", 10, 25),
        ]
    )
    assert any("Overlap" in v for v in validate_schedule(overlap, doctors, requests))

    wrong_skill = Schedule(
        appointments=[Appointment("R1", "D2", 30, 45)],
        waitlist=["R2"],
    )
    assert any("Skill mismatch" in v for v in validate_schedule(wrong_skill, doctors, requests))

    outside_window = Schedule(
        appointments=[Appointment("R1", "D1", 50, 65)],
        waitlist=["R2"],
    )
    assert any("Window violation" in v for v in validate_schedule(outside_window, doctors, requests))

    outside_shift = Schedule(
        appointments=[Appointment("R1", "D1", 110, 125)],
        waitlist=["R2"],
    )
    assert any("Shift violation" in v for v in validate_schedule(outside_shift, doctors, requests))


def test_fcfs_passes_validator_on_all_nine_datasets():
    for _, _, path in list_dataset_keys():
        scenario = load_scenario(path)
        sched = solve_fcfs(scenario.doctors, scenario.requests)
        assert validate_schedule(sched, scenario.doctors, scenario.requests) == []


def test_metrics_wait_and_reschedule_cost():
    _, requests = _sample_setup()
    s1 = Schedule(
        appointments=[
            Appointment("R1", "D1", 10, 25),
            Appointment("R2", "D1", 25, 40),
        ]
    )
    s2 = Schedule(
        appointments=[
            Appointment("R1", "D1", 10, 25),
            Appointment("R2", "D1", 35, 50),
        ]
    )
    m = compute_metrics(s2, requests, previous=s1)
    assert m.served == 2
    assert m.missed == 0
    assert m.urgent_avg_wait_min == 10.0
    assert m.moves == 1
    assert m.minutes_shifted == 10
