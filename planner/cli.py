"""Command-line interface for the Smart Queue & Appointment Planner."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from planner import db
from planner.agent import apply_or_stage_decision, approve_pending, handle_event
from planner.datasets import SHIFTS, dataset_path, list_dataset_keys, load_scenario
from planner.fcfs import solve_fcfs
from planner.metrics import compute_metrics
from planner.models import Event, Request, Scenario, Schedule, minutes_to_hhmm
from planner.validate import validate_schedule

app = typer.Typer(help="Smart Queue & Appointment Planner (CCP C04)", add_completion=False)
console = Console()


def _print_schedule(schedule: Schedule, scenario: Scenario) -> None:
    req_map = {r.id: r for r in scenario.requests}
    doc_map = {d.id: d for d in scenario.doctors}

    table = Table(title=f"Schedule ({schedule.method}) — {scenario.name}")
    table.add_column("Req")
    table.add_column("Patient")
    table.add_column("Priority")
    table.add_column("Service")
    table.add_column("Doctor")
    table.add_column("Time")
    table.add_column("Wait (m)")

    for appt in sorted(schedule.appointments, key=lambda a: (a.start, a.doctor_id)):
        req = req_map[appt.request_id]
        doc = doc_map[appt.doctor_id]
        table.add_row(
            req.id,
            req.patient_name,
            str(req.priority),
            req.service,
            f"{doc.id} ({doc.name})",
            f"{minutes_to_hhmm(appt.start)}-{minutes_to_hhmm(appt.end)}",
            str(appt.start - req.earliest),
        )
    console.print(table)

    summary = compute_metrics(schedule, scenario.requests)
    console.print(
        f"Served: [bold]{summary.served}/{summary.total_requests}[/bold] | "
        f"Missed: [bold]{summary.missed}[/bold] (urgent: {summary.urgent_missed}) | "
        f"Avg wait: [bold]{summary.avg_wait_min}m[/bold] (urgent: {summary.urgent_avg_wait_min}m) | "
        f"Time: {summary.solve_time_ms}ms"
    )


def run_solver(method: str, scenario: Scenario, time_limit_s: float = 10.0) -> Schedule:
    name = method.lower()
    if name == "fcfs":
        return solve_fcfs(scenario.doctors, scenario.requests)
    if name == "backtrack":
        from planner.backtracking import solve_backtracking

        return solve_backtracking(scenario.doctors, scenario.requests, time_limit_s=time_limit_s)
    if name == "cpsat":
        from planner.cpsat_solver import solve_cpsat

        return solve_cpsat(scenario.doctors, scenario.requests, time_limit_s=time_limit_s)
    raise typer.BadParameter(f"Unknown method '{method}'. Choose fcfs, backtrack, or cpsat.")


@app.command("datasets")
def list_datasets_cmd() -> None:
    """List the 9 pre-built synthetic clinic datasets (3 shifts x 3 sizes)."""
    table = Table(title="Available Clinic Datasets (data/samples/)")
    table.add_column("Dataset")
    table.add_column("Shift")
    table.add_column("Size")
    table.add_column("Doctors")
    table.add_column("Requests")
    for sh, sz, p in list_dataset_keys():
        scen = load_scenario(p)
        table.add_row(scen.name, str(SHIFTS[sh]["label"]), sz, str(len(scen.doctors)), str(len(scen.requests)))
    console.print(table)


@app.command()
def load(
    shift: str = typer.Option("full_day", "--shift", help="Shift: morning, half_day, or full_day."),
    size: str = typer.Option("medium", "--size", help="Size: small, medium, or large."),
    db_path: Path = typer.Option(db.DEFAULT_DB_PATH, "--db", help="SQLite database file."),
) -> None:
    """Load one of the 9 static datasets into SQLite and solve its initial schedule."""
    path = dataset_path(shift, size)
    scenario = load_scenario(path)
    schedule = run_solver("cpsat", scenario, time_limit_s=4.0)
    db.init_scenario(scenario, db_path=db_path)
    db.save_schedule(schedule, note=f"load:{scenario.name}", db_path=db_path, scenario=scenario)
    console.print(
        f"[green]Loaded[/green] {scenario.name} into {db_path}: "
        f"{len(schedule.appointments)}/{len(scenario.requests)} scheduled."
    )


@app.command()
def solve(
    input_path: Path = typer.Option(Path("data/samples/full_day_medium.json"), "--input", help="Dataset JSON path."),
    method: str = typer.Option("cpsat", "--method", help="Solver: fcfs, backtrack, or cpsat."),
    time_limit: float = typer.Option(10.0, "--time-limit", help="Solver time limit in seconds."),
    db_path: Path = typer.Option(db.DEFAULT_DB_PATH, "--db", help="SQLite database file."),
) -> None:
    """Solve a dataset, validate it, save to SQLite, and print summary."""
    scenario = load_scenario(input_path)
    schedule = run_solver(method, scenario, time_limit_s=time_limit)
    violations = validate_schedule(schedule, scenario.doctors, scenario.requests)
    if violations:
        console.print("[red]Validation failed:[/red]")
        for v in violations:
            console.print(f"  - {v}")
        raise typer.Exit(code=1)

    db.init_scenario(scenario, db_path=db_path)
    db.save_schedule(schedule, note=f"solve:{method}", db_path=db_path, scenario=scenario)
    _print_schedule(schedule, scenario)


@app.command()
def cancel(
    request_id: str = typer.Option(..., "--id", help="Patient ID to cancel (e.g. P-001)."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Stage dry-run diff instead of saving immediately."),
    db_path: Path = typer.Option(db.DEFAULT_DB_PATH, "--db", help="SQLite database file."),
) -> None:
    """Cancel/delete a patient request and run A* repair (saves to SQLite unless --dry-run is set)."""
    scenario = db.load_current_scenario(db_path=db_path)
    current = db.load_schedule(db_path=db_path)
    decision = handle_event(scenario, current, Event(type="cancel", payload={"request_id": request_id}))
    apply_or_stage_decision(decision, approve=not dry_run, db_path=db_path)

    mode_str = "[yellow]DRY-RUN (staged — run `approve` to save)[/yellow]" if dry_run else "[green]SAVED[/green]"
    console.print(f"Agent strategy: [bold]{decision.strategy}[/bold] | Status: {mode_str}")
    for line in decision.diff_lines:
        console.print(f"  {line}")


@app.command()
def approve(
    db_path: Path = typer.Option(db.DEFAULT_DB_PATH, "--db", help="SQLite database file."),
) -> None:
    """Approve and save the staged dry-run schedule update."""
    sched = approve_pending(db_path=db_path)
    if sched is None:
        console.print("[yellow]No pending dry-run proposal to approve.[/yellow]")
        return
    scenario = db.load_current_scenario(db_path=db_path)
    console.print("[green]Approved and saved schedule update.[/green]")
    _print_schedule(sched, scenario)


@app.command()
def undo(
    db_path: Path = typer.Option(db.DEFAULT_DB_PATH, "--db", help="SQLite database file."),
) -> None:
    """Undo the last saved schedule change and restore the previous snapshot."""
    restored = db.undo_last_schedule(db_path=db_path)
    if restored is None:
        console.print("[yellow]Nothing to undo (at initial version).[/yellow]")
        return
    scenario = db.load_current_scenario(db_path=db_path)
    console.print("[green]Undid last change and restored previous schedule.[/green]")
    _print_schedule(restored, scenario)


@app.command()
def simulate(
    input_path: Path = typer.Option(Path("data/samples/morning_medium.json"), "--input", help="Dataset JSON path."),
    db_path: Path = typer.Option(db.DEFAULT_DB_PATH, "--db", help="SQLite database file."),
) -> None:
    """Run a deterministic clinic day simulation (cancellation, walk-in, doctor early leave)."""
    scenario = load_scenario(input_path)
    schedule = run_solver("cpsat", scenario, time_limit_s=5.0)
    db.init_scenario(scenario, db_path=db_path)
    db.save_schedule(schedule, note="initial:cpsat", db_path=db_path, scenario=scenario)
    console.print(f"[bold]Initial CP-SAT schedule ({scenario.name}):[/bold] {len(schedule.appointments)}/{len(scenario.requests)} served")

    steps: list[tuple[str, Event]] = []
    if schedule.appointments:
        first_id = schedule.appointments[0].request_id
        steps.append((f"Cancel {first_id}", Event(type="cancel", payload={"request_id": first_id})))

    walk_req = Request(
        id="W-001",
        patient_name="Emergency Walk-In",
        service="General Consult",
        duration=20,
        skill_needed=scenario.doctors[0].skill,
        earliest=30,
        latest=min(scenario.doctors[0].shift_end, 120),
        priority=1,
        arrival=30,
    )
    steps.append((f"Urgent walk-in {walk_req.id}", Event(type="walk_in", payload={"request": asdict(walk_req)})))

    doc0 = scenario.doctors[0]
    cutoff = max(60, doc0.shift_end - 90)
    steps.append(
        (
            f"Doctor {doc0.id} leaves from {minutes_to_hhmm(cutoff)}",
            Event(type="doctor_away", payload={"doctor_id": doc0.id, "from_min": cutoff}),
        )
    )

    for idx, (desc, ev) in enumerate(steps, start=1):
        curr_scen = db.load_current_scenario(db_path=db_path)
        curr_sched = db.load_schedule(db_path=db_path)
        decision = handle_event(curr_scen, curr_sched, ev)
        apply_or_stage_decision(decision, approve=True, db_path=db_path)
        console.print(f"\n[cyan]Event {idx}:[/cyan] {desc} -> strategy=[bold]{decision.strategy}[/bold]")
        for line in decision.diff_lines:
            console.print(f"  {line}")

    final_scen = db.load_current_scenario(db_path=db_path)
    final_sched = db.load_schedule(db_path=db_path)
    m = compute_metrics(final_sched, final_scen.requests)
    console.print(
        f"\n[green]End of simulation:[/green] Served {m.served}/{m.total_requests}, "
        f"Missed {m.missed} (urgent {m.urgent_missed}), Avg wait {m.avg_wait_min}m"
    )


@app.command()
def export(
    doctor: Optional[str] = typer.Option(None, "--doctor", help="Optional doctor ID filter (e.g. D1)."),
    out: Path = typer.Option(Path("outputs/samples/schedule.ics"), "--out", help="Output .ics path."),
    db_path: Path = typer.Option(db.DEFAULT_DB_PATH, "--db", help="SQLite database file."),
) -> None:
    """Export the active schedule (or one doctor's schedule) to an .ics calendar file."""
    from planner.ics_export import export_schedule_ics

    scenario = db.load_current_scenario(db_path=db_path)
    schedule = db.load_schedule(db_path=db_path)
    saved = export_schedule_ics(schedule, scenario.doctors, scenario.requests, out_path=out, doctor_id=doctor)
    console.print(f"[green]Exported[/green] calendar ({len(schedule.appointments)} total appointments) -> {saved}")


@app.command()
def benchmark() -> None:
    """Run solver and repair benchmarks across all 9 static datasets and save CSVs + PNG charts."""
    from planner.benchmark import run_repair_benchmark, run_solver_benchmark

    console.print("[cyan]Running solver benchmark across all 9 datasets (3 shifts x 3 sizes)...[/cyan]")
    s_df = run_solver_benchmark()
    console.print(s_df.to_string(index=False))

    console.print("\n[cyan]Running repair benchmark across all 9 datasets...[/cyan]")
    r_df = run_repair_benchmark()
    console.print(r_df.to_string(index=False))
    console.print("\n[green]Saved CSVs and charts to results/[/green]")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host."),
    port: int = typer.Option(8000, "--port", help="Port number."),
) -> None:
    """Start the HTML/CSS/JS CarePulse Clinic Web App & JSON API server."""
    from planner.server import run_server

    console.print(f"[green]Starting CarePulse Web App at http://{host}:{port}[/green]")
    run_server(host=host, port=port)


if __name__ == "__main__":
    app()
