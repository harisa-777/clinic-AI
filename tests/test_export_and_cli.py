from pathlib import Path

from icalendar import Calendar
from typer.testing import CliRunner

from planner import db
from planner.cli import app
from planner.cpsat_solver import solve_cpsat
from planner.datasets import dataset_path, load_dataset
from planner.ics_export import export_schedule_ics

runner = CliRunner()


def test_ics_export_produces_valid_calendar_events(tmp_path: Path):
    scen = load_dataset("morning", "small")
    sched = solve_cpsat(scen.doctors, scen.requests, time_limit_s=2.0)

    out_all = export_schedule_ics(sched, scen.doctors, scen.requests, tmp_path / "all.ics")
    cal_all = Calendar.from_ical(out_all.read_bytes())
    vevents_all = [c for c in cal_all.walk() if c.name == "VEVENT"]
    assert len(vevents_all) == len(sched.appointments)

    out_d1 = export_schedule_ics(sched, scen.doctors, scen.requests, tmp_path / "d1.ics", doctor_id="D1")
    cal_d1 = Calendar.from_ical(out_d1.read_bytes())
    vevents_d1 = [c for c in cal_d1.walk() if c.name == "VEVENT"]
    expected_d1 = sum(1 for a in sched.appointments if a.doctor_id == "D1")
    assert len(vevents_d1) == expected_d1


def test_cli_end_to_end_load_solve_cancel_save_and_undo(tmp_path: Path):
    db_file = tmp_path / "cli.db"
    ics_file = tmp_path / "out.ics"
    scen_file = dataset_path("morning", "small")

    r1 = runner.invoke(app, ["datasets"])
    assert r1.exit_code == 0 and "full_day_medium" in r1.stdout

    r2 = runner.invoke(app, ["solve", "--input", str(scen_file), "--method", "cpsat", "--db", str(db_file)])
    assert r2.exit_code == 0

    booked = db.load_schedule(db_path=db_file).appointments
    assert len(booked) > 0
    victim_id = booked[0].request_id

    # Immediate save on cancel/delete
    r3 = runner.invoke(app, ["cancel", "--id", victim_id, "--db", str(db_file)])
    assert r3.exit_code == 0 and "SAVED" in r3.stdout
    assert victim_id not in db.load_schedule(db_path=db_file).assigned_map()

    # Undo restores deleted patient
    r4 = runner.invoke(app, ["undo", "--db", str(db_file)])
    assert r4.exit_code == 0
    assert victim_id in db.load_schedule(db_path=db_file).assigned_map()

    r5 = runner.invoke(app, ["export", "--out", str(ics_file), "--db", str(db_file)])
    assert r5.exit_code == 0 and ics_file.exists()
