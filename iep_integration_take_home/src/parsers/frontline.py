"""Parser for frontline_like IEP data (separate students + goals CSVs)."""

import csv
from pathlib import Path
from ..models import Student, Goal, ValidationIssue, MalformedRecord
from ..normalizers import (
    normalize_grade, normalize_disability, normalize_goal_area,
    normalize_accommodations, parse_date, is_valid_email,
)


def parse_students(filepath: Path) -> tuple[list[Student], list[ValidationIssue], list[MalformedRecord]]:
    """Parse frontline students CSV into canonical Student records."""
    students = []
    issues = []
    malformed = []
    seen_ids: dict[str, tuple[int, str, Student]] = {}  # source_id -> (row, timestamp, student)

    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row_num, row in enumerate(reader, start=2):  # row 2 = first data row
            source_id = row.get("frontline_student_id", "").strip()
            district_id = row.get("district_id", "").strip()
            timestamp = row.get("frontline_last_modified_at", "").strip()

            # Critical: missing source ID
            if not source_id:
                issues.append(ValidationIssue(
                    severity="critical",
                    code="MISSING_STUDENT_ID",
                    entity_type="student",
                    row=row_num,
                    message=f"Row {row_num}: Missing frontline_student_id for {row.get('first_name', '')} {row.get('last_name', '')}",
                ))
                malformed.append(MalformedRecord(
                    source_system="frontline_like",
                    entity_type="student",
                    row=row_num,
                    reason_code="MISSING_STUDENT_ID",
                    reason_message=f"Row {row_num}: Missing frontline_student_id for {row.get('first_name', '')} {row.get('last_name', '')}",
                    raw_data=dict(row),
                ))
                continue

            # Grade normalization
            raw_grade = row.get("grade_level", "").strip()
            grade = normalize_grade(raw_grade)
            # Check if grade format was non-standard
            if raw_grade and raw_grade != str(grade):
                issues.append(ValidationIssue(
                    severity="warning",
                    code="INCONSISTENT_GRADE_FORMAT",
                    entity_type="student",
                    row=row_num,
                    message=f"Row {row_num}: Grade '{raw_grade}' normalized to {grade}",
                ))

            # Disability normalization
            raw_disability = row.get("primary_disability_category", "").strip()
            disability = normalize_disability(raw_disability)
            if raw_disability and raw_disability != disability:
                issues.append(ValidationIssue(
                    severity="warning",
                    code="INCONSISTENT_DISABILITY_LABEL",
                    entity_type="student",
                    row=row_num,
                    message=f"Row {row_num}: Disability '{raw_disability}' normalized to '{disability}'",
                ))

            # Email validation
            email = row.get("case_manager_email", "").strip()
            if email and not is_valid_email(email):
                issues.append(ValidationIssue(
                    severity="warning",
                    code="INVALID_EMAIL_FORMAT",
                    entity_type="student",
                    row=row_num,
                    message=f"Row {row_num}: Invalid email format '{email}' for {row.get('case_manager_name', '')}",
                ))
            if not email:
                issues.append(ValidationIssue(
                    severity="warning",
                    code="MISSING_CASE_MANAGER_EMAIL",
                    entity_type="student",
                    row=row_num,
                    message=f"Row {row_num}: Missing case_manager_email for {row.get('first_name', '')} {row.get('last_name', '')}",
                ))

            # DOB — unparseable DOB is a warning, not critical.
            # The student's identity is source_id, not DOB.
            raw_dob = row.get("dob", "").strip()
            dob = parse_date(raw_dob)
            if raw_dob and dob is None:
                issues.append(ValidationIssue(
                    severity="warning",
                    code="UNPARSEABLE_DOB",
                    entity_type="student",
                    row=row_num,
                    message=f"Row {row_num}: Cannot parse DOB '{raw_dob}'",
                ))

            student = Student(
                canonical_id=f"{district_id}:frontline:{source_id}",
                source_system="frontline_like",
                source_id=source_id,
                district_id=district_id,
                school_year=row.get("school_year", "").strip(),
                sis_id=row.get("sis_student_id", "").strip(),
                state_id=row.get("state_student_id", "").strip(),
                first_name=row.get("first_name", "").strip(),
                last_name=row.get("last_name", "").strip(),
                dob=dob,
                grade_level=grade,
                school_name=row.get("school_name", "").strip(),
                iep_status=row.get("iep_status", "").strip(),
                primary_disability=disability,
                case_manager_name=row.get("case_manager_name", "").strip(),
                case_manager_email=email if is_valid_email(email) else None,
                accommodations=normalize_accommodations(row.get("accommodations", "")),
                last_modified=timestamp,
                record_status=row.get("record_status", "active").strip(),
            )

            # Handle duplicates: deterministically resolve by keeping latest timestamp
            if source_id in seen_ids:
                prev_row, prev_ts, prev_student = seen_ids[source_id]
                issues.append(ValidationIssue(
                    severity="warning",
                    code="DUPLICATE_STUDENT_ID_RESOLVED",
                    entity_type="student",
                    row=row_num,
                    message=f"Row {row_num}: Duplicate student ID '{source_id}' (also in row {prev_row}). Resolved by keeping latest timestamp.",
                ))
                if timestamp > prev_ts:
                    seen_ids[source_id] = (row_num, timestamp, student)
                continue

            seen_ids[source_id] = (row_num, timestamp, student)

    students = [entry[2] for entry in seen_ids.values()]
    return students, issues, malformed


