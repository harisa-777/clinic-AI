"""Tests for .ics calendar export, Typer CLI workflow, and Starlette web server persistence."""

from dataclasses import asdict
import json
from pathlib import Path

from icalendar import Calendar
from typer.testing import CliRunner

from planner import db
from planner.agent import commit_decision, handle_event
from planner.cli import app
from planner.cpsat_solver import solve_cpsat
from planner.datasets import dataset_path, load_dataset
from planner.ics_export import export_schedule_ics
from planner.models import Event, Request
from planner.server import WEB_DIR, build_clinic_payload, create_app

runner = CliRunner()


def test_ics_export_produces_valid_calendar_events(tmp_path: Path):
    scen = load_dataset("morning", "small")
    sched = solve_cpsat(scen.doctors, scen.requests, time_limit_s=2.0)

    out_all = export_schedule_ics(sched, scen.doctors, scen.requests, tmp_path / "all.ics")
    cal_all = Calendar.from_ical(out_all.read_bytes())
    assert len([c for c in cal_all.walk() if c.name == "VEVENT"]) == len(sched.appointments)

    out_d1 = export_schedule_ics(sched, scen.doctors, scen.requests, tmp_path / "d1.ics", doctor_id="D1")
    cal_d1 = Calendar.from_ical(out_d1.read_bytes())
    expected_d1 = sum(1 for a in sched.appointments if a.doctor_id == "D1")
    assert len([c for c in cal_d1.walk() if c.name == "VEVENT"]) == expected_d1


def test_cli_end_to_end_solve_dryrun_cancel_undo_and_export(tmp_path: Path):
    db_file = tmp_path / "cli.db"
    ics_file = tmp_path / "out.ics"
    scen_file = dataset_path("morning", "small")

    r_solve = runner.invoke(app, ["solve", "--input", str(scen_file), "--method", "cpsat", "--db", str(db_file)])
    assert r_solve.exit_code == 0

    booked = db.load_schedule(db_path=db_file).appointments
    victim_id = booked[0].request_id

    # Dry-run previews diff without modifying SQLite
    r_dry = runner.invoke(app, ["cancel", "--id", victim_id, "--dry-run", "--db", str(db_file)])
    assert r_dry.exit_code == 0 and "DRY-RUN" in r_dry.stdout
    assert victim_id in db.load_schedule(db_path=db_file).assigned_map()

    # Normal cancel saves immediately
    r_cancel = runner.invoke(app, ["cancel", "--id", victim_id, "--db", str(db_file)])
    assert r_cancel.exit_code == 0 and "SAVED" in r_cancel.stdout
    assert victim_id not in db.load_schedule(db_path=db_file).assigned_map()

    # Undo restores cancelled appointment
    r_undo = runner.invoke(app, ["undo", "--db", str(db_file)])
    assert r_undo.exit_code == 0
    assert victim_id in db.load_schedule(db_path=db_file).assigned_map()

    r_exp = runner.invoke(app, ["export", "--out", str(ics_file), "--db", str(db_file)])
    assert r_exp.exit_code == 0 and ics_file.exists()


def test_web_assets_and_immediate_add_delete_persistence(tmp_path: Path):
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in index_html and '<dialog id="book-dialog"' in index_html
    assert (WEB_DIR / "styles.css").exists() and (WEB_DIR / "app.js").exists()

    db_file = tmp_path / "web.db"
    scen = load_dataset("full_day", "small")
    sched = solve_cpsat(scen.doctors, scen.requests, time_limit_s=2.0)
    db.init_scenario(scen, db_path=db_file)
    db.save_schedule(sched, note="init", db_path=db_file, scenario=scen)

    payload = build_clinic_payload(db_path=db_file)
    assert payload["horizon_minutes"] == 480 and len(payload["datasets"]) == 9
    initial_total = payload["kpis"]["total_requests"]

    new_req = Request("P-999", "Test Patient", "General Consult", 20, "general", 60, 180, 1, 60)
    dec_add = handle_event(
        db.load_current_scenario(db_file),
        db.load_schedule(db_file),
        Event(type="walk_in", payload={"request": asdict(new_req)}),
    )
    commit_decision(dec_add, db_path=db_file)
    after_add = build_clinic_payload(db_path=db_file)
    assert after_add["kpis"]["total_requests"] == initial_total + 1

    dec_del = handle_event(
        db.load_current_scenario(db_file),
        db.load_schedule(db_file),
        Event(type="cancel", payload={"request_id": "P-999"}),
    )
    commit_decision(dec_del, db_path=db_file)
    after_del = build_clinic_payload(db_path=db_file)
    assert after_del["kpis"]["total_requests"] == initial_total

    web_app = create_app(db_path=db_file)
    assert web_app.state.db_path == db_file and json.dumps(after_del)
