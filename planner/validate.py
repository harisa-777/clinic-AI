"""Hard-constraint validator for clinic schedules."""

from __future__ import annotations

from planner.models import DAY_END, DAY_START, SLOT_MINUTES, Doctor, Request, Schedule


def validate_schedule(
    schedule: Schedule,
    doctors: list[Doctor],
    requests: list[Request],
) -> list[str]:
    """Return a list of constraint violation strings (empty list = valid)."""
    violations: list[str] = []
    doc_map = {d.id: d for d in doctors}
    req_map = {r.id: r for r in requests}

    seen_requests: set[str] = set()
    by_doctor: dict[str, list[tuple[int, int, str]]] = {d.id: [] for d in doctors}

    for appt in schedule.appointments:
        if appt.request_id in seen_requests:
            violations.append(f"Duplicate assignment for request {appt.request_id}.")
        seen_requests.add(appt.request_id)

        req = req_map.get(appt.request_id)
        if req is None:
            violations.append(f"Unknown request {appt.request_id}.")
            continue

        doc = doc_map.get(appt.doctor_id)
        if doc is None:
            violations.append(f"Unknown doctor {appt.doctor_id} on request {appt.request_id}.")
            continue

        if req.duration <= 0:
            violations.append(f"Invalid duration for {req.id}: {req.duration}.")
        if appt.end - appt.start != req.duration:
            violations.append(
                f"Duration mismatch for {req.id}: got {appt.end - appt.start}, expected {req.duration}."
            )

        if appt.start < DAY_START or appt.end > DAY_END:
            violations.append(
                f"Clinic hours violation for {req.id}: [{appt.start}, {appt.end}] outside [{DAY_START}, {DAY_END}]."
            )

        if appt.start % SLOT_MINUTES != 0 or appt.end % SLOT_MINUTES != 0:
            violations.append(
                f"Slot alignment violation for {req.id}: [{appt.start}, {appt.end}] not on {SLOT_MINUTES}-min grid."
            )

        # H3: skill match
        if doc.skill != req.skill_needed:
            violations.append(
                f"Skill mismatch for {req.id}: doctor {doc.id} has '{doc.skill}', needs '{req.skill_needed}'."
            )

        # H2: inside patient's time window
        if appt.start < req.earliest or appt.end > req.latest:
            violations.append(
                f"Window violation for {req.id}: [{appt.start}, {appt.end}] outside [{req.earliest}, {req.latest}]."
            )

        # H4: inside doctor's shift
        if appt.start < doc.shift_start or appt.end > doc.shift_end:
            violations.append(
                f"Shift violation for {req.id} on {doc.id}: [{appt.start}, {appt.end}] "
                f"outside [{doc.shift_start}, {doc.shift_end}]."
            )

        by_doctor[doc.id].append((appt.start, appt.end, req.id))

    # H1: one patient at a time per doctor (no overlap)
    for doc_id, intervals in by_doctor.items():
        intervals.sort(key=lambda item: (item[0], item[1]))
        for i in range(1, len(intervals)):
            prev_start, prev_end, prev_req = intervals[i - 1]
            curr_start, curr_end, curr_req = intervals[i]
            if curr_start < prev_end:
                violations.append(
                    f"Overlap on doctor {doc_id}: {prev_req} [{prev_start}, {prev_end}] "
                    f"overlaps {curr_req} [{curr_start}, {curr_end}]."
                )

    if len(schedule.waitlist) != len(set(schedule.waitlist)):
        violations.append("Duplicate request IDs found in waitlist.")

    wait_set = set(schedule.waitlist)
    overlap_ids = seen_requests & wait_set
    if overlap_ids:
        violations.append(f"Requests both assigned and waitlisted: {sorted(overlap_ids)}.")

    missing_ids = set(req_map) - (seen_requests | wait_set)
    if missing_ids:
        violations.append(f"Requests missing from both appointments and waitlist: {sorted(missing_ids)}.")

    return violations
