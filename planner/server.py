"""Lightweight Starlette + Uvicorn web server & JSON API for the HTML/CSS/JS UI."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandas as pd
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request as HttpRequest
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from planner import db
from planner.agent import PEAS_SPEC, apply_or_stage_decision, approve_pending, handle_event
from planner.backtracking import solve_backtracking
from planner.cli import run_solver
from planner.cpsat_solver import solve_cpsat
from planner.datasets import SERVICES, SHIFTS, list_dataset_keys, load_dataset, load_scenario
from planner.fcfs import solve_fcfs
from planner.ics_export import schedule_to_ics_bytes
from planner.metrics import compute_metrics
from planner.models import (
    DAY_END,
    Event,
    Request,
    Schedule,
    hhmm_to_minutes,
    minutes_to_ampm,
    minutes_to_hhmm,
)
from planner.repair_astar import repair_schedule_astar, select_repair_candidates
from planner.validate import validate_schedule

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"

SKILL_TITLES = {
    "general": "General Medicine",
    "dental": "Dentistry",
    "lab": "Laboratory",
}
URGENCY_LABELS = {1: "Emergency", 2: "Priority", 3: "Standard"}


def ensure_db_ready(db_path: Path = db.DEFAULT_DB_PATH) -> None:
    """Initialize SQLite with the Whole-Day (09:00-17:00) clinic dataset if not yet initialized."""
    if not db_path.exists():
        scen = load_dataset(shift="full_day", size="medium")
        sched = run_solver("cpsat", scen, time_limit_s=4.0)
        db.init_scenario(scen, db_path=db_path)
        db.save_schedule(sched, note="init:full_day_medium", db_path=db_path, scenario=scen)


def _next_patient_id(existing_requests: list[Request]) -> str:
    max_num = 100
    for r in existing_requests:
        digits = "".join(ch for ch in r.id if ch.isdigit())
        if digits:
            max_num = max(max_num, int(digits))
    return f"P-{max_num + 1:03d}"


def build_clinic_payload(db_path: Path = db.DEFAULT_DB_PATH) -> dict[str, Any]:
    ensure_db_ready(db_path)
    scenario = db.load_current_scenario(db_path=db_path)
    schedule = db.load_schedule(db_path=db_path)
    req_map = {r.id: r for r in scenario.requests}
    doc_map = {d.id: d for d in scenario.doctors}
    assigned_map = schedule.assigned_map()

    m = compute_metrics(schedule, scenario.requests)
    avg_slot_min = 20
    total_slots = sum(max(0, d.shift_end - d.shift_start) // avg_slot_min for d in scenario.doctors)
    open_slots = max(0, total_slots - m.served)
    urgent_count = sum(1 for r in scenario.requests if r.priority == 1)
    # Clinic Portal always operates across the whole clinic day (09:00 - 17:00 = 480 min)
    max_horizon = max([d.shift_end for d in scenario.doctors] + [DAY_END])

    doctors_out = []
    for d in scenario.doctors:
        d_appts = [a for a in schedule.appointments if a.doctor_id == d.id]
        cap = max(1, (d.shift_end - d.shift_start) // avg_slot_min)
        doctors_out.append(
            {
                "id": d.id,
                "name": d.name,
                "skill": d.skill,
                "department": SKILL_TITLES.get(d.skill, d.skill.title()),
                "shift_start": d.shift_start,
                "shift_end": d.shift_end,
                "shift_label": f"{minutes_to_ampm(d.shift_start)} – {minutes_to_ampm(d.shift_end)}",
                "shift_hhmm": f"{minutes_to_hhmm(d.shift_start)} – {minutes_to_hhmm(d.shift_end)}",
                "booked_count": len(d_appts),
                "total_slots": cap,
                "open_slots": max(0, cap - len(d_appts)),
            }
        )

    departments_out = []
    for sk, dept_title in SKILL_TITLES.items():
        dept_docs = [d for d in doctors_out if d["skill"] == sk]
        if not dept_docs:
            continue
        t_slots = sum(d["total_slots"] for d in dept_docs)
        b_slots = sum(d["booked_count"] for d in dept_docs)
        departments_out.append(
            {
                "skill": sk,
                "department": dept_title,
                "doctors_count": len(dept_docs),
                "total_slots": t_slots,
                "booked": b_slots,
                "available": max(0, t_slots - b_slots),
            }
        )

    appointments_out = []
    for a in sorted(schedule.appointments, key=lambda x: (x.start, x.doctor_id)):
        r = req_map.get(a.request_id)
        d = doc_map.get(a.doctor_id)
        if r is None or d is None:
            continue
        wait_m = max(0, a.start - r.earliest)
        if r.priority == 1:
            status = "Urgent Slot"
        elif wait_m == 0:
            status = "Confirmed"
        else:
            status = "Scheduled"
        appointments_out.append(
            {
                "request_id": a.request_id,
                "patient_name": r.patient_name,
                "priority": r.priority,
                "priority_label": URGENCY_LABELS[r.priority],
                "service": r.service,
                "duration": r.duration,
                "doctor_id": d.id,
                "doctor_name": d.name,
                "department": SKILL_TITLES.get(d.skill, d.skill.title()),
                "start": a.start,
                "end": a.end,
                "time_ampm": minutes_to_ampm(a.start),
                "range_ampm": f"{minutes_to_ampm(a.start)} – {minutes_to_ampm(a.end)}",
                "range_hhmm": f"{minutes_to_hhmm(a.start)} – {minutes_to_hhmm(a.end)}",
                "wait_min": wait_m,
                "status": status,
            }
        )

    patients_out = []
    for r in sorted(
        scenario.requests,
        key=lambda x: (0 if x.id in schedule.waitlist else 1, x.priority, x.earliest, x.id),
    ):
        ap = assigned_map.get(r.id)
        d = doc_map.get(ap.doctor_id) if ap else None
        dept = SKILL_TITLES.get(r.skill_needed, r.skill_needed.title())
        if ap is None:
            location = f"{dept} · Waiting List"
            alert = f"Awaiting slot ({minutes_to_hhmm(r.earliest)}–{minutes_to_hhmm(r.latest)})"
            wait_str = "Waiting"
            is_waiting = True
        else:
            w = max(0, ap.start - r.earliest)
            location = f"{d.name if d else ap.doctor_id} ({dept})"
            alert = f"{r.service} at {minutes_to_ampm(ap.start)}"
            wait_str = f"{w:02d} min"
            is_waiting = False

        patients_out.append(
            {
                "id": r.id,
                "patient_name": r.patient_name,
                "priority": r.priority,
                "priority_label": URGENCY_LABELS[r.priority],
                "service": r.service,
                "department": dept,
                "window_hhmm": f"{minutes_to_hhmm(r.earliest)} – {minutes_to_hhmm(r.latest)}",
                "window_ampm": f"{minutes_to_ampm(r.earliest)} – {minutes_to_ampm(r.latest)}",
                "location": location,
                "alert": alert,
                "wait_label": wait_str,
                "is_waiting": is_waiting,
            }
        )

    flow_series: dict[str, list[dict[str, Any]]] = {}
    for step_min, key in [(15, "15m"), (30, "30m"), (60, "1h")]:
        pts = []
        for t in range(0, max_horizon, step_min):
            cnt = sum(1 for a in schedule.appointments if a.start < t + step_min and a.end > t)
            pts.append({"minute": t, "label": minutes_to_hhmm(t), "count": cnt})
        flow_series[key] = pts

    pending = db.load_pending_proposal(db_path=db_path)
    pending_out = (
        {"lines": pending.get("diff_lines") or ["Schedule update ready for confirmation."]}
        if pending is not None
        else None
    )

    services_out = [
        {"index": idx, "name": name, "skill": sk, "department": SKILL_TITLES.get(sk, sk), "duration": dur}
        for idx, (name, sk, dur) in enumerate(SERVICES)
    ]

    datasets_meta = []
    for sh, sz, p in list_dataset_keys():
        ds_scen = load_scenario(p)
        datasets_meta.append(
            {
                "key": f"{sh}_{sz}",
                "shift": sh,
                "shift_label": str(SHIFTS[sh]["label"]),
                "size": sz,
                "doctors_count": len(ds_scen.doctors),
                "requests_count": len(ds_scen.requests),
            }
        )

    return {
        "scenario_name": scenario.name,
        "active_shift": scenario.shift,
        "active_size": scenario.size,
        "horizon_minutes": max_horizon,
        "kpis": {
            "scheduled": m.served,
            "total_requests": m.total_requests,
            "open_slots": open_slots,
            "total_slots": total_slots,
            "doctors_on_duty": len(scenario.doctors),
            "urgent_cases": urgent_count,
            "waitlist_count": m.missed,
            "avg_wait_min": m.avg_wait_min,
        },
        "doctors": doctors_out,
        "departments": departments_out,
        "appointments": appointments_out,
        "patients": patients_out,
        "flow": flow_series,
        "services": services_out,
        "datasets": datasets_meta,
        "pending_proposal": pending_out,
    }


async def api_get_state(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    return JSONResponse(build_clinic_payload(db_path))


async def api_load_session(request: HttpRequest) -> JSONResponse:
    """Load any of the 9 static datasets (3 shifts x 3 sizes) into SQLite."""
    db_path = request.app.state.db_path
    body = await request.json()
    shift = str(body.get("shift", "full_day"))
    size = str(body.get("size", "medium"))
    solver = str(body.get("solver", "cpsat"))

    scen = load_dataset(shift=shift, size=size)
    sched = run_solver(solver, scen, time_limit_s=4.0)
    db.init_scenario(scen, db_path=db_path)
    db.save_schedule(sched, note=f"load:{shift}_{size}:{solver}", db_path=db_path, scenario=scen)
    return JSONResponse(build_clinic_payload(db_path))


async def api_book_patient(request: HttpRequest) -> JSONResponse:
    """Add a patient and immediately save to SQLite (recording an undo snapshot)."""
    db_path = request.app.state.db_path
    body = await request.json()
    scenario = db.load_current_scenario(db_path=db_path)
    schedule = db.load_schedule(db_path=db_path)

    patient_name = str(body.get("patient_name", "")).strip() or "Walk-In Patient"
    svc_idx = int(body.get("service_index", 0))
    svc_name, svc_skill, svc_dur = SERVICES[max(0, min(len(SERVICES) - 1, svc_idx))]
    priority = int(body.get("priority", 3))
    ear_min = max(0, hhmm_to_minutes(str(body.get("earliest", "09:30"))))
    lat_min = max(ear_min + svc_dur, hhmm_to_minutes(str(body.get("latest", "12:00"))))

    new_id = _next_patient_id(scenario.requests)
    new_req = Request(
        id=new_id,
        patient_name=patient_name,
        service=svc_name,
        duration=svc_dur,
        skill_needed=svc_skill,
        earliest=ear_min,
        latest=lat_min,
        priority=priority,
        arrival=ear_min,
    )
    decision = handle_event(scenario, schedule, Event(type="walk_in", payload={"request": asdict(new_req)}))
    apply_or_stage_decision(decision, approve=True, db_path=db_path)
    payload = build_clinic_payload(db_path)
    payload["saved_message"] = decision.diff_lines[0] if decision.diff_lines else f"Saved {patient_name} ({new_id})."
    return JSONResponse(payload)


async def api_cancel_appointment(request: HttpRequest) -> JSONResponse:
    """Delete/cancel a patient (scheduled or waitlisted) and immediately save to SQLite."""
    db_path = request.app.state.db_path
    body = await request.json()
    req_id = str(body["request_id"])
    scenario = db.load_current_scenario(db_path=db_path)
    schedule = db.load_schedule(db_path=db_path)

    decision = handle_event(scenario, schedule, Event(type="cancel", payload={"request_id": req_id}))
    apply_or_stage_decision(decision, approve=True, db_path=db_path)
    payload = build_clinic_payload(db_path)
    payload["saved_message"] = decision.diff_lines[0] if decision.diff_lines else f"Removed {req_id}."
    return JSONResponse(payload)


async def api_doctor_leave(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    body = await request.json()
    doctor_id = str(body["doctor_id"])
    from_min = max(0, hhmm_to_minutes(str(body.get("from_hhmm", "13:00"))))
    scenario = db.load_current_scenario(db_path=db_path)
    schedule = db.load_schedule(db_path=db_path)

    decision = handle_event(
        scenario,
        schedule,
        Event(type="doctor_away", payload={"doctor_id": doctor_id, "from_min": from_min}),
    )
    apply_or_stage_decision(decision, approve=False, db_path=db_path)
    return JSONResponse(build_clinic_payload(db_path))


async def api_approve(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    approve_pending(db_path=db_path)
    return JSONResponse(build_clinic_payload(db_path))


async def api_discard(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    db.clear_pending_proposal(db_path=db_path)
    return JSONResponse(build_clinic_payload(db_path))


async def api_undo(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    restored = db.undo_last_schedule(db_path=db_path)
    payload = build_clinic_payload(db_path)
    payload["undone"] = restored is not None
    return JSONResponse(payload)


async def api_export_ics(request: HttpRequest) -> Response:
    db_path = request.app.state.db_path
    doctor_id = request.query_params.get("doctor_id") or None
    scenario = db.load_current_scenario(db_path=db_path)
    schedule = db.load_schedule(db_path=db_path)
    ics_data = schedule_to_ics_bytes(schedule, scenario.doctors, scenario.requests, doctor_id=doctor_id)
    fname = f"{doctor_id}_schedule.ics" if doctor_id else "carepulse_clinic_schedule.ics"
    return Response(
        content=ics_data,
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# --- Separate Algorithm & AI Evaluation Lab Endpoints (9 Static Datasets) ---

async def api_lab_compare_solvers(request: HttpRequest) -> JSONResponse:
    body = await request.json()
    shift = str(body.get("shift", "full_day"))
    size = str(body.get("size", "medium"))
    time_lim = float(body.get("time_limit", 1.5))

    scen = load_dataset(shift=shift, size=size)
    rows = []
    for label, fn in [
        ("FCFS (Baseline)", lambda: solve_fcfs(scen.doctors, scen.requests)),
        ("Backtracking CSP (MRV + FC)", lambda: solve_backtracking(scen.doctors, scen.requests, time_limit_s=time_lim)),
        ("OR-Tools CP-SAT", lambda: solve_cpsat(scen.doctors, scen.requests, time_limit_s=time_lim)),
    ]:
        sched = fn()
        violations = validate_schedule(sched, scen.doctors, scen.requests)
        m = compute_metrics(sched, scen.requests)
        rows.append(
            {
                "dataset": scen.name,
                "algorithm": label,
                "total": m.total_requests,
                "served": m.served,
                "missed": m.missed,
                "urgent_missed": m.urgent_missed,
                "avg_wait_min": m.avg_wait_min,
                "urgent_avg_wait_min": m.urgent_avg_wait_min,
                "weighted_wait": m.weighted_wait,
                "nodes": sched.nodes_expanded,
                "solve_time_ms": m.solve_time_ms,
                "valid": len(violations) == 0,
            }
        )

    ablation_slice = scen.requests[:12]
    bt_on = solve_backtracking(scen.doctors, ablation_slice, time_limit_s=1.5, use_mrv_fc=True)
    bt_off = solve_backtracking(scen.doctors, ablation_slice, time_limit_s=1.5, use_mrv_fc=False)

    return JSONResponse(
        {
            "dataset": scen.name,
            "rows": rows,
            "ablation": {
                "with_mrv_fc_nodes": bt_on.nodes_expanded,
                "without_mrv_fc_nodes": bt_off.nodes_expanded,
            },
        }
    )


async def api_lab_compare_repair(request: HttpRequest) -> JSONResponse:
    body = await request.json()
    shift = str(body.get("shift", "full_day"))
    size = str(body.get("size", "medium"))

    scen = load_dataset(shift=shift, size=size)
    initial = solve_cpsat(scen.doctors, scen.requests, time_limit_s=2.0)
    victim = initial.appointments[0]
    victim_req = next(r for r in scen.requests if r.id == victim.request_id)
    rem_requests = [r for r in scen.requests if r.id != victim.request_id]
    after_cancel = Schedule(
        appointments=[a for a in initial.appointments if a.request_id != victim.request_id],
        waitlist=[w for w in initial.waitlist if w != victim.request_id],
        method="no_repair",
    )
    cands = select_repair_candidates(after_cancel, scen.doctors, rem_requests, freed_skill=victim_req.skill_needed)
    astar_s = repair_schedule_astar(after_cancel, scen.doctors, rem_requests, cands, use_heuristic=True)
    ucs_s = repair_schedule_astar(after_cancel, scen.doctors, rem_requests, cands, use_heuristic=False)
    scratch_s = solve_cpsat(scen.doctors, rem_requests, time_limit_s=2.0)

    rows = []
    for label, sch in [
        ("No Repair (Leave Slot Empty)", after_cancel),
        ("A* Search (Admissible Heuristic)", astar_s),
        ("Uniform-Cost Search (h = 0)", ucs_s),
        ("Full CP-SAT Re-solve From Scratch", scratch_s),
    ]:
        m = compute_metrics(sch, rem_requests, previous=initial, ignore_request_ids={victim.request_id})
        rows.append(
            {
                "strategy": label,
                "served": m.served,
                "missed": m.missed,
                "moves": m.moves,
                "minutes_shifted": m.minutes_shifted,
                "nodes": sch.nodes_expanded,
                "solve_time_ms": m.solve_time_ms,
            }
        )
    return JSONResponse(
        {
            "dataset": scen.name,
            "cancelled": f"{victim.request_id} ({victim_req.patient_name} — {victim_req.service}, P{victim_req.priority})",
            "rows": rows,
        }
    )


async def api_lab_benchmarks(request: HttpRequest) -> JSONResponse:
    solver_csv = RESULTS_DIR / "solver_summary.csv"
    repair_csv = RESULTS_DIR / "repair_summary.csv"
    return JSONResponse(
        {
            "solver_summary": pd.read_csv(solver_csv).to_dict(orient="records") if solver_csv.exists() else [],
            "repair_summary": pd.read_csv(repair_csv).to_dict(orient="records") if repair_csv.exists() else [],
            "peas": PEAS_SPEC,
        }
    )


async def api_lab_run_benchmarks(request: HttpRequest) -> JSONResponse:
    from planner.benchmark import run_repair_benchmark, run_solver_benchmark

    s_df = run_solver_benchmark(results_dir=RESULTS_DIR)
    r_df = run_repair_benchmark(results_dir=RESULTS_DIR)
    return JSONResponse(
        {
            "solver_summary": s_df.to_dict(orient="records"),
            "repair_summary": r_df.to_dict(orient="records"),
            "peas": PEAS_SPEC,
        }
    )


def create_app(db_path: Path = db.DEFAULT_DB_PATH) -> Starlette:
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    routes = [
        Route("/api/state", api_get_state, methods=["GET"]),
        Route("/api/session", api_load_session, methods=["POST"]),
        Route("/api/book", api_book_patient, methods=["POST"]),
        Route("/api/cancel", api_cancel_appointment, methods=["POST"]),
        Route("/api/doctor-leave", api_doctor_leave, methods=["POST"]),
        Route("/api/proposal/approve", api_approve, methods=["POST"]),
        Route("/api/proposal/discard", api_discard, methods=["POST"]),
        Route("/api/undo", api_undo, methods=["POST"]),
        Route("/api/export.ics", api_export_ics, methods=["GET"]),
        Route("/api/lab/compare-solvers", api_lab_compare_solvers, methods=["POST"]),
        Route("/api/lab/compare-repair", api_lab_compare_repair, methods=["POST"]),
        Route("/api/lab/benchmarks", api_lab_benchmarks, methods=["GET"]),
        Route("/api/lab/benchmarks/run", api_lab_run_benchmarks, methods=["POST"]),
        Mount("/results", app=StaticFiles(directory=str(RESULTS_DIR)), name="results"),
        Mount("/", app=StaticFiles(directory=str(WEB_DIR), html=True), name="web"),
    ]
    app = Starlette(routes=routes)
    app.state.db_path = db_path
    return app


app = create_app()


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    ensure_db_ready()
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_server()
