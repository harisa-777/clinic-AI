"""Catalogue and loader for the 9 pre-built synthetic clinic datasets (3 shifts x 3 sizes)."""

from __future__ import annotations

import json
from pathlib import Path

from planner.models import Scenario

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"

SERVICES: list[tuple[str, str, int]] = [
    ("General Consult", "general", 20),
    ("Follow-up Check", "general", 15),
    ("Dental Check", "dental", 25),
    ("Lab Test", "lab", 15),
]

SHIFTS: dict[str, dict[str, object]] = {
    "morning": {"label": "Morning (09:00 – 12:00)", "horizon": 180},
    "half_day": {"label": "Half-Day (09:00 – 14:00)", "horizon": 300},
    "full_day": {"label": "Whole Day (09:00 – 17:00)", "horizon": 480},
}

SIZES: tuple[str, ...] = ("small", "medium", "large")


def dataset_path(shift: str, size: str, base_dir: Path = SAMPLES_DIR) -> Path:
    if shift not in SHIFTS:
        raise ValueError(f"Unknown shift '{shift}'. Expected one of {list(SHIFTS)}.")
    if size not in SIZES:
        raise ValueError(f"Unknown size '{size}'. Expected one of {list(SIZES)}.")
    return base_dir / f"{shift}_{size}.json"


def list_dataset_keys() -> list[tuple[str, str, Path]]:
    items: list[tuple[str, str, Path]] = []
    for sh in SHIFTS:
        for sz in SIZES:
            items.append((sh, sz, dataset_path(sh, sz)))
    return items


def load_scenario(path: str | Path) -> Scenario:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return Scenario.from_dict(raw)


def load_dataset(shift: str = "full_day", size: str = "medium") -> Scenario:
    return load_scenario(dataset_path(shift, size))
