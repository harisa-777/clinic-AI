# Smart Queue & Appointment Planner (CCP C04) — Complete Project Walkthrough, Mechanics & Simplification Guide

This document explains **every single folder, file, and algorithm** in your project as it stands right now, checks everything side-by-side against your CCP C04 requirements, and gives you a clear **Simplification Plan** so the codebase feels easy to hold in your head and defend in a viva.

---

## 1. The Big Picture in 60 Seconds (Why It Feels Big, and Why the Core Is Actually Small)

Right now the project has **~50 files**, which looks intimidating at first glance — **but 70% of those files are static data, benchmark outputs, docs, and CSS styling**.

The actual **AI brain** of your project is only **5 small Python files (~700 lines total)**:
1. `validate.py` (66 lines) — checks the 4 clinic rules (no double-booking, right doctor skill, inside patient window, inside doctor shift).
2. `fcfs.py` (52 lines) — the "dumb" First-Come-First-Served baseline to beat.
3. `backtracking.py` (134 lines) — **Course Topic 1 (CSP):** your own hand-written solver using MRV + Forward Checking.
4. `cpsat_solver.py` (121 lines) — **Explored Tool 1:** Google OR-Tools CP-SAT industrial solver.
5. `repair_astar.py` (201 lines) + `agent.py` (198 lines) — **Course Topics 2 & 3 (A\* Search + PEAS Agent):** reacts to cancellations, walk-ins, and absent doctors with minimal disruption.

Everything else is just **plumbing around those 5 files**:
- **Storage & Datasets:** `models.py`, `datasets.py`, `db.py`, `ics_export.py`, and the 9 JSON files in `data/samples/`.
- **Interfaces:** `server.py` + `web/` (the CarePulse HTML/CSS/JS UI) and `cli.py` (terminal commands).
- **Proof & Grading Deliverables:** `planner/benchmark.py`, `results/`, `tests/`, and the `.md` documentation files.

```mermaid
flowchart LR
    subgraph DATA["1. Data & Storage"]
        JSON["9 Static JSON Datasets\n(data/samples/)"]
        DB[("SQLite DB\n(data/planner.db)")]
    end

    subgraph BRAIN["2. AI Core (Only 5 Files)"]
        FCFS["fcfs.py\n(Baseline)"]
        BT["backtracking.py\n(Own CSP)"]
        CP["cpsat_solver.py\n(OR-Tools)"]
        AG["agent.py\n(PEAS Agent)"]
        AS["repair_astar.py\n(A* Search)"]
        VAL["validate.py\n(Rule Checker)"]
    end

    subgraph UI["3. Interfaces & Outputs"]
        WEB["server.py + web/\n(HTML/CSS/JS Portal & AI Lab)"]
        CLI["cli.py\n(Terminal Commands)"]
        ICS["ics_export.py\n(.ics Calendar)"]
    end

    JSON --> BRAIN --> VAL --> DB
    DB <--> WEB
    DB <--> CLI
    DB --> ICS
```

---

## 2. Complete Folder-by-Folder & File-by-File Inventory (Nothing Left Out)

