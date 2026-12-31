"""Lightweight Starlette + Uvicorn web server & JSON API for the HTML/CSS/JS UI."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import re
from typing import Any

import pandas as pd
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request as HttpRequest
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from planner import db
from planner.agent import PEAS_SPEC, commit_decision, handle_event
from planner.backtracking import solve_backtracking
from planner.cli import run_solver
from planner.cpsat_solver import solve_cpsat
from planner.datasets import SERVICES, SHIFTS, list_dataset_keys, load_dataset, load_scenario
from planner.fcfs import solve_fcfs
from planner.ics_export import schedule_to_ics_bytes
from planner.metrics import compute_metrics
from planner.models import (
    DAY_END,
    DAY_START,
    PRIORITY_LABELS,
    SKILL_LABELS,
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


def ensure_db_ready(db_path: Path = db.DEFAULT_DB_PATH) -> None:
    """Initialize SQLite with the Whole-Day (09:00-17:00) clinic dataset if not yet initialized."""
    if not db_path.exists():
        scen = load_dataset(shift="full_day", size="medium")
        sched = run_solver("cpsat", scen, time_limit_s=4.0)
        db.init_scenario(scen, db_path=db_path)
        db.save_schedule(sched, note="init:full_day_medium", db_path=db_path, scenario=scen)


_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z\s'.-]{1,79}$")


def _validate_patient_name(raw: Any) -> str:
    name = " ".join(str(raw or "").strip().split())
    if not _NAME_PATTERN.match(name):
        raise ValueError(
            "Invalid patient name. Use 2–80 characters containing letters, spaces, hyphens, apostrophes, or periods."
        )
    return name


def _err(message: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status_code)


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
    max_horizon = max([d.shift_end for d in scenario.doctors] + [DAY_END])

    doctors_out = []
    for d in scenario.doctors:
        booked_count = sum(1 for a in schedule.appointments if a.doctor_id == d.id)
        cap = max(1, (d.shift_end - d.shift_start) // avg_slot_min)
        doctors_out.append(
            {
                "id": d.id,
                "name": d.name,
                "skill": d.skill,
                "department": SKILL_LABELS.get(d.skill, d.skill.title()),
                "shift_start": d.shift_start,
                "shift_end": d.shift_end,
                "shift_label": f"{minutes_to_ampm(d.shift_start)} – {minutes_to_ampm(d.shift_end)}",
                "booked_count": booked_count,
                "total_slots": cap,
                "open_slots": max(0, cap - booked_count),
            }
        )

    departments_out = []
    for sk, dept_title in SKILL_LABELS.items():
        dept_docs = [d for d in doctors_out if d["skill"] == sk]
        if not dept_docs:
            continue
        t_slots = sum(d["total_slots"] for d in dept_docs)
        b_slots = sum(d["booked_count"] for d in dept_docs)
        departments_out.append(
            {
                "department": dept_title,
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
        status = "Urgent Slot" if r.priority == 1 else ("Confirmed" if wait_m == 0 else "Scheduled")
        appointments_out.append(
            {
                "request_id": a.request_id,
                "patient_name": r.patient_name,
                "priority": r.priority,
                "priority_label": PRIORITY_LABELS[r.priority],
                "service": r.service,
                "doctor_id": d.id,
                "doctor_name": d.name,
                "department": SKILL_LABELS.get(d.skill, d.skill.title()),
                "start": a.start,
                "end": a.end,
                "range_ampm": f"{minutes_to_ampm(a.start)} – {minutes_to_ampm(a.end)}",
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
        dept = SKILL_LABELS.get(r.skill_needed, r.skill_needed.title())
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
                "priority_label": PRIORITY_LABELS[r.priority],
                "service": r.service,
                "department": dept,
                "window_ampm": f"{minutes_to_ampm(r.earliest)} – {minutes_to_ampm(r.latest)}",
                "location": location,
                "alert": alert,
                "wait_label": wait_str,
                "is_waiting": is_waiting,
            }
        )

    flow_series = {
        key: [
            {
                "minute": t,
                "label": minutes_to_hhmm(t),
                "count": sum(1 for a in schedule.appointments if a.start < t + step and a.end > t),
            }
            for t in range(0, max_horizon, step)
        ]
        for step, key in [(15, "15m"), (30, "30m"), (60, "1h")]
    }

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
        "services": [
            {"index": idx, "name": name, "department": SKILL_LABELS.get(sk, sk), "duration": dur}
            for idx, (name, sk, dur) in enumerate(SERVICES)
        ],
        "datasets": datasets_meta,
    }


async def api_get_state(request: HttpRequest) -> JSONResponse:
    return JSONResponse(build_clinic_payload(request.app.state.db_path))


async def api_load_session(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    try:
        body = await request.json()
        shift = str(body.get("shift", "full_day"))
        size = str(body.get("size", "medium"))
        solver = str(body.get("solver", "cpsat"))
        scen = load_dataset(shift=shift, size=size)
        if solver.lower() not in ("fcfs", "backtrack", "cpsat"):
            return _err(f"Unknown solver '{solver}'. Choose fcfs, backtrack, or cpsat.")
    except (ValueError, TypeError) as exc:
        return _err(str(exc), 400)

    sched = run_solver(solver, scen, time_limit_s=4.0)
    db.init_scenario(scen, db_path=db_path)
    db.save_schedule(sched, note=f"load:{shift}_{size}:{solver}", db_path=db_path, scenario=scen)
    return JSONResponse(build_clinic_payload(db_path))


async def api_book_patient(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    try:
        body = await request.json()
        patient_name = _validate_patient_name(body.get("patient_name"))
        svc_idx = int(body.get("service_index", 0))
        if not (0 <= svc_idx < len(SERVICES)):
            return _err(f"Invalid service index '{svc_idx}'.")
        svc_name, svc_skill, svc_dur = SERVICES[svc_idx]

        priority = int(body.get("priority", 3))
        if priority not in PRIORITY_LABELS:
            return _err("Invalid priority. Choose 1 (Emergency), 2 (Priority), or 3 (Standard).")

        ear_min = hhmm_to_minutes(str(body.get("earliest", "09:30")))
        lat_min = hhmm_to_minutes(str(body.get("latest", "12:00")))
        if ear_min < DAY_START or lat_min > DAY_END:
            return _err("Appointment window must be within clinic hours (09:00–17:00).")
        if lat_min <= ear_min:
            return _err("Latest time must be after earliest time.")
        if lat_min - ear_min < svc_dur:
            return _err(f"Time window is too short for {svc_name} ({svc_dur} min required).")
    except (ValueError, TypeError) as exc:
        return _err(str(exc), 400)

    scenario = db.load_current_scenario(db_path=db_path)
    schedule = db.load_schedule(db_path=db_path)

    # Prevent accidental double-booking of the same patient with an overlapping slot or identical request
    assigned = schedule.assigned_map()
    norm_name = patient_name.lower()
    for existing in scenario.requests:
        if existing.patient_name.strip().lower() != norm_name:
            continue
        appt = assigned.get(existing.id)
        if appt is not None and ear_min < appt.end and appt.start < lat_min and existing.service == svc_name:
            return _err(
                f"Double booking blocked: {patient_name} already has {svc_name} "
                f"from {minutes_to_ampm(appt.start)} to {minutes_to_ampm(appt.end)}.",
                status_code=409,
            )
        if appt is None and existing.service == svc_name and ear_min < existing.latest and existing.earliest < lat_min:
            return _err(
                f"Double booking blocked: {patient_name} is already on the waiting list for {svc_name} in that window.",
                status_code=409,
            )

    new_req = Request(
        id=_next_patient_id(scenario.requests),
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
    commit_decision(decision, db_path=db_path)
    payload = build_clinic_payload(db_path)
    payload["saved_message"] = decision.diff_lines[0]
    return JSONResponse(payload)


async def api_cancel_appointment(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    try:
        body = await request.json()
        req_id = str(body["request_id"]).strip()
        if not req_id:
            return _err("request_id is required.")
        decision = handle_event(
            db.load_current_scenario(db_path),
            db.load_schedule(db_path),
            Event(type="cancel", payload={"request_id": req_id}),
        )
    except KeyError:
        return _err("request_id is required.")
    except ValueError as exc:
        return _err(str(exc), 404)

    commit_decision(decision, db_path=db_path)
    payload = build_clinic_payload(db_path)
    payload["saved_message"] = decision.diff_lines[0]
    return JSONResponse(payload)


async def api_doctor_leave(request: HttpRequest) -> JSONResponse:
    db_path = request.app.state.db_path
    try:
        body = await request.json()
        doctor_id = str(body["doctor_id"]).strip()
        from_min = hhmm_to_minutes(str(body.get("from_hhmm", "13:00")))
        if not (DAY_START <= from_min <= DAY_END):
            return _err("Unavailable time must be within clinic hours (09:00–17:00).")
        decision = handle_event(
            db.load_current_scenario(db_path),
            db.load_schedule(db_path),
            Event(type="doctor_away", payload={"doctor_id": doctor_id, "from_min": from_min}),
        )
    except KeyError:
        return _err("doctor_id is required.")
    except ValueError as exc:
        status = 404 if "not found" in str(exc).lower() else 400
        return _err(str(exc), status)

    commit_decision(decision, db_path=db_path)
    payload = build_clinic_payload(db_path)
    payload["saved_message"] = f"Reassigned ({decision.strategy}): {decision.diff_lines[0]}"
    return JSONResponse(payload)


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


async def api_lab_compare_solvers(request: HttpRequest) -> JSONResponse:
    try:
        body = await request.json()
        scen = load_dataset(shift=str(body.get("shift", "full_day")), size=str(body.get("size", "medium")))
        time_lim = max(0.2, min(10.0, float(body.get("time_limit", 1.5))))
    except (ValueError, TypeError) as exc:
        return _err(str(exc), 400)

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
    try:
        body = await request.json()
        scen = load_dataset(shift=str(body.get("shift", "full_day")), size=str(body.get("size", "medium")))
    except (ValueError, TypeError) as exc:
        return _err(str(exc), 400)
    initial = solve_cpsat(scen.doctors, scen.requests, time_limit_s=2.0)
    if not initial.appointments:
        return _err("No appointments could be scheduled in this dataset to cancel.", 400)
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
