"""SQLite persistence for clinic scenarios, schedules, event logs, and undo snapshots."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any

from planner.models import Appointment, Doctor, Event, Request, Scenario, Schedule

DEFAULT_DB_PATH = Path("data/planner.db")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS doctors (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    skill TEXT NOT NULL,
    shift_start INTEGER NOT NULL,
    shift_end INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS requests (
    id TEXT PRIMARY KEY,
    patient_name TEXT NOT NULL,
    service TEXT NOT NULL,
    duration INTEGER NOT NULL,
    skill_needed TEXT NOT NULL,
    earliest INTEGER NOT NULL,
    latest INTEGER NOT NULL,
    priority INTEGER NOT NULL,
    arrival INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS appointments (
    request_id TEXT PRIMARY KEY,
    doctor_id TEXT NOT NULL,
    start INTEGER NOT NULL,
    end INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS waitlist (
    request_id TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS schedule_versions (
    version_id INTEGER PRIMARY KEY AUTOINCREMENT,
    note TEXT NOT NULL,
    snapshot_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
"""


def connect(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_SQL)
    return conn


def _write_scenario_tables(conn: sqlite3.Connection, scenario: Scenario) -> None:
    """Single shared writer for doctors and requests tables (zero duplicate SQL)."""
    conn.execute("DELETE FROM doctors")
    conn.execute("DELETE FROM requests")
    conn.executemany(
        "INSERT INTO doctors (id, name, skill, shift_start, shift_end) VALUES (?, ?, ?, ?, ?)",
        [(d.id, d.name, d.skill, d.shift_start, d.shift_end) for d in scenario.doctors],
    )
    conn.executemany(
        """INSERT INTO requests
           (id, patient_name, service, duration, skill_needed, earliest, latest, priority, arrival)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (r.id, r.patient_name, r.service, r.duration, r.skill_needed,
             r.earliest, r.latest, r.priority, r.arrival)
            for r in scenario.requests
        ],
    )


def init_scenario(scenario: Scenario, db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Reset the database and load a scenario's doctors and requests."""
    with connect(db_path) as conn:
        for table in ("appointments", "waitlist", "schedule_versions", "events", "meta"):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)", ("scenario_name", scenario.name))
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)", ("shift", scenario.shift))
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)", ("size", scenario.size))
        _write_scenario_tables(conn, scenario)


def load_current_scenario(db_path: str | Path = DEFAULT_DB_PATH) -> Scenario:
    with connect(db_path) as conn:
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        doctors = [
            Doctor(*row)
            for row in conn.execute(
                "SELECT id, name, skill, shift_start, shift_end FROM doctors ORDER BY id"
            ).fetchall()
        ]
        requests = [
            Request(*row)
            for row in conn.execute(
                """SELECT id, patient_name, service, duration, skill_needed,
                          earliest, latest, priority, arrival
                   FROM requests ORDER BY id"""
            ).fetchall()
        ]
    return Scenario(
        name=meta.get("scenario_name", "full_day_medium"),
        shift=meta.get("shift", "full_day"),
        size=meta.get("size", "medium"),
        doctors=doctors,
        requests=requests,
    )


def save_schedule(
    schedule: Schedule,
    note: str = "save",
    db_path: str | Path = DEFAULT_DB_PATH,
    record_version: bool = True,
    scenario: Scenario | None = None,
) -> None:
    """Persist active schedule and optionally push a version snapshot for undo."""
    active_scen = scenario or load_current_scenario(db_path=db_path)
    snapshot = {
        "appointments": [asdict(a) for a in schedule.appointments],
        "waitlist": list(schedule.waitlist),
        "method": schedule.method,
        "scenario": active_scen.to_dict(),
    }
    with connect(db_path) as conn:
        conn.execute("DELETE FROM appointments")
        conn.execute("DELETE FROM waitlist")
        conn.executemany(
            "INSERT INTO appointments (request_id, doctor_id, start, end) VALUES (?, ?, ?, ?)",
            [(a.request_id, a.doctor_id, a.start, a.end) for a in schedule.appointments],
        )
        conn.executemany(
            "INSERT INTO waitlist (request_id) VALUES (?)",
            [(rid,) for rid in schedule.waitlist],
        )
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('method', ?)", (schedule.method,))
        if record_version:
            conn.execute(
                "INSERT INTO schedule_versions (note, snapshot_json) VALUES (?, ?)",
                (note, json.dumps(snapshot)),
            )


def commit_state(
    scenario: Scenario,
    schedule: Schedule,
    note: str,
    event: Event | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    """Atomically persist updated scenario tables, optional event log, schedule, and undo snapshot."""
    with connect(db_path) as conn:
        _write_scenario_tables(conn, scenario)
        if event is not None:
            conn.execute(
                "INSERT INTO events (type, payload_json) VALUES (?, ?)",
                (event.type, json.dumps(event.payload)),
            )
    save_schedule(schedule, note=note, db_path=db_path, record_version=True, scenario=scenario)
    clear_pending_proposal(db_path=db_path)


def load_schedule(db_path: str | Path = DEFAULT_DB_PATH) -> Schedule:
    with connect(db_path) as conn:
        appts = [
            Appointment(*row)
            for row in conn.execute(
                "SELECT request_id, doctor_id, start, end FROM appointments ORDER BY doctor_id, start"
            ).fetchall()
        ]
        waitlist = [
            row[0] for row in conn.execute("SELECT request_id FROM waitlist ORDER BY request_id").fetchall()
        ]
        row = conn.execute("SELECT value FROM meta WHERE key = 'method'").fetchone()
        method = row[0] if row else ""
    return Schedule(appointments=appts, waitlist=waitlist, method=method)


def stage_pending_proposal(
    scenario: Scenario,
    schedule: Schedule,
    event: Event,
    note: str,
    diff_lines: list[str],
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    """Stage a dry-run proposal in SQLite meta without altering active appointments."""
    payload = json.dumps(
        {
            "note": note,
            "event": {"type": event.type, "payload": event.payload},
            "scenario": scenario.to_dict(),
            "appointments": [asdict(a) for a in schedule.appointments],
            "waitlist": list(schedule.waitlist),
            "method": schedule.method,
            "diff_lines": list(diff_lines),
        }
    )
    with connect(db_path) as conn:
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('pending_proposal', ?)", (payload,))


def load_pending_proposal(db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'pending_proposal'").fetchone()
    return json.loads(row[0]) if row else None


def clear_pending_proposal(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    with connect(db_path) as conn:
        conn.execute("DELETE FROM meta WHERE key = 'pending_proposal'")


def undo_last_schedule(db_path: str | Path = DEFAULT_DB_PATH) -> Schedule | None:
    """Pop the latest schedule snapshot and restore the one before it."""
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT version_id, snapshot_json FROM schedule_versions ORDER BY version_id DESC LIMIT 2"
        ).fetchall()
        if len(rows) < 2:
            return None
        latest_id = rows[0][0]
        prev_data = json.loads(rows[1][1])
        conn.execute("DELETE FROM schedule_versions WHERE version_id = ?", (latest_id,))
        if "scenario" in prev_data:
            _write_scenario_tables(conn, Scenario.from_dict(prev_data["scenario"]))

    restored = Schedule(
        appointments=[Appointment(**a) for a in prev_data["appointments"]],
        waitlist=list(prev_data["waitlist"]),
        method=prev_data.get("method", ""),
    )
    save_schedule(restored, db_path=db_path, record_version=False)
    clear_pending_proposal(db_path=db_path)
    return restored
