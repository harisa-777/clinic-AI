# Contributing

## Team members
Haris Ahmed -- F2024376054
Roha Sohail -- F2024376284

## Responsibilities

### Haris Ahmed
- Project planning, scope decisions, and overall architecture.
- Core AI components:
  - CSP solvers: own backtracking with MRV + Forward Checking (`planner/backtracking.py`) and OR-Tools CP-SAT (`planner/cpsat_solver.py`).
  - A* schedule repair with admissible heuristic (`planner/repair_astar.py`).
  - PEAS scheduling agent: event handling, A*/CP-SAT escalation, commit and undo (`planner/agent.py`).
- Hard-constraint validator, FCFS baseline, and metrics (`planner/validate.py`, `planner/fcfs.py`, `planner/metrics.py`).
- SQLite persistence and undo snapshots (`planner/db.py`).
- Web backend API (`planner/server.py`) and CLI (`planner/cli.py`).
- Refactoring, code cleanup, and final integration.

### Roha Sohail
- Building and checking the 9 synthetic clinic datasets (`data/samples/`).
- Web frontend layout and styling (`web/index.html`, `web/styles.css`, `web/app.js`).
- Calendar export (`planner/ics_export.py`).
- Benchmark runs, results tables, and charts (`planner/benchmark.py`, `results/`).
- Testing support (`tests/`) and documentation (`README.md`, `FLOW.md`, `REFLECTION.md`).

## Contributions
- **Haris Ahmed:** Designed the system and wrote the core scheduling, search, and agent logic, along with the database, API, and CLI layers. Led debugging, refactoring, and integration of all components.
- **Roha Sohail:** Prepared the datasets, built the clinic portal UI and calendar export, ran the benchmark evaluation, and helped write the tests and project documentation.