Below is **every single folder and file** currently inside `D:\Projects\smart-queue-planner\`, including hidden folders and cache files.

### A. Hidden / Local Environment & Cache Folders (Never Committed or Zipped)

| Folder | What It Is | Verdict for Simplification / Submission |
|---|---|---|
| `.venv/` | Your local Python 3.14 virtual environment containing installed libraries (`ortools`, `starlette`, `uvicorn`, `pandas`, `matplotlib`, `icalendar`, `typer`, `rich`, `pytest`). | **Keep locally** to run the app; **exclude from Git and final submission ZIP** (already in `.gitignore`). |
| `.pytest_cache/` (`.pytest_cache/v/cache/*`) | Auto-created by `pytest` to remember which tests passed or failed last run. | Auto-generated cache. **Delete before zipping** (already in `.gitignore`). |
| `planner/__pycache__/`, `evaluation/__pycache__/`, `tests/__pycache__/` | Auto-created Python bytecode (`.pyc`) caches generated whenever Python imports modules. | Auto-generated cache. **Delete before zipping** (already in `.gitignore`). |

---

### B. Root Configuration & Documentation Files (12 Files)

| File | Lines | Purpose | Viva / Simplification Suggestion |
|---|---:|---|---|
| `README.md` | 76 | Main front-door project documentation: problem overview, Mermaid architecture diagram, course-concept mapping table, setup commands, web/CLI usage, and 9-dataset benchmark results. | **Mandatory CCP file — Keep.** Add a 4-row PEAS summary box if your instructor checks README first. |
| `AGENTS.md` | 18 | Coding rules & guardrails for AI coding agents (keep logic simple, synthetic data only, untouched FCFS baseline, 5-min integer slots). | **Mandatory CCP file — Keep as-is** (already super short and clean). |
| `DECISIONS.md` | 30 | Architectural Decision Records (why Python, why 5-min slots, why two CSP solvers, penalty weights, hybrid A\*/CP-SAT repair, SQLite undo, 9 static datasets, custom HTML/CSS/JS frontend). | **Mandatory CCP file — Keep.** Great viva cheat-sheet to read 10 minutes before your defense. |
| `FLOW.md` | 48 | End-to-end data flow from JSON dataset input -> domain building -> solver -> validator -> SQLite -> dynamic events -> repair -> UI / `.ics` output, with flowchart & sequence diagrams. | **Mandatory CCP file — Keep.** Note: update the sequence diagram slightly if we remove the dry-run staging banner for doctor leave (see Section 5). |
| `AI_USAGE.md` | 31 | Compulsory AI-assisted engineering log covering **Plan -> Explore -> Build -> Verify -> Reflect**, prompts used, and 3 real bugs caught and fixed (CP-SAT variable explosion, penalty weights, undo sync). | **Mandatory CCP file — Keep.** Instructors love seeing honest examples where AI code initially failed and how you fixed it. |
| `CONTRIBUTING.md` | 4 | Empty headings template (`Team members`, `Responsibilities`, `Contributions`) as you requested earlier. | **Mandatory CCP file — Keep**, and fill in your name/roll number before final submission. |
| `REFLECTION.md` | 15 | Honest engineering reflection: scaling limits of backtracking vs CP-SAT, throughput vs urgency trade-off, and limitations of OR-Tools, SQLite, `.ics`, and fixed durations. | **Mandatory CCP file — Keep.** Directly answers common viva questions about *"where does your system fail?"* |
| `PLAN.md` | 86 | Our internal working master plan written before coding started. | **CAN REMOVE before submission.** Not required by the CCP brief, and `README.md` + `DECISIONS.md` already cover everything in it. |
| `requirements.txt` | 9 | Pinned Python packages (`ortools`, `icalendar`, `typer`, `rich`, `pandas`, `matplotlib`, `starlette`, `uvicorn`, `pytest`). | **Mandatory CCP file — Keep as-is.** Zero bloat (only 9 packages). |
| `.env.example` | 4 | Template showing optional environment settings (`DB_PATH`, `SLOT_MINUTES`, `SOLVER_TIME_LIMIT`) with zero secrets. | **Mandatory CCP file — Keep.** *(Note: right now the Python code uses constants in `models.py`/`db.py` rather than reading `os.getenv`; we can either read `os.getenv` in 3 lines so `.env.example` is genuinely wired up, or keep it as config documentation.)* |
| `.gitignore` | 8 | Prevents `.venv/`, `__pycache__/`, `.pytest_cache/`, `.env`, `data/*.db`, and temporary `outputs/*` from being committed to Git. | **Mandatory repo hygiene — Keep as-is.** |
| `pytest.ini` | 3 | Tells `pytest` to look in `tests/` and add `.` to `PYTHONPATH`. | **Keep** (tiny 3-line helper so `pytest` works cleanly on Windows). |

---

### C. `data/` Folder — Database & The 9 Static Datasets

| Folder / File | Size / Lines | Purpose | Simplification Suggestion |
|---|---:|---|---|
| `data/planner.db` | ~148 KB | Active local **SQLite database** storing your Clinic Portal's current doctors, patient requests, booked appointments, waiting list, event log, and undo history (`schedule_versions`). Whenever you add or delete a patient in the web UI, it saves directly here. | **Keep locally** (gitignored; automatically recreated from `full_day_medium.json` if deleted). **Do not include in final `.zip`.** |
| `data/samples/.gitkeep` | 0 lines | Empty placeholder created in Phase 0 when `data/samples/` had no files. | **REMOVE.** The folder now has 9 real JSON files, so `.gitkeep` is useless clutter. |
| `data/samples/morning_small.json` | 228 lines | Static dataset #1: Morning shift (`09:00–12:00`), **3 doctors, 18 patient requests**. | **Keep** (part of your 3 × 3 dataset matrix). |
| `data/samples/morning_medium.json` | 305 lines | Static dataset #2: Morning shift (`09:00–12:00`), **3 doctors, 25 patient requests**. | **Keep.** |
| `data/samples/morning_large.json` | 422 lines | Static dataset #3: Morning shift (`09:00–12:00`), **4 doctors, 35 patient requests**. | **Keep.** |
| `data/samples/half_day_small.json` | 316 lines | Static dataset #4: Half-Day shift (`09:00–14:00`), **3 doctors, 26 patient requests**. | **Keep.** |
| `data/samples/half_day_medium.json` | 543 lines | Static dataset #5: Half-Day shift (`09:00–14:00`), **4 doctors, 46 patient requests**. | **Keep.** |
| `data/samples/half_day_large.json` | 726 lines | Static dataset #6: Half-Day shift (`09:00–14:00`), **5 doctors, 62 patient requests**. | **Keep.** |
| `data/samples/full_day_small.json` | 565 lines | Static dataset #7: Whole-Day shift (`09:00–17:00`), **4 doctors, 48 patient requests**. | **Keep.** |
| `data/samples/full_day_medium.json` | 902 lines | Static dataset #8: Whole-Day shift (`09:00–17:00`), **5 doctors, 78 patient requests** (**default Clinic Portal dataset**). | **Keep.** |
| `data/samples/full_day_large.json` | 1,283 lines | Static dataset #9: Whole-Day shift (`09:00–17:00`), **6 doctors, 112 patient requests**. | **Keep.** |

---

### D. `planner/` Folder — All Python Source Code (13 Files)

