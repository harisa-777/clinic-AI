"""iCalendar (.ics) export for clinic schedules (explored tool #3)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

from icalendar import Calendar, Event as ICalEvent

from planner.models import Doctor, Request, Schedule


def schedule_to_ics_bytes(
    schedule: Schedule,
    doctors: list[Doctor],
    requests: list[Request],
    doctor_id: str | None = None,
    clinic_date: date | None = None,
) -> bytes:
    """Serialize a schedule (optionally filtered to one doctor) into RFC 5545 .ics bytes."""
    day = clinic_date or date(2026, 12, 30)
    base_dt = datetime.combine(day, time(9, 0))

    doc_map = {d.id: d for d in doctors}
    req_map = {r.id: r for r in requests}

    cal = Calendar()
    cal.add("prodid", "-//Smart Queue & Appointment Planner//CCP-C04//EN")
    cal.add("version", "2.0")

    for appt in sorted(schedule.appointments, key=lambda a: (a.doctor_id, a.start)):
        if doctor_id and appt.doctor_id != doctor_id:
            continue
        req = req_map.get(appt.request_id)
        doc = doc_map.get(appt.doctor_id)
        if req is None or doc is None:
            continue

        ev = ICalEvent()
        ev.add("uid", f"{appt.request_id}-{appt.doctor_id}@smart-queue-planner.local")
        ev.add("summary", f"[P{req.priority}] {req.patient_name} — {req.service} ({doc.name})")
        ev.add("dtstart", base_dt + timedelta(minutes=appt.start))
        ev.add("dtend", base_dt + timedelta(minutes=appt.end))
        ev.add(
            "description",
            f"Request: {req.id}\nPatient: {req.patient_name}\nPriority: {req.priority}\n"
            f"Doctor: {doc.name} ({doc.id}, skill={doc.skill})",
        )
        cal.add_component(ev)

    return cal.to_ical()


def export_schedule_ics(
    schedule: Schedule,
    doctors: list[Doctor],
    requests: list[Request],
    out_path: str | Path,
    doctor_id: str | None = None,
    clinic_date: date | None = None,
) -> Path:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        schedule_to_ics_bytes(schedule, doctors, requests, doctor_id=doctor_id, clinic_date=clinic_date)
    )
    return path
