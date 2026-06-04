"""Parser for siras_like IEP data (flat denormalized CSV)."""

import csv
import hashlib
from pathlib import Path
from ..models import Student, Goal, ValidationIssue, MalformedRecord
from ..normalizers import (
    normalize_grade, normalize_disability, normalize_goal_area,
    normalize_accommodations, parse_name, parse_date, parse_case_manager,
    is_valid_email,
)


def _goal_source_id(student_id: str, goal_num: str, goal_text: str) -> str:
    """Generate a stable goal source ID using student, goal number, and text hash."""
    text_hash = hashlib.md5(goal_text[:50].encode()).hexdigest()[:8]
    return f"{student_id}:{goal_num}:{text_hash}"


def parse_flat_export(filepath: Path) -> tuple[list[Student], list[Goal], list[ValidationIssue], list[MalformedRecord]]:
    """Parse SIRAS flat export CSV into canonical Students and Goals.

    Returns:
        (valid_students, valid_goals, issues, malformed)
    """
    issues = []
    malformed = []
    student_map: dict[str, Student] = {}  # source_id -> Student
    student_rows: dict[str, int] = {}  # source_id -> first row seen
    student_disabilities: dict[str, set[str]] = {}  # track disability variants
    rejected_student_ids: set[str] = set()
    goals = []
    seen_goal_ids: set[str] = set()

    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row_num, row in enumerate(reader, start=2):
            source_id = row.get("Local Student ID", "").strip()
            district_id = row.get("LEA Code", "").strip()

            # Critical: missing student ID
            if not source_id:
                issues.append(ValidationIssue(
                    severity="critical",
                    code="MISSING_STUDENT_ID",
                    entity_type="student",
                    row=row_num,
                    message=f"Row {row_num}: Missing Local Student ID for {row.get('Student Name', '')}",
                ))
                malformed.append(MalformedRecord(
                    source_system="siras_like",
                    entity_type="student",
                    row=row_num,
                    reason_code="MISSING_STUDENT_ID",
                    reason_message=f"Row {row_num}: Missing Local Student ID for {row.get('Student Name', '')}",
                    raw_data=dict(row),
                ))
                malformed.append(MalformedRecord(
                    source_system="siras_like",
                    entity_type="goal",
                    row=row_num,
                    reason_code="MISSING_STUDENT_ID",
                    reason_message=f"Row {row_num}: Goal cannot be linked — student has no Local Student ID",
                    raw_data=dict(row),
                ))
                continue

            # Parse student info (deduplicate by source_id)
            if source_id not in student_map and source_id not in rejected_student_ids:
                raw_name = row.get("Student Name", "").strip()
                first_name, last_name = parse_name(raw_name)

                # Check name format
                if "," in row.get("Student Name", ""):
                    issues.append(ValidationIssue(
                        severity="warning",
                        code="INCONSISTENT_NAME_FORMAT",
                        entity_type="student",
                        row=row_num,
                        message=f"Row {row_num}: Name '{raw_name}' in LAST, FIRST format — normalized to '{first_name} {last_name}'",
                    ))

                raw_dob = row.get("DOB", "").strip()
                dob = parse_date(raw_dob)
                if raw_dob and dob is None:
                    issues.append(ValidationIssue(
                        severity="warning",
                        code="UNPARSEABLE_DOB",
                        entity_type="student",
                        row=row_num,
                        message=f"Row {row_num}: Cannot parse DOB '{raw_dob}' for {first_name} {last_name}",
                    ))

                raw_grade = row.get("Grade", "").strip()
                grade = normalize_grade(raw_grade)
                if raw_grade and raw_grade != str(grade):
                    issues.append(ValidationIssue(
                        severity="warning",
                        code="INCONSISTENT_GRADE_FORMAT",
                        entity_type="student",
                        row=row_num,
                        message=f"Row {row_num}: Grade '{raw_grade}' normalized to {grade}",
                    ))

                raw_disability = row.get("Primary Disability", "").strip()
                disability = normalize_disability(raw_disability)
                if raw_disability and raw_disability != disability:
                    issues.append(ValidationIssue(
                        severity="warning",
                        code="INCONSISTENT_DISABILITY_LABEL",
                        entity_type="student",
                        row=row_num,
                        message=f"Row {row_num}: Disability '{raw_disability}' normalized to '{disability}'",
                    ))

                cm_name, cm_email = parse_case_manager(row.get("Case Manager", ""))
                if cm_email and not is_valid_email(cm_email):
                    issues.append(ValidationIssue(
                        severity="warning",
                        code="INVALID_EMAIL_FORMAT",
                        entity_type="student",
                        row=row_num,
                        message=f"Row {row_num}: Invalid email format '{cm_email}'",
                    ))
                    cm_email = None

                student = Student(
                    canonical_id=f"{district_id}:siras:{source_id}",
                    source_system="siras_like",
                    source_id=source_id,
                    district_id=district_id,
                    school_year=row.get("School Year", "").strip(),
                    sis_id="",
                    state_id=row.get("State ID", "").strip(),
                    first_name=first_name,
                    last_name=last_name,
                    dob=dob,
                    grade_level=grade,
                    school_name=row.get("School", "").strip(),
                    iep_status="Active" if row.get("Goal Active?", "").strip().upper() == "Y" else "Inactive",
                    primary_disability=disability,
                    case_manager_name=cm_name,
                    case_manager_email=cm_email,
                    accommodations=normalize_accommodations(row.get("Accommodations List", "")),
                    last_modified=row.get("Exported At", "").strip(),
                    record_status="active",
                )
                student_map[source_id] = student
                student_rows[source_id] = row_num
                student_disabilities[source_id] = {raw_disability}
            elif source_id in student_map:
                # Track disability variants for this student
                raw_disability = row.get("Primary Disability", "").strip()
                if raw_disability:
                    student_disabilities[source_id].add(raw_disability)
                    if len(student_disabilities[source_id]) > 1:
                        issues.append(ValidationIssue(
                            severity="warning",
                            code="DISABILITY_MISMATCH",
                            entity_type="student",
                            row=row_num,
                            message=f"Row {row_num}: Student {source_id} has inconsistent disability labels: {sorted(student_disabilities[source_id])}",
                        ))

            # Skip goal parsing if student was rejected
            if source_id not in student_map:
                continue

            # Parse goal
            goal_num = row.get("Annual Goal #", "").strip()
            goal_text = row.get("Goal Statement", "").strip()
            if not goal_text:
                issues.append(ValidationIssue(
                    severity="critical",
                    code="MISSING_GOAL_TEXT",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Missing Goal Statement",
                ))
                continue

            goal_source_id = _goal_source_id(source_id, goal_num, goal_text)

            if goal_source_id in seen_goal_ids:
                issues.append(ValidationIssue(
                    severity="critical",
                    code="DUPLICATE_GOAL_ID",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Duplicate goal {goal_source_id}",
                ))
                continue
            seen_goal_ids.add(goal_source_id)

            raw_area = row.get("Goal Domain", "").strip()
            goal_area = normalize_goal_area(raw_area)

            baseline = row.get("Present Level / Baseline", "").strip() or None
            if not baseline:
                issues.append(ValidationIssue(
                    severity="warning",
                    code="MISSING_BASELINE",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Missing baseline for goal {goal_source_id}",
                ))

            start_date = parse_date(row.get("Goal Start", ""))
            end_date = parse_date(row.get("Goal End", ""))

            # Check future start date
            if start_date and start_date > "2026-06-01":
                issues.append(ValidationIssue(
                    severity="warning",
                    code="FUTURE_START_DATE",
                    entity_type="goal",
                    row=row_num,
                    message=f"Row {row_num}: Goal start date {start_date} is after export date",
                ))

            goal_status = "Active" if row.get("Goal Active?", "").strip().upper() == "Y" else "Inactive"

            goal = Goal(
                canonical_id=f"{district_id}:siras:{goal_source_id}",
                source_system="siras_like",
                source_id=goal_source_id,
                student_source_id=source_id,
                district_id=district_id,
                goal_area=goal_area,
                goal_text=goal_text,
                baseline=baseline,
                start_date=start_date,
                end_date=end_date,
                measurement_method="",
                goal_status=goal_status,
                last_modified=row.get("Exported At", "").strip(),
            )
            goals.append(goal)

    return list(student_map.values()), goals, issues, malformed
