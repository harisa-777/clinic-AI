# DECISIONS.md – Architecture & Design Decisions

## D1 – Python + Dataclasses
- **Context:** Needed rapid implementation of custom search/CSP algorithms alongside OR-Tools, SQLite, calendar export, and a clean web UI.
- **Decision:** Python with standard `@dataclass` models (`Doctor`, `Request`, `Appointment`, `Schedule`, `Event`, `Scenario`).
- **Alternatives:** Java (heavier boilerplate for UI/charts), TypeScript/Node (weaker OR-Tools CP-SAT support).

## D2 – 5-Minute Integer Time Slots (09:00 = 0 to 17:00 = 480)
- **Context:** Continuous timestamps bloat backtracking branching factors and cannot be used directly in integer CP-SAT models.
- **Decision:** Represent all times as integer minutes from 09:00 snapped to 5-minute increments (96 slots per 8-hour day).
- **Trade-off:** Appointments cannot start on 1-minute boundaries, which matches real clinic booking grids.

## D3 – Dual CSP Solvers: Hand-Written Backtracking + OR-Tools CP-SAT
- **Context:** Course rubric grades algorithmic depth (cannot rely solely on library wrappers) while also requiring exploration of external tools.
- **Decision:** Built `planner/backtracking.py` from scratch (branch-and-bound with MRV variable ordering and forward checking) and `planner/cpsat_solver.py` using OR-Tools optional interval variables.
- **Compact CP-SAT formulation:** An initial per-slot boolean interval model created ~16,000 optional intervals on large days and stalled presolve; switching to **one integer `start_slot` variable and one optional interval per compatible `(request, doctor)` pair** reduced intervals to ~200 and made solving fast and reliable.

## D4 – Lexicographic-Style Unserved Penalties Over Wait Time
- **Context:** Early penalty tuning (`unserved = 800` for routine, `5000` for urgent) occasionally allowed dropping two routine patients to save one urgent patient, serving 1 fewer patient overall than FCFS.
- **Decision:** Set `UNSERVED_PENALTY = {1: 20000, 2: 13000, 3: 10000}` against wait weights `{1: 6, 2: 3, 3: 1}` per minute so serving more patients always dominates wait-time tweaks, and urgent patients strictly dominate routine ones when capacity is full.

## D5 – Hybrid Agent Strategy: Local A\* Repair vs Minimal-Change CP-SAT Re-solve
- **Context:** Re-solving from scratch after a single cancellation moves unrelated patients across doctors/times, causing unnecessary disruption. Conversely, local A\* over dozens of displaced appointments explodes combinatorially.
- **Decision:** The PEAS agent (`planner/agent.py`) checks how many appointments are displaced:
  - `<= 3` displaced (cancellations, walk-ins, short absences): runs **A\* search** over a bounded candidate set (`<= 8` local/waitlisted requests) with an admissible suffix lower-bound heuristic.
  - `> 3` displaced (e.g. a doctor leaving for half the day): escalates to **CP-SAT** with `move_penalty = 120` per moved appointment.

## D6 – SQLite Persistence & Version Snapshots for Undo
- **Context:** Patient additions and cancellations on the reception desk must persist immediately in `data/planner.db`, while still allowing reliable undo and dry-run previews for mass doctor reassignments.
- **Decision:** Adding or deleting a patient commits immediately to SQLite and pushes a snapshot (`Schedule` + `Scenario`) into `schedule_versions` so `undo` restores the exact prior state cleanly. Mass doctor-leave reassignments stage a dry-run preview in `meta['pending_proposal']` first.

## D7 – 9 Pre-Built Static Datasets Instead of On-the-Fly Random Generation
- **Context:** Random scenario generation added unnecessary UI clutter ("seed" inputs) and distracted from comparing fixed clinic workloads.
- **Decision:** Replaced dynamic generation with 9 curated static synthetic JSON datasets (`morning`, `half_day`, `full_day` × `small`, `medium`, `large`) in `data/samples/`. The Clinic Portal always runs across a Whole Day (`09:00–17:00`), while the Algorithm & AI Lab exposes full `Shift × Size` controls across all 9 datasets.

## D8 – Custom HTML/CSS/JS Frontend + Starlette JSON API
- **Context:** Ready-made Python dashboard frameworks impose rigid widget layouts and built-in toolbar clutter that detract from a clean clinic reception desk UI.
- **Decision:** Built a custom semantic HTML5, modern CSS Grid/Flexbox, and vanilla JS frontend (`web/`) served by a lightweight Starlette + Uvicorn JSON API (`planner/server.py`), separating the non-technical **Clinic Workspace** from the **Algorithm & AI Lab**.
