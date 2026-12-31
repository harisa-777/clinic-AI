# AGENTS.md – notes for AI coding agents

## Context
CCP project C04: clinic appointment planner. Solo developer. See `DECISIONS.md` for all decisions.

## Rules
- **Keep it simple.** No extra features or advanced techniques unless the developer asks.
- Synthetic data only. Never add real personal data.
- Every solver returns the same `Schedule` type and must pass `validate.py`.
- Leave `fcfs.py` as a plain baseline; don't "improve" it.
- No change to a saved schedule without dry-run + approval; keep undo working.
- Never commit `.venv`, `.env`, `*.db`, caches.

## Structure
- `planner/` – all source code (one module per component)
- `tests/` – pytest tests (`pytest` from the repo root)
- `data/samples/` – sample scenario JSON
- `results/` – benchmark outputs

## Conventions
- Python, type hints, dataclasses, small functions.
- Time is integer minutes from 09:00; 5-minute slots.
