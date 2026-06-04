"""Write vector document JSONL output."""

import json
from pathlib import Path
from ..models import Student, Goal


def write_vector_documents(students: list[Student], goals: list[Goal], output_dir: Path) -> None:
    """Write vector documents as JSONL for embedding."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "vector_documents.jsonl"

    # Build student lookup for goal docs, keyed by (source_system, district_id, source_id)
    # to avoid collisions across sources/districts
    student_map = {(s.source_system, s.district_id, s.source_id): s for s in students}

    with open(path, "w", encoding="utf-8") as f:
        # Student profile documents
        for s in students:
            accom_text = "; ".join(s.accommodations) if s.accommodations else "None"
            text = (
                f"{s.first_name} {s.last_name} is a grade {s.grade_level} student "
                f"with {s.primary_disability}. "
                f"Case manager: {s.case_manager_name}. "
                f"Accommodations: {accom_text}."
            )
            doc = {
                "document_id": f"{s.source_system}:{s.district_id}:student:{s.source_id}:profile",
                "source_system": s.source_system,
                "entity_type": "student_profile",
                "source_id": s.source_id,
                "text": text,
                "metadata": {
                    "district_id": s.district_id,
                    "school_year": s.school_year,
                    "student_source_id": s.source_id,
                    "grade_level": str(s.grade_level) if s.grade_level is not None else "",
                    "disability_category": s.primary_disability,
                },
            }
            f.write(json.dumps(doc) + "\n")

        # Goal documents
        for g in goals:
            student = student_map.get((g.source_system, g.district_id, g.student_source_id))
            student_name = f"{student.first_name} {student.last_name}" if student else "Unknown"
            baseline_text = f" Baseline: {g.baseline}" if g.baseline else ""
            text = (
                f"{g.goal_area} goal for {student_name}: "
                f"{g.goal_text}{baseline_text}"
            )
            doc = {
                "document_id": f"{g.source_system}:{g.district_id}:goal:{g.source_id}",
                "source_system": g.source_system,
                "entity_type": "iep_goal",
                "source_id": g.source_id,
                "text": text,
                "metadata": {
                    "district_id": g.district_id,
                    "student_source_id": g.student_source_id,
                    "goal_area": g.goal_area,
                    "goal_status": g.goal_status,
                },
            }
            f.write(json.dumps(doc) + "\n")
