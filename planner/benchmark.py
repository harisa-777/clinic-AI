"""Benchmark runner evaluating FCFS, Backtracking CSP, CP-SAT, and A* repair across all 9 static datasets."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from planner.backtracking import solve_backtracking
from planner.cpsat_solver import solve_cpsat
from planner.datasets import list_dataset_keys, load_scenario
from planner.fcfs import solve_fcfs
from planner.metrics import compute_metrics
from planner.models import Schedule
from planner.repair_astar import repair_schedule_astar, select_repair_candidates
from planner.validate import validate_schedule


def run_solver_benchmark(results_dir: str | Path = "results") -> pd.DataFrame:
    """Compare FCFS vs Backtracking CSP vs CP-SAT across all 9 static datasets (3 shifts x 3 sizes)."""
    out_dir = Path(results_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    for shift, size, path in list_dataset_keys():
        scen = load_scenario(path)
        solvers = [
            ("fcfs", lambda d, r: solve_fcfs(d, r)),
            ("backtrack", lambda d, r: solve_backtracking(d, r, time_limit_s=1.5)),
            ("cpsat", lambda d, r: solve_cpsat(d, r, time_limit_s=2.5)),
        ]
        for name, fn in solvers:
            sched = fn(scen.doctors, scen.requests)
            assert validate_schedule(sched, scen.doctors, scen.requests) == []
            m = compute_metrics(sched, scen.requests)
            rows.append(
                {
                    "dataset": scen.name,
                    "shift": shift,
                    "size": size,
                    "method": name,
                    "total": m.total_requests,
                    "served": m.served,
                    "missed": m.missed,
                    "urgent_missed": m.urgent_missed,
                    "avg_wait_min": m.avg_wait_min,
                    "urgent_avg_wait_min": m.urgent_avg_wait_min,
                    "solve_time_ms": m.solve_time_ms,
                    "nodes": sched.nodes_expanded,
                }
            )

    df = pd.DataFrame(rows)
    df.to_csv(out_dir / "solver_summary.csv", index=False)
    _plot_solver_summary(df, out_dir / "solver_comparison.png")
    return df


def run_repair_benchmark(results_dir: str | Path = "results") -> pd.DataFrame:
    """Compare No-Repair vs A* Repair vs UCS Repair vs Scratch Re-solve across all 9 datasets."""
    out_dir = Path(results_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    for shift, size, path in list_dataset_keys():
        scen = load_scenario(path)
        initial = solve_cpsat(scen.doctors, scen.requests, time_limit_s=2.0)
        if not initial.appointments:
            continue

        victim = initial.appointments[0]
        victim_req = next(r for r in scen.requests if r.id == victim.request_id)
        rem_requests = [r for r in scen.requests if r.id != victim.request_id]
        after_cancel = Schedule(
            appointments=[a for a in initial.appointments if a.request_id != victim.request_id],
            waitlist=[w for w in initial.waitlist if w != victim.request_id],
            method="no_repair",
        )

        cands = select_repair_candidates(
            after_cancel, scen.doctors, rem_requests, freed_skill=victim_req.skill_needed
        )
        astar_sched = repair_schedule_astar(after_cancel, scen.doctors, rem_requests, cands, use_heuristic=True)
        ucs_sched = repair_schedule_astar(after_cancel, scen.doctors, rem_requests, cands, use_heuristic=False)
        scratch_sched = solve_cpsat(scen.doctors, rem_requests, time_limit_s=2.0)

        for label, sch in [
            ("no_repair", after_cancel),
            ("astar_repair", astar_sched),
            ("ucs_repair", ucs_sched),
            ("scratch_cpsat", scratch_sched),
        ]:
            assert validate_schedule(sch, scen.doctors, rem_requests) == []
            m = compute_metrics(sch, rem_requests, previous=initial, ignore_request_ids={victim.request_id})
            rows.append(
                {
                    "dataset": scen.name,
                    "shift": shift,
                    "size": size,
                    "strategy": label,
                    "missed": m.missed,
                    "moves": m.moves,
                    "minutes_shifted": m.minutes_shifted,
                    "nodes": sch.nodes_expanded,
                    "solve_time_ms": m.solve_time_ms,
                }
            )

    df = pd.DataFrame(rows)
    df.to_csv(out_dir / "repair_benchmark.csv", index=False)
    summary = (
        df.groupby("strategy", as_index=False)[
            ["missed", "moves", "minutes_shifted", "nodes", "solve_time_ms"]
        ]
        .mean()
        .round(2)
    )
    summary.to_csv(out_dir / "repair_summary.csv", index=False)
    _plot_repair_summary(summary, out_dir / "repair_comparison.png")
    return summary


def _plot_solver_summary(df: pd.DataFrame, out_path: Path) -> None:
    grouped = (
        df.groupby(["shift", "method"], as_index=False)[["missed", "urgent_missed"]]
        .mean()
    )
    shifts = ["morning", "half_day", "full_day"]
    shift_labels = ["Morning", "Half-Day", "Whole Day"]
    methods = ["fcfs", "backtrack", "cpsat"]
    colors = {"fcfs": "#94a3b8", "backtrack": "#6366f1", "cpsat": "#10b981"}

    fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.2))
    width = 0.25
    x = list(range(len(shifts)))

    for idx, m_name in enumerate(methods):
        sub = grouped[grouped["method"] == m_name].set_index("shift")
        missed_vals = [float(sub.loc[sh, "missed"]) if sh in sub.index else 0.0 for sh in shifts]
        urg_vals = [float(sub.loc[sh, "urgent_missed"]) if sh in sub.index else 0.0 for sh in shifts]
        offsets = [pos + (idx - 1) * width for pos in x]
        axes[0].bar(offsets, missed_vals, width=width, label=m_name, color=colors[m_name])
        axes[1].bar(offsets, urg_vals, width=width, label=m_name, color=colors[m_name])

    axes[0].set_title("Mean Missed Appointments by Shift")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(shift_labels)
    axes[0].set_ylabel("Requests missed")
    axes[0].legend()

    axes[1].set_title("Mean Urgent Requests Missed by Shift")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(shift_labels)
    axes[1].set_ylabel("Urgent requests missed")
    axes[1].legend()

    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)


def _plot_repair_summary(summary: pd.DataFrame, out_path: Path) -> None:
    order = ["no_repair", "astar_repair", "ucs_repair", "scratch_cpsat"]
    sub = summary.set_index("strategy").reindex([k for k in order if k in set(summary["strategy"])])

    fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.2))
    axes[0].bar(sub.index, sub["moves"], color=["#94a3b8", "#10b981", "#6366f1", "#ef4444"])
    axes[0].set_title("Rescheduling Disruption (Mean Moves)")
    axes[0].set_ylabel("Appointments moved")
    axes[0].tick_params(axis="x", rotation=15)

    axes[1].bar(sub.index, sub["nodes"], color=["#94a3b8", "#10b981", "#6366f1", "#ef4444"])
    axes[1].set_title("Search Effort (Mean Nodes / Branches)")
    axes[1].set_ylabel("Nodes expanded")
    axes[1].tick_params(axis="x", rotation=15)

    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)