| File | Lines | Exact Purpose | What Can Be Simplified |
|---|---:|---|---|
| `planner/__init__.py` | 1 | Marks `planner/` as a Python package. | **Keep as-is** (1 line). |
| `planner/models.py` | 70 | Defines the data structures (`Doctor`, `Request`, `Appointment`, `Schedule`, `Event`, `Scenario`) and time converters (`minutes_to_hhmm`, `hhmm_to_minutes`). | **Keep as-is.** Very clean, short, and easy to read in a viva. |
| `planner/datasets.py` | 41 | Lists the 4 clinic services (`General Consult`, `Follow-up Check`, `Dental Check`, `Lab Test`), the 3 shifts (`morning`, `half_day`, `full_day`), the 3 sizes (`small`, `medium`, `large`), and loads/saves JSON files from `data/samples/`. | **Keep as-is** (only 41 lines; `DEFAULT_CLINIC_DATASET` constant on line 24 is unused and can be deleted). |
| `planner/validate.py` | 66 | **The Rule Referee.** Checks any `Schedule` for violations: duplicate bookings, wrong duration, wrong doctor skill, outside patient `[earliest, latest]` window, outside doctor `[shift_start, shift_end]`, overlapping appointments on the same doctor, or missing requests. | **Keep as-is.** Crucial for viva — every solver and repair passes through this function. |
| `planner/fcfs.py` | 52 | **Baseline Scheduler.** Sorts requests by `arrival` time and places each patient in the earliest free 5-minute slot on a matching doctor, ignoring priority. | **Keep untouched** (required baseline). Super easy to explain (52 lines). |
| `planner/metrics.py` | 67 | Calculates performance numbers: `served`, `missed`, `urgent_missed`, `avg_wait_min`, `urgent_avg_wait_min`, `weighted_wait`, and rescheduling disruption (`moves`, `minutes_shifted`) vs a previous schedule. | **Keep as-is** (67 lines, very clean). |
| `planner/backtracking.py` | 134 | **Course Topic 1 (Own CSP Solver).** Builds legal `(doctor, start)` domains per patient (`build_domains`), then runs branch-and-bound recursive backtracking using **MRV** (urgent + smallest domain first) and **Forward Checking** (prunes overlapping slots from remaining patients). Includes `use_mrv_fc` flag to compare node counts with/without heuristics. | **Keep.** Already compact (134 lines) and high-value for viva marks (40-mark technique depth). |
| `planner/cpsat_solver.py` | 121 | **Explored Tool 1 (OR-Tools CP-SAT).** Models each compatible `(request, doctor)` pair as an optional CP-SAT interval variable (`new_optional_interval_var`) with `add_no_overlap` per doctor, minimising unserved penalties + priority-weighted wait (+ optional move penalty when re-solving after a doctor leaves). | **CAN SIMPLIFY (~30 lines shorter):** Lines 59–82 create 6 extra CP-SAT helper variables per pair (`sh_`, `df_`, `mv_`) just to measure exact shifted minutes during `doctor_away` re-solves. Replacing that block with a simple boolean *"did this patient leave their original `(doctor, start)` slot?"* penalty gives virtually identical schedules in **5 lines instead of 30**, making the file much easier to explain in a viva! |
| `planner/repair_astar.py` | 201 | **Course Topic 2 (Informed Search — A\*).** Picks up to 8 local candidate requests affected by a cancellation or walk-in (`select_repair_candidates`), computes an admissible suffix lower-bound heuristic `h(idx)`, runs **A\* priority-queue search** (`heapq`) to find the lowest-cost repair, and formats before/after diff lines (`format_diff`). Also supports `use_heuristic=False` (Uniform-Cost Search, `h=0`) for comparison. | **Keep core A\* logic.** Minor cleanup: `format_diff` lines are later re-formatted again in `server.py` (`_plain_diff_lines`); unifying diff formatting in one place saves ~30 duplicate lines. |
| `planner/agent.py` | 198 | **Course Topic 3 (PEAS Agent).** Defines `PEAS_SPEC`, perceives an `Event` (`cancel`, `walk_in`, `doctor_away`), decides between **A\* local repair** (`<= 3` displaced patients) vs **CP-SAT re-solve** (`> 3` displaced patients), validates the result, and either saves immediately to SQLite or stages a dry-run proposal. | **CAN SIMPLIFY (~65 lines shorter):** Right now `agent.py` duplicates raw SQL `DELETE/INSERT` queries from `db.py` (`_commit_scenario_and_schedule`) and manages JSON `pending_proposal` blobs in SQLite. Moving DB writes cleanly into `db.py` and making dry-run a pure in-memory preview (`approve=False` simply doesn't write to DB!) cuts `agent.py` down to ~120 super-clean lines. |
| `planner/db.py` | 236 | **Explored Tool 2 (SQLite).** Creates tables (`meta`, `doctors`, `requests`, `appointments`, `waitlist`, `schedule_versions`, `events`), saves/loads active state, and implements `undo_last_schedule()` by popping snapshots from `schedule_versions`. | **CAN SIMPLIFY (~75 lines shorter):** Contains 3 dead/unused functions (`add_or_update_request`, `update_doctor`, `save_pending_proposal`) and repeats `INSERT INTO doctors/requests` in two places. Cleaning dead functions + deduplicating saves drops `db.py` to ~150 easy lines. |
| `planner/ics_export.py` | 54 | **Explored Tool 3 (Calendar Export).** Converts booked `Schedule` appointments into standard RFC 5545 `.ics` calendar bytes/files (`VEVENT` items) openable in Outlook, Apple Calendar, or Google Calendar. | **Keep as-is** (54 lines, super clean). |
| `planner/cli.py` | 230 | Terminal command-line interface (`Typer` + `Rich` tables) providing 10 commands: `datasets`, `load`, `solve`, `cancel`, `approve`, `undo`, `simulate`, `export`, `benchmark`, `serve`. | **CAN SIMPLIFY (~80 lines shorter):** You have 10 CLI commands because we built the CLI before the web app. Trimming redundant CLI commands (e.g., keeping `serve`, `solve`, `simulate`, `benchmark`, `export`, `undo`) makes it much less overwhelming while keeping full CLI capability. |
| `planner/server.py` | 503 | **Web Backend (Starlette + Uvicorn).** Serves the `web/` frontend on `http://127.0.0.1:8000` and exposes JSON API endpoints (`/api/state`, `/api/session`, `/api/book`, `/api/cancel`, `/api/doctor-leave`, `/api/proposal/*`, `/api/undo`, `/api/export.ics`, and `/api/lab/*` for the AI Lab). | **CAN SIMPLIFY (~100 lines shorter):** If `Doctor Early Leave` saves immediately with Undo (just like `Add Patient` and `Delete Patient` already do!), we can remove `_PENDING_DIFF_CACHE`, `/api/proposal/approve`, and `/api/proposal/discard` completely! |

---

### E. `evaluation/` Folder (1 File)

| File | Lines | Exact Purpose | Simplification Suggestion |
|---|---:|---|---|
| `evaluation/benchmark.py` | 156 | Loops through all **9 static datasets**, runs `fcfs`, `backtrack`, and `cpsat` (plus `no_repair`, `astar_repair`, `ucs_repair`, `scratch_cpsat`), saves CSV tables, and plots the two `matplotlib` bar-chart PNGs into `results/`. | **MOVE & MERGE:** Having an entire top-level `evaluation/` folder for **one single file** adds folder clutter. Moving `benchmark.py` into `planner/benchmark.py` eliminates the `evaluation/` folder completely! Also stop writing both `solver_benchmark.csv` and `solver_summary.csv` (they are identical!). |

---

### F. `web/` Folder — Custom HTML, CSS & Vanilla JS Frontend (3 Files)

| File | Lines | Exact Purpose | Simplification Suggestion |
|---|---:|---|---|
| `web/index.html` | 710 | Single-page HTML5 shell containing the left sidebar (`CarePulse`), top search bar, 5 Clinic Portal views (`Dashboard`, `Patients`, `Appointments`, `Doctors`, `Departments`), 1 separate technical view (`Algorithm & AI Lab` with the 3×3 dataset grid, live solver/repair runners, benchmark tables/charts, and PEAS cards), and the `<dialog>` booking modal. | **CAN SIMPLIFY (~180 lines shorter):** The `Departments` view and `Patients` view mostly repeat information already visible on `Dashboard` and `Appointments`. Consolidating the Clinic Portal from **5 sidebar tabs -> 3 crisp tabs** (`Dashboard`, `Appointments & Timeline`, `Doctors & Shifts`) makes the UI tighter and removes ~180 lines of HTML + JS! |
| `web/styles.css` | 953 | Light-theme SaaS styling: CSS variables, sidebar/topbar grid, double-framed KPI cards, responsive tables, horizontal appointment timeline blocks, 3×3 dataset tiles, modal `<dialog>` backdrop rules, and mobile media query. | **Keep** (pure visual CSS — zero algorithmic complexity you'd be quizzed on in an AI viva, and trims naturally if we drop redundant tabs/proposal banner). |
| `web/app.js` | 698 | Client-side JavaScript: fetches `/api/state`, draws the smooth SVG cubic-Bezier hourly flow curve (`renderFlowSvg`), renders tables and the doctor Gantt timeline (`renderTimeline`), handles live search filtering, submits Add/Delete/Leave/Undo actions, and runs AI Lab comparisons. | **CAN SIMPLIFY (~100 lines shorter):** Removing the extra `Departments` tab rendering and the `proposal-banner` approve/discard handlers makes `app.js` noticeably leaner. |

---

### G. `results/` Folder — Benchmark Evidence (7 Files)

| File | Size / Lines | Exact Purpose | Simplification Suggestion |
|---|---:|---|---|
| `results/.gitkeep` | 0 lines | Empty folder placeholder from Phase 0. | **REMOVE.** Folder is already populated. |
| `results/solver_benchmark.csv` | 28 lines | 27 rows (9 datasets × 3 solvers) + header showing `served`, `missed`, `urgent_missed`, `avg_wait_min`, `solve_time_ms`, `nodes`. | **REMOVE DUPLICATE:** Currently 100% identical to `solver_summary.csv`! Keep only `solver_summary.csv`. |
| `results/solver_summary.csv` | 28 lines | Exact same 27 rows read by the AI Lab table and documented in `README.md`. | **Keep.** |
| `results/solver_comparison.png` | ~45 KB | Grouped bar chart comparing Mean Missed Appointments and Mean Urgent Missed across Morning, Half-Day, and Whole-Day shifts. | **Keep** (embedded in AI Lab & visual proof for demo/README). |
| `results/repair_benchmark.csv` | 37 lines | Per-dataset raw rows (9 datasets × 4 repair strategies = 36 rows) for cancellation repair. | **Keep** (raw per-dataset evidence backing up `repair_summary.csv`). |
| `results/repair_summary.csv` | 5 lines | Mean across all 9 datasets for `no_repair`, `astar_repair`, `ucs_repair`, and `scratch_cpsat`. | **Keep.** |
| `results/repair_comparison.png` | ~49 KB | Bar charts showing Rescheduling Disruption (Mean Moves) and Search Effort (Mean Nodes) across the 4 repair strategies. | **Keep.** |

---

### H. `outputs/` Folder — Sample Exports (4 Files)

| File | Lines | Exact Purpose | Simplification Suggestion |
|---|---:|---|---|
| `outputs/samples/.gitkeep` | 0 lines | Empty folder placeholder from Phase 0. | **REMOVE.** |
| `outputs/samples/schedule.ics` | 628 lines | Sample RFC 5545 iCalendar export of the 78 appointments from `full_day_medium` (proves `.ics` export works). | **Keep** (required sample output evidence). |
| `outputs/samples/schedule.csv` | 20 lines | Older CSV export from an earlier run (`R011`..`R020` IDs from before the `P-001` 9-dataset switch!). | **REMOVE or regenerate.** Outdated IDs (`R011`) from before the 9-dataset update; `schedule.ics` + `results/*.csv` already cover sample outputs, or regenerate it cleanly if kept. |
| `outputs/samples/repair_diff.txt` | 1 line | Older 1-line sample repair diff text file (`- CANCELLED R004...`). | **REMOVE or regenerate** with a multi-line `P-xxx` A\* repair example. |

---

### I. `tests/` Folder — Automated Pytest Suite (6 Files, 17 Tests Total)

| File | Lines | What It Tests | Simplification Suggestion |
|---|---:|---|---|
| `tests/test_setup.py` | 4 | Just checks `import planner, ortools, icalendar`. | **REMOVE.** Completely redundant now that 5 real test files import everything. |
| `tests/test_data_layer.py` | 45 | Tests `HH:MM <-> minutes` math, checks all 9 static JSON datasets exist and load, and tests SQLite save + `undo`. | **Keep** (can merge with `test_validate_and_fcfs.py` if you want fewer files). |
| `tests/test_validate_and_fcfs.py` | 71 | Proves `validate_schedule` catches every violation (overlap, skill, window, shift), proves `FCFS` passes validation on all 9 datasets, and checks wait/move metrics math. | **Keep.** |
| `tests/test_csp_solvers.py` | 45 | Proves `backtracking` and `cpsat` pass validation, beat `FCFS` when an urgent patient has a tight window, and proves `MRV + Forward Checking` expands fewer nodes than plain backtracking. | **Keep** (direct rubric evidence for Course Topic 1). |
| `tests/test_repair_and_agent.py` | 91 | Proves `A*` finds the same optimal repair as `UCS` (`h=0`) with fewer/equal nodes, tests dry-run/approve/undo, and proves the PEAS agent escalates to `CP-SAT` when a doctor absence displaces `> 3` patients. | **Keep** (direct rubric evidence for Course Topics 2 & 3). |
| `tests/test_export_and_cli.py` | 42 | Proves `.ics` export parses as valid `VEVENT` records and tests CLI `datasets -> solve -> cancel -> undo -> export`. | **Keep** (can merge with `test_web_server.py` into a single `test_interfaces.py`). |
| `tests/test_web_server.py` | 49 | Checks `web/index.html` has `<dialog>`, verifies `/api/state` JSON structure, and proves adding & deleting patients persists immediately to SQLite. | **Keep** (or merge into `test_interfaces.py` so `tests/` has just **4 clean files** instead of 6). |

---

## 3. Core Mechanics Explained Simply (For Your Understanding & Viva)

Here is how every piece of your engine actually works under the hood, in plain English.

### Mechanic 1: 5-Minute Slot Time Math (`planner/models.py`)
- Instead of messy `datetime` objects inside the AI solvers, the clinic day (`09:00` to `17:00`) is stored as **integer minutes from `09:00`**, snapped to **5-minute steps**:
  - `09:00` = `0`, `09:05` = `5`, `10:30` = `90`, `14:00` = `300`, `17:00` = `480`.
- **Why?** Backtracking search only has to try discrete 5-minute start times (`0, 5, 10, ...`) instead of continuous seconds, and OR-Tools CP-SAT *requires* integers.

### Mechanic 2: Hard Constraints & Cost Objective (`validate.py` & `backtracking.py`)
- **4 Hard Rules (cannot ever be broken):**
  1. **No Overlap:** One doctor can only treat one patient at a time (`start_A < end_B` and `start_B < end_A` is forbidden).
  2. **Time Window:** Appointment `[start, end]` must sit inside the patient's `[earliest, latest]` availability.
  3. **Skill Match:** Doctor's `skill` (`general`, `dental`, or `lab`) must equal the request's `skill_needed`.
  4. **Doctor Shift:** Appointment `[start, end]` must sit inside the doctor's working hours `[shift_start, shift_end]`.
- **Soft Goal (what the AI minimises):**
  $$\text{Total Cost} = \sum_{\text{missed } r} \text{UnservedPenalty}(p_r) + \sum_{\text{served } r} w(p_r) \cdot (\text{start}_r - \text{earliest}_r)$$
  - Missing a patient costs huge points (`20,000` for Emergency P1, `13,000` for Priority P2, `10,000` for Standard P3).
  - Waiting costs `6` points/min for P1, `3` points/min for P2, `1` point/min for P3.
  - Because `10,000` is way bigger than any possible wait time, the AI **always serves as many patients as physically possible first**, prioritises **Emergency patients above Standard ones** when slots run out, and **minimises waiting time** among served patients.

### Mechanic 3: Why FCFS Fails and Both CSP Solvers Win
- **`fcfs.py` (Baseline):** Sorts patients purely by when they booked (`arrival`). Routine patients often book early in the morning with wide flexible windows (e.g., *"anytime 09:30–12:30"*), so FCFS hands them the prime early slots (`09:30–09:50`). Five minutes later, an Emergency patient arrives needing `09:30–09:55` urgently — the slot is gone, so FCFS drops the Emergency patient onto the waiting list!
- **`backtracking.py` (Your Own CSP):**
  1. **Node Consistency (`build_domains`):** Pre-computes every valid `(doctor, start)` slot for each patient (checking skill, window, and shift up front).
  2. **MRV (Minimum Remaining Values):** Picks **Emergency patients and patients with the fewest legal slots first**, locking in tight urgent windows before flexible routine patients take them.
  3. **Forward Checking:** Whenever a patient is placed on `D1` at `09:30–09:50`, it immediately deletes overlapping `D1` slots from all remaining unassigned patients' domains so conflicts are detected early.
  4. **Branch & Bound:** Tracks `best_cost` found so far; if a partial branch's `cost_so_far >= best_cost`, it prunes (skips) that entire subtree immediately.
- **`cpsat_solver.py` (OR-Tools CP-SAT):**
  - Creates **one boolean variable `lit` and one integer `start_slot` variable** per compatible `(request, doctor)` pair, wrapped in `NewOptionalIntervalVar`, and adds `AddNoOverlap` per doctor.
  - Solves globally using C++ SAT/clause-learning + branch-and-cut, scaling smoothly to `full_day_large` (112 patients).

### Mechanic 4: Dynamic Schedule Repair with A\* Search (`repair_astar.py`)
- **The Problem:** Suppose 78 patients are already booked for the day and patient `P-012` cancels at `10:00`. If you re-run CP-SAT from scratch on the remaining 77 patients, our benchmark proved it **reshuffles ~28 existing patients** (668 shifted minutes!) just to shave a few minutes of wait time — chaos for a real clinic!
- **How `repair_astar.py` fixes this:**
  1. Freezes almost everyone in place and picks a small **local candidate pool (`<= 8` requests)**: waitlisted patients who need the freed doctor's skill + a few nearby waiting patients who could move into the earlier slot (or a newly arrived walk-in).
  2. Runs **A\* Search** over those candidates:
     - **`g(state)` (cost so far):** wait-time cost + `MOVE_PENALTY (120)` + shifted minutes if an already-booked candidate is moved from their original slot (staying in their original slot adds `0` move penalty).
     - **`h(idx)` (admissible heuristic):** for each remaining unassigned candidate from `idx` to the end, takes that candidate's **cheapest single slot cost ignoring conflicts with other candidates**, and sums them up (`suffix_lb[idx]`).
     - **Why `h` is 100% admissible (key viva question!):** Ignoring conflicts between remaining candidates is a *relaxed problem* — conflicts can only block cheap slots and make the true cost *higher*, never lower. Therefore `h(n) <= true remaining cost h*(n)` always holds, guaranteeing A\* finds the **exact optimal local repair** while expanding **~390× fewer nodes than Uniform-Cost Search (`h = 0`)** (`1,861` nodes vs `727,313` nodes across the 9 datasets!).

### Mechanic 5: The PEAS Agent (`agent.py`)
- **Sensors (Perceive):** Receives an `Event`:
  - `cancel` (patient cancelled/deleted)
  - `walk_in` (new patient added at reception)
  - `doctor_away` (doctor leaves early from `from_min` onward)
- **Decision Rule (Decide):** Checks how many booked appointments were knocked out (`displaced`):
  - **Small disruption (`<= 3` displaced — all single bookings & cancellations):** Uses fast, low-disruption **A\* local repair**.
  - **Large disruption (`> 3` displaced — e.g., a doctor goes home at `10:30 AM` leaving 8 patients stranded):** Escalates automatically to **CP-SAT minimal-change re-solve** across all remaining doctors of that department.
- **Actuators (Act):** Runs `validate_schedule()` on the new plan (refuses to save if any rule is broken) and commits to SQLite `data/planner.db` while pushing a full snapshot (`Schedule` + `Scenario`) onto `schedule_versions` so **Undo** restores the exact prior state in one click.

---

## 4. Side-by-Side Audit Against Your Initial CCP C04 Requirements

| CCP C04 Requirement | How Our Project Currently Fulfills It | Status | What Is Extra / Can Be Simplified |
|---|---|---|---|
| **Assign appointments under time windows, priority rules & limited resources** | Patients have `[earliest, latest]` windows & priorities `1..3`; doctors have `skill` (`general`/`dental`/`lab`) & shifts `[shift_start, shift_end]`. Checked by `validate.py`. | **100% Fulfilled** | Nothing extra here — our 4 hard constraints are already the cleanest minimum set. |
| **Revise plans after cancellations (& uncertainty)** | Handles `cancel`, `walk_in` (new patient), and `doctor_away` (doctor early leave). | **Exceeded** | Brief strictly says *"revise plans after cancellations"* (plus uncertainty). Keeping `walk_in` (Add Patient) and `cancel` (Delete Patient) + `doctor_away` is great, though `doctor_away` is the one place adding staging-banner complexity (easy to streamline!). |
| **>= 3 Course Topics mapped to working components** | 1. **CSP** (`backtracking.py` MRV+FC)<br>2. **Informed Search** (`repair_astar.py` A\*)<br>3. **Agents/PEAS** (`agent.py`) | **100% Fulfilled** | Each topic has its own dedicated file + dedicated unit test. Do **not** remove any of these 3! |
| **>= 2 Tools explored beyond class (plus limitations)** | 1. **OR-Tools CP-SAT** (`cpsat_solver.py`)<br>2. **SQLite** (`db.py`)<br>3. **`.ics` Calendar Export** (`ics_export.py`)<br>*(+ Starlette/Uvicorn web API)* | **Exceeded (3+ tools, min was 2)** | All 3 were explicitly suggested for C04 in the brief, and `ics_export.py` is only 54 lines — keep all 3, they earn easy Exploration marks. |
| **Baseline comparison (FCFS) & Metrics (missed, wait, rescheduling cost)** | `fcfs.py` compared against `backtrack` & `cpsat` across all **9 datasets**; `repair_astar.py` compared against `no_repair`, `ucs_repair`, and `scratch_cpsat` with CSVs + PNG plots in `results/`. | **100% Fulfilled** | Right now `results/` saves **two identical solver CSVs** (`solver_benchmark.csv` and `solver_summary.csv`). Delete the duplicate CSV. |
| **Runnable CLI / App (GUI optional)** | Both a **10-command Typer CLI** (`cli.py`) AND a **full HTML/CSS/JS Web App** (`server.py` + `web/`) with 5 clinic tabs + 1 AI Lab tab. | **Heavily Exceeded** | **Biggest source of "overwhelming" feeling!** A GUI was optional, and we built a 5-tab SaaS clinic portal + AI Lab + 10-command CLI. We can trim the Clinic Portal from **5 tabs -> 3 tabs** and trim the CLI from **10 commands -> 5 core commands** without losing a single feature! |
| **Safety: Synthetic data only, dry-run / approval, and undo** | 9 synthetic JSON datasets; `undo` via SQLite `schedule_versions` snapshots; immediate save on Add/Delete Patient + dry-run preview on `doctor_away` & `cli cancel --dry-run`. | **100% Fulfilled** | Storing `pending_proposal` inside SQLite `meta` adds ~80 lines of extra code across 4 files. Making dry-run a pure read-only preview (no DB table staging needed!) simplifies `db.py`, `agent.py`, `server.py`, and `app.js` dramatically. |
| **9 Required Documentation Files** | `README.md`, `AGENTS.md`, `DECISIONS.md`, `FLOW.md`, `AI_USAGE.md`, `CONTRIBUTING.md`, `REFLECTION.md`, `requirements.txt`, `.env.example` all present. | **100% Fulfilled** | `PLAN.md` is an extra 10th doc not requested by the brief — can be deleted before final submission. |

---

## 5. Practical Simplification Menu (Keep Same Functionality, Make Structure & Code Simpler)

If you want me to slim the project down next so it is **super easy to read line-by-line before your viva**, here are the 3 tiers of cleanup we can apply (you can pick any or all of them):

### Tier 1 — Instant Clutter Cleanup (Deletes 8 Unnecessary Files & 1 Whole Folder, Zero Behavior Change)
1. **Delete empty `.gitkeep` files:** `data/samples/.gitkeep`, `outputs/samples/.gitkeep`, `results/.gitkeep`.
2. **Delete duplicate/outdated output files:** `results/solver_benchmark.csv` (duplicate of `solver_summary.csv`), `outputs/samples/schedule.csv`, and `outputs/samples/repair_diff.txt` (keep `outputs/samples/schedule.ics`).
3. **Delete redundant test & doc file:** `tests/test_setup.py` (4-line Phase 0 stub) and `PLAN.md` (superseded by `README.md` + this guide).
4. **Eliminate the 1-file `evaluation/` folder:** Move `evaluation/benchmark.py` -> `planner/benchmark.py` and delete `evaluation/`.
   - *Result:* Top-level project folders drop to just **`planner/`, `web/`, `data/`, `results/`, `outputs/`, `tests/`**!

### Tier 2 — Backend Code Diet (~220 Lines Removed, Much Easier to Explain in Viva)
1. **Simplify `cpsat_solver.py` move penalty (30 lines -> 5 lines):** Replace the 6 auxiliary shift-distance CP-SAT variables (`sh_`, `df_`, `mv_`) with one simple boolean penalty when an existing patient changes their `(doctor, start)` slot. Same behavior, 5× easier to explain to an examiner.
2. **Clean dead functions & SQLite staging out of `db.py` & `agent.py` (~140 lines saved):**
   - Remove unused `add_or_update_request`, `update_doctor`, and `save_pending_proposal` from `db.py`.
   - Remove duplicate raw SQL `_commit_scenario_and_schedule` from `agent.py` (just call `db.init_scenario` / `db.save_schedule`).
   - Make `Doctor Early Leave` in the web UI save directly to SQLite with **Undo** (matching `Add Patient` and `Delete Patient`), and make CLI `--dry-run` simply print the proposed diff without writing a `pending_proposal` JSON blob into SQLite!
3. **Slim `cli.py` from 10 commands down to 6 core commands (~60 lines saved):** Keep `serve`, `solve`, `cancel` (with `--dry-run`), `undo`, `simulate`, `benchmark`, `export` (drop redundant `datasets`, `load`, `approve`).
4. **Consolidate `tests/` from 6 files into 3 clear files:**
   - `tests/test_solvers.py` (validator, FCFS, Backtracking MRV+FC, CP-SAT)
   - `tests/test_agent_and_repair.py` (A\* vs UCS, PEAS agent escalation, SQLite undo)
   - `tests/test_app_and_cli.py` (`.ics` export, CLI commands, Web server add/delete persistence)

### Tier 3 — Frontend UI Diet (~200 Lines Removed, Cleaner 2-Minute Demo)
- Right now the left sidebar has **5 Clinic tabs** (`Dashboard`, `Patients`, `Appointments`, `Doctors`, `Departments`) + `Algorithm & AI Lab`:
  - `Departments` repeats the exact Department Occupancy table already on `Dashboard`.
  - `Patients` repeats the queue/appointments already searchable on `Dashboard` and `Appointments`.
- Keeping **3 Clinic tabs** (**Dashboard**, **Appointments & Timeline**, **Doctors & Shifts**) + **Algorithm & AI Lab** gives your reception portal every single real-world clinic action (KPIs, hourly flow, department occupancy, priority/waitlist queue, full doctor timeline, booking modal, cancel/delete, doctor early leave, `.ics` export, undo) in a much tighter, less overwhelming HTML/JS codebase!

---

## 6. Optional Small Enhancements (Only If You Want Them Before Viva)

You do **not** need any heavy new features — your core AI metrics already beat FCFS decisively. The only tiny polish items worth considering before submission are:
1. **Fill in `CONTRIBUTING.md`** with your name, student ID, and solo-developer responsibility summary before zipping.
2. **Viva "Live Change" Readiness:** Examiners almost always ask you to tweak one parameter live during the viva (for example: *"Change Emergency priority weight or add a lunch break to Doctor D1"*). Keeping `PRIORITY_WEIGHTS` and `UNSERVED_PENALTY` at the top of `metrics.py` / `backtracking.py` makes that a 5-second edit during the viva.

---

## 7. Quick 5-Question Viva Cheat Sheet

1. **"Why do you have both `backtracking.py` and `cpsat_solver.py`?"**
   > `backtracking.py` is my own from-scratch CSP implementation showing MRV variable ordering, forward checking, and branch-and-bound pruning. `cpsat_solver.py` explores Google OR-Tools' industrial C++ solver so I can benchmark my hand-written search tree against an industrial constraint solver as dataset size grows from 18 up to 112 patients.
2. **"Why does FCFS miss urgent patients when your CSP solvers miss almost zero?"**
   > Routine patients often book earlier (`arrival`) with wide time windows, so FCFS hands them slots that urgent patients (who arrive later with tight 35-minute windows) desperately need. My CSP uses MRV to assign urgent, tight-window requests first while shifting flexible routine patients slightly later inside their valid windows.
3. **"Why use A\* after a cancellation instead of just re-running CP-SAT?"**
   > Re-running CP-SAT from scratch reshuffles an average of **28.56 already-booked patients** across the 9 datasets. My local A\* repair searches only a bounded pool of waitlisted and nearby candidates with an explicit `MOVE_PENALTY`, achieving the **exact same reduction in missed appointments while moving only 0.22 patients** on average.
4. **"Prove your A\* heuristic `h` is admissible."**
   > For every remaining candidate in the suffix `idx..n-1`, `h` takes that candidate's minimum single-slot cost against fixed appointments while **ignoring conflicts with other pending candidates**. Because relaxing inter-candidate conflicts can only make slots cheaper (never more expensive), `h(n)` never overestimates the true remaining cost `h*(n)`. Across all 9 datasets, A\* matches Uniform-Cost Search's exact optimal result while expanding **1,861 nodes instead of 727,313 nodes (~390× fewer)**.
5. **"How does your PEAS agent decide between A\* and CP-SAT?"**
   > It measures disruption size: for single bookings, cancellations, or short doctor absences displacing `<= 3` appointments, it runs fast local A\* repair (`~17 ms`). When a major event like a doctor leaving mid-shift displaces `> 3` appointments, local search is too narrow, so the agent automatically escalates to a minimal-change CP-SAT re-solve.
