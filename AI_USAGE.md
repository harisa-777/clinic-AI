# AI_USAGE.md – AI-Assisted Development Log

Development followed the five required stages (**Plan → Explore → Build → Verify → Reflect**) using **Antigravity** as the coding assistant under explicit developer constraints (`AGENTS.md`: keep logic simple, synthetic data only, validator-first, untouched FCFS baseline, dry-run + undo safety).

---

## Stage 1 – Plan
- **Goal:** Analyse the CCP C04 brief, lock down scope, data storage, UI layout, and workspace location (`D:\Projects\smart-queue-planner` to avoid filling `C:`), and strip out unnecessary complexity.
- **Representative Prompts:**
  1. *"my project is C04 analyze the whole file and all requirements as to what to submit give me a list of what files to submit and what should be in them layout a full plan"* -> Produced requirement breakdown and phased build plan.
  2. *"leave contributions empty for now / how will the ui of this appointment clinic look like / where will the data be stored"* -> Defined SQLite schema (`data/planner.db`) + Web Portal views + CLI commands.
  3. *"go ahead and no need to use overly complicated logics and extra things until i say so"* -> Simplified plan into `PLAN.md` (dropped extra rules engine, AC-3/LCV extras, and parked the optional LLM helper).

## Stage 2 – Explore
- Explored **OR-Tools CP-SAT** (`ortools.sat.python.cp_model`), **SQLite** (`sqlite3` snapshots), and **iCalendar** (`icalendar` RFC 5545 `VEVENT` generation) on Python 3.14.
- Verified wheel compatibility for Python 3.14 on Windows and directed `pip --cache-dir D:\pip-cache` so `C:` disk space remained untouched.

## Stage 3 – Build
- Built modular components one phase at a time:
  - `planner/models.py`, `planner/datasets.py` (9 static synthetic datasets across Morning, Half-Day, and Whole Day), `planner/db.py`
  - `planner/validate.py` (written before CSP solvers), `planner/fcfs.py`, `planner/metrics.py`
  - `planner/backtracking.py` (MRV + Forward Checking + branch-and-bound) & `planner/cpsat_solver.py`
  - `planner/repair_astar.py` (A\* + UCS toggle) & `planner/agent.py` (PEAS loop + dry-run/approve/undo)
  - `planner/ics_export.py`, `planner/cli.py`, `planner/server.py`, `web/`, `planner/benchmark.py`

## Stage 4 – Verify (Where AI Output Needed Correction)
1. **CP-SAT Variable Explosion Bug (Caught by Benchmark Test):**
   - *Issue:* The first CP-SAT draft created one boolean variable and optional interval for every `(request, doctor, 5-min start slot)` triple (~16,500 intervals on `large`), causing presolve to consume 4.3s and return 0 served requests within the time limit.
   - *Fix:* Replaced per-slot intervals with **one integer `start_slot` variable and one optional interval per compatible `(request, doctor)` pair**, dropping model size by ~80× and solving `small` in <100 ms and `large` reliably.
2. **Penalty Weight Trade-Off Bug (Caught by Solver Comparison):**
   - *Issue:* With routine `UNSERVED_PENALTY = 800` and urgent `5000`, CSP occasionally dropped two routine appointments to fit one urgent appointment on `small`, serving 18 patients vs FCFS's 19.
   - *Fix:* Raised base unserved penalties (`{1: 20000, 2: 13000, 3: 10000}`) so maximising total patients served strictly dominates wait-time adjustments while preserving priority ordering.
3. **Undo Consistency Across Dynamic Events:**
   - *Issue:* Restoring only `appointments` after a `cancel` or `walk_in` left the `requests` table out of sync with the restored schedule, which would trip `validate_schedule()`.
   - *Fix:* Included the `Scenario` state inside `schedule_versions` snapshots so `undo` atomically restores doctors, requests, appointments, and waitlist together (verified in `tests/test_repair_and_agent.py`).

## Stage 5 – Reflect
- Automated `pytest` suite (17 tests across 6 test files) validates hard constraints, all 9 static datasets, MRV+FC node reduction, A\* vs UCS optimality/node counts, immediate SQLite add/delete persistence, dry-run/approve/undo safety, `.ics` parsing, and end-to-end CLI & web server payloads.
