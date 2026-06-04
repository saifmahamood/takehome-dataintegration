"""Write sync summary JSON files."""

import json
from pathlib import Path
from ..models import ValidationIssue


def write_sync_summary(
    source_system: str,
    batch_id: str,
    files: list[dict],
    students_read: int,
    students_valid: int,
    goals_read: int,
    goals_valid: int,
    students_created: int,
    students_updated: int,
    students_inactivated: int,
    goals_created: int,
    goals_updated: int,
    goals_inactivated: int,
    issues: list[ValidationIssue],
    output_dir: Path,
) -> None:
    """Write sync summary JSON following the schema."""
    output_dir.mkdir(parents=True, exist_ok=True)

    critical_errors = [i for i in issues if i.severity == "critical"]
    warnings = [i for i in issues if i.severity == "warning"]

    students_invalid = students_read - students_valid
    goals_invalid = goals_read - goals_valid

    if critical_errors:
        status = "applied_with_warnings" if students_valid > 0 or goals_valid > 0 else "quarantined"
    elif warnings:
        status = "applied_with_warnings"
    else:
        status = "applied"

    summary = {
        "batchId": batch_id,
        "sourceSystem": source_system,
        "status": status,
        "files": files,
        "counts": {
            "studentsRead": students_read,
            "studentsValid": students_valid,
            "studentsInvalid": students_invalid,
            "goalsRead": goals_read,
            "goalsValid": goals_valid,
            "goalsInvalid": goals_invalid,
            "studentsCreated": students_created,
            "studentsUpdated": students_updated,
            "studentsInactivated": students_inactivated,
            "goalsCreated": goals_created,
            "goalsUpdated": goals_updated,
            "goalsInactivated": goals_inactivated,
        },
        "criticalErrors": [
            {
                "code": e.code,
                "entityType": e.entity_type,
                "row": e.row,
                "message": e.message,
            }
            for e in critical_errors
        ],
        "warnings": [
            {
                "code": w.code,
                "entityType": w.entity_type,
                "row": w.row,
                "message": w.message,
            }
            for w in warnings
        ],
        "quarantineReasons": [e.message for e in critical_errors],
    }

    suffix = source_system.replace("_like", "")
    path = output_dir / f"sync_summary_{suffix}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
