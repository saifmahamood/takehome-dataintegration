"""Canonical data models for IEP integration."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Student:
    canonical_id: str
    source_system: str
    source_id: str
    district_id: str
    school_year: str
    sis_id: str
    state_id: str
    first_name: str
    last_name: str
    dob: Optional[str]  # ISO date string or None
    grade_level: Optional[int]
    school_name: str
    iep_status: str
    primary_disability: str
    case_manager_name: str
    case_manager_email: Optional[str]
    accommodations: list = field(default_factory=list)
    last_modified: str = ""
    record_status: str = "active"


@dataclass
class Goal:
    canonical_id: str
    source_system: str
    source_id: str
    student_source_id: str
    district_id: str
    goal_area: str
    goal_text: str
    baseline: Optional[str]
    start_date: Optional[str]
    end_date: Optional[str]
    measurement_method: str
    goal_status: str
    last_modified: str = ""


@dataclass
class ValidationIssue:
    severity: str  # "critical" or "warning"
    code: str
    entity_type: str  # "student" or "goal"
    row: Optional[int]
    message: str


@dataclass
class MalformedRecord:
    source_system: str
    entity_type: str        # "student" or "goal"
    row: Optional[int]
    reason_code: str        # e.g. "MISSING_STUDENT_ID", "MISSING_GOAL_ID"
    reason_message: str
    raw_data: dict          # the original CSV row as-is
