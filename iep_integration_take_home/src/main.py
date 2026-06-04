"""CLI entry point for IEP data integration pipeline."""

import uuid
from pathlib import Path

from dataclasses import replace
from .models import ValidationIssue, MalformedRecord
from .parsers.frontline import parse_students as fl_parse_students, parse_goals as fl_parse_goals
from .parsers.siras import parse_flat_export as siras_parse
from .diff import diff_records, STUDENT_COMPARE_FIELDS, GOAL_COMPARE_FIELDS
from .outputs.canonical import write_students, write_goals, write_malformed_records
from .outputs.sync_summary import write_sync_summary
from .outputs.vector_docs import write_vector_documents
from .outputs.knowledge_graph import write_knowledge_graph


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"


def process_frontline() -> tuple[list, list, list[ValidationIssue], list[MalformedRecord]]:
    """Process frontline_like source: parse current + previous, diff, return valid records."""
    all_issues: list[ValidationIssue] = []
    all_malformed: list[MalformedRecord] = []

    # Parse current
    curr_students_file = DATA_DIR / "frontline_like" / "current" / "frontline_students_2026-06-01.csv"
    curr_goals_file = DATA_DIR / "frontline_like" / "current" / "frontline_goals_2026-06-01.csv"

    curr_students, student_issues, student_malformed = fl_parse_students(curr_students_file)
    all_issues.extend(student_issues)
    all_malformed.extend(student_malformed)

    valid_student_ids = {s.source_id for s in curr_students}
    curr_goals, goal_issues, rejected_goal_ids, goal_malformed = fl_parse_goals(curr_goals_file, valid_student_ids)
    all_issues.extend(goal_issues)
    all_malformed.extend(goal_malformed)

    # Parse previous
    prev_students_file = DATA_DIR / "frontline_like" / "previous" / "frontline_students_2026-05-31.csv"
    prev_goals_file = DATA_DIR / "frontline_like" / "previous" / "frontline_goals_2026-05-31.csv"

    prev_students, _, _ = fl_parse_students(prev_students_file)
    prev_valid_ids = {s.source_id for s in prev_students}
    prev_goals, _, _, _ = fl_parse_goals(prev_goals_file, prev_valid_ids)

    # Diff — pass rejected IDs so "present but invalid" records aren't
    # treated as "disappeared" (which would incorrectly inactivate them)
    student_diff = diff_records(prev_students, curr_students, STUDENT_COMPARE_FIELDS)
    goal_diff = diff_records(prev_goals, curr_goals, GOAL_COMPARE_FIELDS,
                             rejected_ids=rejected_goal_ids)

    # Count rows read from CSV (data rows, excluding header)
    students_read = _count_csv_rows(curr_students_file)
    goals_read = _count_csv_rows(curr_goals_file)

    # Write sync summary
    write_sync_summary(
        source_system="frontline_like",
        batch_id=f"fl-{uuid.uuid4().hex[:8]}",
        files=[
            {"path": str(curr_students_file.relative_to(BASE_DIR)), "rowsRead": students_read},
            {"path": str(curr_goals_file.relative_to(BASE_DIR)), "rowsRead": goals_read},
        ],
        students_read=students_read,
        students_valid=len(curr_students),
        goals_read=goals_read,
        goals_valid=len(curr_goals),
        students_created=len(student_diff["created"]),
        students_updated=len(student_diff["updated"]),
        students_inactivated=len(student_diff["inactivated"]),
        goals_created=len(goal_diff["created"]),
        goals_updated=len(goal_diff["updated"]),
        goals_inactivated=len(goal_diff["inactivated"]),
        issues=all_issues,
        output_dir=OUTPUT_DIR,
    )

    return curr_students, curr_goals, all_issues, all_malformed, student_diff["inactivated"], goal_diff["inactivated"]