def parse_goals(filepath: Path, valid_student_ids: set[str]) -> tuple[list[Goal], list[ValidationIssue], set[str], list[MalformedRecord]]:
    """Parse frontline goals CSV into canonical Goal records.

    Returns:
        (valid_goals, issues, rejected_ids, malformed) — rejected_ids contains
        goal IDs that were present in the file but failed validation. This is
        needed so the diff engine doesn't treat them as "disappeared".
    """
    goals = []
    issues = []
    malformed = []
    seen_ids: dict[str, tuple[int, str, Goal]] = {}
    rejected_ids: set[str] = set()

    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row_num, row in enumerate(reader, start=2):
            goal_id = row.get("frontline_goal_id", "").strip()
            student_id = row.get("frontline_student_id", "").strip()
            district_id = row.get("district_id", "").strip()
            timestamp = row.get("frontline_last_modified_at", "").strip()

            # Critical: missing goal ID
            if not goal_id:
                issues.append(ValidationIssue(
                    severity="critical",
                    code="MISSING_GOAL_ID",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Missing frontline_goal_id",
                ))
                malformed.append(MalformedRecord(
                    source_system="frontline_like",
                    entity_type="goal",
                    row=row_num,
                    reason_code="MISSING_GOAL_ID",
                    reason_message=f"Row {row_num}: Missing frontline_goal_id",
                    raw_data=dict(row),
                ))
                continue

            # Critical: missing goal_text
            goal_text = row.get("goal_text", "").strip()
            if not goal_text:
                issues.append(ValidationIssue(
                    severity="critical",
                    code="MISSING_GOAL_TEXT",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Missing goal_text for goal {goal_id}",
                ))
                rejected_ids.add(goal_id)
                malformed.append(MalformedRecord(
                    source_system="frontline_like",
                    entity_type="goal",
                    row=row_num,
                    reason_code="MISSING_GOAL_TEXT",
                    reason_message=f"Row {row_num}: Missing goal_text for goal {goal_id}",
                    raw_data=dict(row),
                ))
                continue

            # Critical: orphan goal
            if student_id not in valid_student_ids:
                issues.append(ValidationIssue(
                    severity="critical",
                    code="ORPHAN_GOAL",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Goal {goal_id} references non-existent student {student_id}",
                ))
                rejected_ids.add(goal_id)
                malformed.append(MalformedRecord(
                    source_system="frontline_like",
                    entity_type="goal",
                    row=row_num,
                    reason_code="ORPHAN_GOAL",
                    reason_message=f"Row {row_num}: Goal {goal_id} references non-existent student {student_id}",
                    raw_data=dict(row),
                ))
                continue

            # Goal area normalization
            raw_area = row.get("goal_area", "").strip()
            goal_area = normalize_goal_area(raw_area)

            # Baseline check
            baseline = row.get("baseline", "").strip() or None
            if not baseline:
                issues.append(ValidationIssue(
                    severity="warning",
                    code="MISSING_BASELINE",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Missing baseline for goal {goal_id}",
                ))

            start_date = parse_date(row.get("start_date", ""))
            end_date = parse_date(row.get("end_date", ""))

            goal = Goal(
                canonical_id=f"{district_id}:frontline:{goal_id}",
                source_system="frontline_like",
                source_id=goal_id,
                student_source_id=student_id,
                district_id=district_id,
                goal_area=goal_area,
                goal_text=goal_text,
                baseline=baseline,
                start_date=start_date,
                end_date=end_date,
                measurement_method=row.get("measurement_method", "").strip(),
                goal_status=row.get("goal_status", "").strip(),
                last_modified=timestamp,
            )

            # Handle duplicates: deterministically resolve by keeping latest timestamp
            if goal_id in seen_ids:
                prev_row, prev_ts, prev_goal = seen_ids[goal_id]
                issues.append(ValidationIssue(
                    severity="warning",
                    code="DUPLICATE_GOAL_ID_RESOLVED",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Duplicate goal ID '{goal_id}' (also in row {prev_row}). Resolved by keeping latest timestamp.",
                ))
                if timestamp > prev_ts:
                    seen_ids[goal_id] = (row_num, timestamp, goal)
                continue

            seen_ids[goal_id] = (row_num, timestamp, goal)

    goals = [entry[2] for entry in seen_ids.values()]
    return goals, issues, rejected_ids, malformed
