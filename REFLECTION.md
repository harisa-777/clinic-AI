# REFLECTION.md – Challenges, Limitations & Lessons Learned

## Key Challenges
1. **Scaling CP-SAT vs Hand-Written Backtracking:** Our own backtracking solver (`planner/backtracking.py`) with MRV and forward checking finds good schedules quickly on small clinic sessions and prioritises urgent requests well, but cannot prove global optimality on 50–115 requests within 1.5 seconds because the search tree grows exponentially when windows overlap. Even in OR-Tools CP-SAT, naive per-slot interval creation stalled presolve on 115 requests until refactored to one integer start variable per `(request, doctor)` pair.
2. **Balancing Priority vs Total Throughput:** Pure priority greedy ordering can leave awkward time gaps that reduce total patients served, whereas pure FCFS ignores urgency and misses urgent patients with tight windows. Using large tiered unserved penalties plus priority-weighted wait gave both higher throughput and near-zero urgent misses.
3. **Minimising Disruption During Schedule Repair:** Re-solving the day from scratch after a single cancellation reshuffles unrelated appointments (1.8 moves / 43 shifted minutes on average in our benchmark). Scoping repair to a local candidate set with A\* search and an explicit `MOVE_PENALTY` filled freed slots with zero unnecessary moves.

## Tool & System Limitations
- **Synthetic Deterministic Durations:** Appointment durations are fixed multiples of 5 minutes (15–25 min). Real clinics experience stochastic service overruns.
- **OR-Tools CP-SAT:** Requires integer discretisation and acts as a black-box solver; under tight time limits on large instances it returns `FEASIBLE` solutions without a human-readable proof trace.
- **SQLite:** Single-file locking works cleanly for a single clinic desk and local undo snapshots, but does not provide multi-user concurrent transactions across multiple servers.
- **iCalendar (`.ics`) Export:** Static one-way file export; edits made inside Google Calendar or Outlook are not synced back into `planner.db`.
- **Single-Day Horizon:** Waitlisted patients at 17:00 are reported as missed rather than automatically rolled over to the next morning's clinic session.

## Lessons Learned & Future Work
- **Write the validator first:** Having `validate_schedule()` run automatically on every solver output and every agent repair immediately caught state-sync bugs during event undo.
- **Admissible heuristics pay off even on small subproblems:** Suffix lower bounds reduced A\* node expansions by ~4× relative to Uniform-Cost Search while guaranteeing identical repair quality.
- **Future work:** Multi-day rollover scheduling, probabilistic no-show overbooking buffers, and an optional natural-language intake parser layered on top of the validated `Request` schema.
