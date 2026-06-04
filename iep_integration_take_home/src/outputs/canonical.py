"""Write canonical JSON output files."""

import json
from dataclasses import asdict
from pathlib import Path
from ..models import Student, Goal, MalformedRecord


def write_students(students: list[Student], output_dir: Path) -> None:
    """Write canonical students to JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    data = [asdict(s) for s in students]
    path = output_dir / "students.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)


def write_goals(goals: list[Goal], output_dir: Path) -> None:
    """Write canonical goals to JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    data = [asdict(g) for g in goals]
    path = output_dir / "goals.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)


def write_malformed_records(records: list[MalformedRecord], output_dir: Path) -> None:
    """Write malformed records to JSON for operator inspection."""
    output_dir.mkdir(parents=True, exist_ok=True)
    data = [asdict(r) for r in records]
    path = output_dir / "malformed_records.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