def process_siras() -> tuple[list, list, list[ValidationIssue], list[MalformedRecord]]:
    """Process siras_like source: parse current + previous, diff, return valid records."""
    all_issues: list[ValidationIssue] = []

    # Parse current
    curr_file = DATA_DIR / "siras_like" / "current" / "siras_flat_export_2026-06-01.csv"
    curr_students, curr_goals, issues, malformed = siras_parse(curr_file)
    all_issues.extend(issues)

    # Parse previous
    prev_file = DATA_DIR / "siras_like" / "previous" / "siras_flat_export_2026-05-31.csv"
    prev_students, prev_goals, _, _ = siras_parse(prev_file)

    # Diff
    student_diff = diff_records(prev_students, curr_students, STUDENT_COMPARE_FIELDS)
    goal_diff = diff_records(prev_goals, curr_goals, GOAL_COMPARE_FIELDS)

    # Count rows read from CSV
    rows_read = _count_csv_rows(curr_file)

    # Write sync summary
    write_sync_summary(
        source_system="siras_like",
        batch_id=f"sr-{uuid.uuid4().hex[:8]}",
        files=[
            {"path": str(curr_file.relative_to(BASE_DIR)), "rowsRead": rows_read},
        ],
        students_read=len({r.source_id for r in curr_students}) + _count_malformed_students(malformed),
        students_valid=len(curr_students),
        goals_read=_count_siras_goals_read(curr_file),
        goals_valid=len(curr_goals),
        students_created=len(student_diff["created"]),
        students_updated=len(student_diff["updated"]),
        students_inactivated=len(student_diff["inactivated"]),
        goals_created=len(goal_diff["created"]),
        goals_updated=len(goal_diff["updated"]),
        goals_inactivated=len(goal_diff["inactivated"]),
        issues=all_issues,
        output_dir=OUTPUT_DIR,
    )

    return curr_students, curr_goals, all_issues, malformed, student_diff["inactivated"], goal_diff["inactivated"]


def _count_csv_rows(filepath: Path) -> int:
    """Count data rows in a CSV file (excluding header)."""
    with open(filepath, encoding="utf-8") as f:
        return sum(1 for line in f if line.strip()) - 1  # minus header


def _count_malformed_students(malformed: list[MalformedRecord]) -> int:
    """Count unique malformed student records."""
    return sum(1 for r in malformed if r.entity_type == "student")


def _count_siras_goals_read(filepath: Path) -> int:
    """Count total goal rows in SIRAS file (each row is one goal)."""
    return _count_csv_rows(filepath)


def main():
    """Run the full integration pipeline."""
    print("=" * 60)
    print("IEP Data Integration Pipeline")
    print("=" * 60)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Process Frontline
    print("\n--- Processing frontline_like ---")
    fl_students, fl_goals, fl_issues, fl_malformed, fl_inact_students, fl_inact_goals = process_frontline()
    _print_summary("frontline_like", fl_students, fl_goals, fl_issues)

    # Process SIRAS
    print("\n--- Processing siras_like ---")
    sr_students, sr_goals, sr_issues, sr_malformed, sr_inact_students, sr_inact_goals = process_siras()
    _print_summary("siras_like", sr_students, sr_goals, sr_issues)

    # Mark inactivated records
    inact_students = [replace(s, record_status="inactive") for s in fl_inact_students + sr_inact_students]
    inact_goals = [replace(g, goal_status="Inactive") for g in fl_inact_goals + sr_inact_goals]

    # Combine all records (active + inactivated)
    all_students = fl_students + sr_students + inact_students
    all_goals = fl_goals + sr_goals + inact_goals
    all_malformed = fl_malformed + sr_malformed

    # Write canonical output
    write_students(all_students, OUTPUT_DIR)
    write_goals(all_goals, OUTPUT_DIR)
    write_malformed_records(all_malformed, OUTPUT_DIR)

    # Write vector documents
    write_vector_documents(all_students, all_goals, OUTPUT_DIR)

    # Write knowledge graph
    write_knowledge_graph(all_students, all_goals, OUTPUT_DIR)

    if all_malformed:
        print(f"\n  Malformed records: {len(all_malformed)} (see malformed_records.json)")

    print("\n" + "=" * 60)
    print(f"All outputs written to: {OUTPUT_DIR}")
    print("Files:")
    for p in sorted(OUTPUT_DIR.iterdir()):
        print(f"  {p.name}")
    print("=" * 60)


def _print_summary(source: str, students, goals, issues):
    """Print a brief processing summary."""
    criticals = sum(1 for i in issues if i.severity == "critical")
    warnings = sum(1 for i in issues if i.severity == "warning")
    print(f"  Students: {len(students)} valid")
    print(f"  Goals:    {len(goals)} valid")
    print(f"  Issues:   {criticals} critical, {warnings} warnings")
    if criticals:
        print("  Critical errors:")
        for i in issues:
            if i.severity == "critical":
                print(f"    - [{i.code}] {i.message}")


if __name__ == "__main__":
    main()
