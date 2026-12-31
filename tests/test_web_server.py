from dataclasses import asdict
import json
from pathlib import Path

from planner import db
from planner.agent import apply_or_stage_decision, handle_event
from planner.cpsat_solver import solve_cpsat
from planner.datasets import load_dataset
from planner.models import Event, Request
from planner.server import WEB_DIR, build_clinic_payload, create_app


def test_web_assets_exist_and_have_semantic_dialog():
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in index_html
    assert '<dialog id="book-dialog"' in index_html
    assert (WEB_DIR / "styles.css").exists()
    assert (WEB_DIR / "app.js").exists()


def test_clinic_payload_and_immediate_add_delete_persistence(tmp_path: Path):
    db_file = tmp_path / "web.db"
    scen = load_dataset("full_day", "small")
    sched = solve_cpsat(scen.doctors, scen.requests, time_limit_s=2.0)
    db.init_scenario(scen, db_path=db_file)
    db.save_schedule(sched, note="init", db_path=db_file, scenario=scen)

    payload = build_clinic_payload(db_path=db_file)
    assert payload["horizon_minutes"] == 480
    assert len(payload["datasets"]) == 9
    initial_total = payload["kpis"]["total_requests"]

    # Adding a patient saves immediately to SQLite
    new_req = Request("P-999", "Test Patient", "General Consult", 20, "general", 60, 180, 1, 60)
    dec_add = handle_event(
        db.load_current_scenario(db_file),
        db.load_schedule(db_file),
        Event(type="walk_in", payload={"request": asdict(new_req)}),
    )
    apply_or_stage_decision(dec_add, approve=True, db_path=db_file)

    after_add = build_clinic_payload(db_path=db_file)
    assert after_add["kpis"]["total_requests"] == initial_total + 1
    assert any(p["id"] == "P-999" for p in after_add["patients"])

    # Deleting that patient saves immediately to SQLite
    dec_del = handle_event(
        db.load_current_scenario(db_file),
        db.load_schedule(db_file),
        Event(type="cancel", payload={"request_id": "P-999"}),
    )
    apply_or_stage_decision(dec_del, approve=True, db_path=db_file)

    after_del = build_clinic_payload(db_path=db_file)
    assert after_del["kpis"]["total_requests"] == initial_total
    assert all(p["id"] != "P-999" for p in after_del["patients"])

    app = create_app(db_path=db_file)
    assert app.state.db_path == db_file
    assert json.dumps(after_del)
