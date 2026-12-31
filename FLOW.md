# FLOW.md – End-to-End Data Flow

## 1. Initial Day Planning Flow

1. **Dataset Input (`planner/datasets.py`):** Loads one of the **9 pre-built synthetic clinic datasets** from `data/samples/` (`morning`, `half_day`, or `full_day` × `small`, `medium`, `large`) containing `Doctor` shifts/skills and `Request` records aligned to 5-minute integer slots from `09:00` (`0`..`480`).
2. **Domain Construction (`planner/backtracking.py:build_domains`):** Filters every request's legal `(doctor_id, start)` pairs by unary hard constraints (matching skill, inside patient time window, inside doctor shift).
3. **Scheduling (`fcfs.py` | `backtracking.py` | `cpsat_solver.py`):** Produces a uniform `Schedule(appointments, waitlist, solve_time_ms, nodes_expanded, method)`.
4. **Validation (`planner/validate.py`):** Independently checks H1 (no doctor overlap), H2 (patient time window), H3 (doctor skill), H4 (doctor shift), and completeness (every request is either scheduled once or on the waitlist). Any violation aborts saving.
5. **Persistence (`planner/db.py`):** Writes doctors, requests, active appointments, waitlist, and a JSON snapshot in `schedule_versions` to `data/planner.db`.

```mermaid
flowchart TD
    IN["9 Static Datasets\ndata/samples/*.json"] --> DOM["Node-Consistent Domains\n(skill, window, shift)"]
    DOM --> SOL{"Chosen Solver"}
    SOL -->|Baseline| FCFS["FCFS\n(arrival order)"]
    SOL -->|Own CSP| BT["Backtracking\n(MRV + Forward Checking)"]
    SOL -->|OR-Tools| CP["CP-SAT\n(Optional Intervals + NoOverlap)"]
    FCFS & BT & CP --> VAL["validate_schedule()"]
    VAL -->|valid| DB[("SQLite data/planner.db\n+ schedule_versions")]
    DB --> OUT["Rich CLI Table / CarePulse Web Timeline / .ics Export"]
```

---

## 2. Dynamic Event, Repair, Approval & Undo Flow

```mermaid
sequenceDiagram
    participant User as User (CLI / Web Portal)
    participant Agent as PEAS Agent (agent.py)
    participant AStar as A* Repair (repair_astar.py)
    participant CPSAT as CP-SAT Re-solve
    participant Val as Validator (validate.py)
    participant DB as SQLite (db.py)

    User->>Agent: Trigger Event (cancel / walk_in / doctor_away)
    DB-->>Agent: Current Scenario + Active Schedule
    alt Small disruption (cancel, walk-in, or <= 3 displaced)
        Agent->>AStar: repair_schedule_astar(candidates)
        AStar-->>Agent: Proposed Schedule
    else Large disruption (> 3 displaced appointments)
        Agent->>CPSAT: solve_cpsat(previous=current, move_penalty=120)
        CPSAT-->>Agent: Proposed Schedule
    end
    Agent->>Val: validate_schedule(proposed)
    Val-->>Agent: 0 violations
    Agent->>DB: Stage in meta['pending_proposal'] (Dry-Run)
    Agent-->>User: Show Before/After Diff
    User->>DB: approve_pending()
    DB->>DB: Update active tables + push schedule_versions snapshot
    opt User clicks Undo
        User->>DB: undo_last_schedule()
        DB->>DB: Pop latest version & restore previous schedule + scenario
    end
```
