"""Post-parse validation of canonical records."""

from .models import Student, Goal, ValidationIssue


def validate_students(students: list[Student]) -> list[ValidationIssue]:
    """Validate canonical student records."""
    issues = []
    for s in students:
        if not s.source_id:
            issues.append(ValidationIssue("critical", "MISSING_STUDENT_ID", "student", None,
                                          f"Student record missing source_id"))
        if not s.dob:
            issues.append(ValidationIssue("critical", "MISSING_DOB", "student", None,
                                          f"Student {s.source_id} missing DOB"))
    return issues


def validate_goals(goals: list[Goal], valid_student_ids: set[str]) -> list[ValidationIssue]:
    """Validate canonical goal records."""
    issues = []
    for g in goals:
        if not g.goal_text:
            issues.append(ValidationIssue("critical", "MISSING_GOAL_TEXT", "goal", None,
                                          f"Goal {g.source_id} missing goal_text"))
        if g.student_source_id not in valid_student_ids:
            issues.append(ValidationIssue("critical", "ORPHAN_GOAL", "goal", None,
                                          f"Goal {g.source_id} references missing student {g.student_source_id}"))
    return issues
