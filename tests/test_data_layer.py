from pathlib import Path

from planner import db
from planner.datasets import list_dataset_keys, load_dataset, load_scenario
from planner.models import Appointment, Schedule, hhmm_to_minutes, minutes_to_hhmm


def test_time_conversions():
    assert minutes_to_hhmm(0) == "09:00"
    assert minutes_to_hhmm(90) == "10:30"
    assert minutes_to_hhmm(480) == "17:00"
    assert hhmm_to_minutes("09:00") == 0
    assert hhmm_to_minutes("13:15") == 255


def test_all_nine_static_datasets_exist_and_roundtrip():
    keys = list_dataset_keys()
    assert len(keys) == 9
    for shift, size, path in keys:
        assert path.exists(), f"Missing static dataset {path}"
        scen = load_dataset(shift, size)
        assert scen.shift == shift
        assert scen.size == size
        assert len(scen.doctors) >= 3
        assert len(scen.requests) >= 15
        assert load_scenario(path).to_dict() == scen.to_dict()


def test_sqlite_roundtrip_and_undo(tmp_path: Path):
    db_file = tmp_path / "test.db"
    scenario = load_dataset("morning", "small")
    db.init_scenario(scenario, db_path=db_file)

    loaded_scen = db.load_current_scenario(db_path=db_file)
    assert len(loaded_scen.doctors) == len(scenario.doctors)
    assert len(loaded_scen.requests) == len(scenario.requests)

    r0 = scenario.requests[0]
    d0 = next(d for d in scenario.doctors if d.skill == r0.skill_needed)

    sched_v1 = Schedule(
        appointments=[Appointment(request_id=r0.id, doctor_id=d0.id, start=r0.earliest, end=r0.earliest + r0.duration)],
        waitlist=[r.id for r in scenario.requests[1:]],
        method="fcfs",
    )
    db.save_schedule(sched_v1, note="v1", db_path=db_file, scenario=scenario)

    sched_v2 = Schedule(appointments=[], waitlist=[r.id for r in scenario.requests], method="fcfs")
    db.save_schedule(sched_v2, note="v2", db_path=db_file, scenario=scenario)
    assert len(db.load_schedule(db_path=db_file).appointments) == 0

    restored = db.undo_last_schedule(db_path=db_file)
    assert restored is not None
    assert len(restored.appointments) == 1
    assert db.load_schedule(db_path=db_file).appointments[0].request_id == r0.id
