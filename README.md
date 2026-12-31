# Smart Queue & Appointment Planner (CCP – C04)

A synthetic clinic queue and appointment planner that schedules patient requests under **time windows**, **priority rules**, and **limited doctor skills/shifts**, and **repairs schedules after cancellations, walk-ins, and doctor absences** with minimal disruption.

> **Data & Persistence:** Ships with **9 pre-built synthetic clinic datasets** (`morning`, `half_day`, and `full_day` × `small`, `medium`, `large` in `data/samples/`). Adding or deleting a patient on the Clinic Portal immediately persists to SQLite (`data/planner.db`) with version snapshots so any change can be **undone** in one click.

---

## Architecture

```mermaid
flowchart LR
    DS["datasets.py\n9 Static Datasets (3 shifts x 3 sizes)"] --> DB[("db.py\nSQLite + snapshots")]
    DS --> FCFS["fcfs.py\nBaseline"]
    DS --> BT["backtracking.py\nOwn CSP (MRV + FC)"]
    DS --> CP["cpsat_solver.py\nOR-Tools CP-SAT"]
    FCFS & BT & CP --> VAL["validate.py\nHard constraints H1-H4"]
    VAL --> DB
    EV["Events\ncancel / walk_in / doctor_away"] --> AG["agent.py\nPEAS Agent"]
    AG -->|"small disruption (<=3)"| ASTAR["repair_astar.py\nA* informed search"]
    AG -->|"large disruption (>3)"| CP
    ASTAR --> VAL
    DB --> ICS["ics_export.py\n.ics calendar"]
    DB --> UI["cli.py + server.py + web/\nTyper CLI & HTML/CSS/JS UI"]
```

---

## Course-Concept Mapping

| Course Topic | Module | How It Works | Test Evidence |
|---|---|---|---|
| **1. Constraint Satisfaction (CSP)** | `planner/backtracking.py` & `planner/cpsat_solver.py` | Hand-written branch-and-bound backtracking with **MRV** + **Forward Checking**, compared against **OR-Tools CP-SAT** optional interval scheduling | `tests/test_csp_solvers.py` (validator check, beats FCFS on tight urgent windows, MRV+FC expands fewer nodes than plain backtracking) |
| **2. Informed Search (A\*)** | `planner/repair_astar.py` | Searches local schedule modifications after cancellations/walk-ins using `g` = wait + move penalty and admissible suffix lower-bound `h` | `tests/test_repair_and_agent.py` (matches Uniform-Cost Search optimal cost while expanding far fewer nodes) |
| **3. Intelligent Agents (PEAS)** | `planner/agent.py` | Goal/utility-based agent perceiving clinic events, choosing local A\* repair vs CP-SAT re-solve by disruption threshold, saving updates to SQLite with full undo | `tests/test_repair_and_agent.py` & `tests/test_web_server.py` |

---

## Setup & Installation

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pytest
```

---

## Running the Web App (HTML + CSS + Vanilla JS)

```powershell
python -m planner.cli serve
```
Open `http://127.0.0.1:8000` in your browser:
- **CarePulse Clinic Portal (Whole Day `09:00 AM – 05:00 PM`):** Non-technical clinic reception desk with **Dashboard**, **Patients**, **Appointments** (visual doctor timeline), **Doctors** (early-leave reassignment), and **Departments**. Adding or deleting any patient saves immediately to `data/planner.db`, with one-click **Undo** and `.ics` calendar export.
- **Algorithm & AI Lab (Separate Evaluation Studio):** Switch the Whole-Day Clinic Portal's active volume (`Small` / `Medium` / `Large`), or test `FCFS` vs `Backtracking CSP` vs `OR-Tools CP-SAT` and `A*` vs `UCS` repair across any of the **9 pre-built datasets** (`Morning`, `Half-Day`, or `Whole Day` × `Small`, `Medium`, `Large`).

## CLI Usage

```powershell
python -m planner.cli datasets
python -m planner.cli load --shift full_day --size medium
python -m planner.cli solve --input data/samples/full_day_large.json --method cpsat
python -m planner.cli cancel --id P-001
python -m planner.cli undo
python -m planner.cli simulate --input data/samples/morning_medium.json
python -m planner.cli export --out outputs/samples/schedule.ics
python -m planner.cli benchmark
```

---

## Evaluation Across All 9 Static Datasets

### 1. Initial Scheduling (`results/solver_summary.csv` & `results/solver_comparison.png`)

| Dataset | FCFS Missed (Urgent) | Backtrack CSP Missed (Urgent) | CP-SAT Missed (Urgent) |
|---|---:|---:|---:|
| `morning_small` (18 req) | 2 (1) | 1 (**0**) | **0 (0)** |
| `morning_medium` (25 req) | 8 (4) | **6 (0)** | **6 (0)** |
| `morning_large` (35 req) | 8 (5) | 6 (**0**) | **5 (0)** |
| `half_day_small` (26 req) | 5 (4) | 3 (**0**) | **2 (0)** |
| `half_day_medium` (46 req) | 12 (7) | 12 (**0**) | **10 (0)** |
| `half_day_large` (62 req) | 15 (9) | 15 (**2**) | **13** (4) |
| `full_day_small` (48 req) | 0 (0) | 0 (0) | 0 (0) |
| `full_day_medium` (78 req) | 0 (0) | 0 (0) | 0 (0) |
| `full_day_large` (112 req) | 10 (9) | 11 (**0**) | **7 (0)** |

### 2. Dynamic Cancellation Repair Across All 9 Datasets (`results/repair_summary.csv`)

| Strategy | Mean Missed | Mean Appointments Moved | Mean Minutes Shifted | Mean Nodes / Branches | Mean Time (ms) |
|---|---:|---:|---:|---:|---:|
| `no_repair` | 4.78 | 0.00 | 0.00 | 0.00 | 0.00 |
| `astar_repair` | **4.44** | **0.22** | **4.44** | **1,860.67** | **16.75** |
| `ucs_repair` | **4.44** | **0.22** | **4.44** | 727,313.11 | 3,313.14 |
| `scratch_cpsat` | **4.44** | 28.56 | 667.78 | 31,633.33 | 1,657.49 |

**Takeaway:** Across all 9 datasets, **A\* repair** achieves the exact same missed-appointment reduction as a full CP-SAT re-solve (`4.44` vs `4.78`) while moving **0.22 existing patients** instead of **28.56 patients**, and expands **~390× fewer nodes than Uniform-Cost Search** (`1,861` nodes in `16.75 ms` vs `727,313` nodes in `3,313 ms`).
