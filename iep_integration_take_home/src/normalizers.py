"""Normalization functions for messy IEP data."""

import re
from datetime import datetime

DISABILITY_MAP = {
    "sld": "Specific Learning Disability",
    "specific learning disability": "Specific Learning Disability",
    "ohi": "Other Health Impairment",
    "other health impairment": "Other Health Impairment",
    "aut": "Autism",
    "autism": "Autism",
    "asd": "Autism",
    "autism spectrum disorder": "Autism",
    "ed": "Emotional Disturbance",
    "emotional disturbance": "Emotional Disturbance",
    "id": "Intellectual Disability",
    "intellectual disability": "Intellectual Disability",
    "sl": "Speech or Language Impairment",
    "speech or language impairment": "Speech or Language Impairment",
}

GOAL_AREA_MAP = {
    "reading": "Reading",
    "reading comprehension": "Reading",
    "read": "Reading",
    "math": "Math",
    "mathematics": "Math",
    "writing": "Writing",
    "behavior": "Behavior",
    "speech": "Speech",
    "communication": "Communication",
}


def normalize_grade(raw: str) -> int | None:
    """Normalize grade level to integer. Returns None if unparseable."""
    if not raw:
        return None
    raw = raw.strip()
    # "Grade 6" → 6
    m = re.match(r"[Gg]rade\s+(\d+)", raw)
    if m:
        return int(m.group(1))
    # "5th", "1st", "2nd", "3rd" → integer
    m = re.match(r"(\d+)\s*(?:st|nd|rd|th)", raw)
    if m:
        return int(m.group(1))
    # "04", "6" → integer
    m = re.match(r"^(\d+)$", raw)
    if m:
        return int(m.group(1))
    return None


def normalize_disability(raw: str) -> str:
    """Normalize disability category to canonical string."""
    if not raw:
        return ""
    key = raw.strip().lower()
    return DISABILITY_MAP.get(key, raw.strip())


def normalize_goal_area(raw: str) -> str:
    """Normalize goal area to canonical string."""
    if not raw:
        return ""
    key = raw.strip().lower()
    return GOAL_AREA_MAP.get(key, raw.strip())


def normalize_accommodations(raw: str) -> list[str]:
    """Split accommodations string by ; or | and strip whitespace."""
    if not raw:
        return []
    parts = re.split(r"[;|]", raw)
    return [p.strip() for p in parts if p.strip()]


def parse_name(raw: str) -> tuple[str, str]:
    """Parse 'LAST, FIRST' or 'First Last' into (first, last)."""
    if not raw:
        return ("", "")
    raw = raw.strip().strip('"')
    if "," in raw:
        parts = raw.split(",", 1)
        last = parts[0].strip().title()
        first = parts[1].strip().title()
        return (first, last)
    parts = raw.strip().split()
    if len(parts) >= 2:
        return (parts[0].strip().title(), " ".join(parts[1:]).strip().title())
    return (raw.strip().title(), "")


def parse_date(raw: str) -> str | None:
    """Parse various date formats to ISO date string. Returns None on failure."""
    if not raw or not raw.strip():
        return None
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def parse_case_manager(raw: str) -> tuple[str, str | None]:
    """Parse 'Name <email>' or 'Name' into (name, email_or_None)."""
    if not raw:
        return ("", None)
    raw = raw.strip()
    m = re.match(r"^(.+?)\s*<([^>]+)>$", raw)
    if m:
        return (m.group(1).strip(), m.group(2).strip())
    return (raw, None)


def is_valid_email(email: str) -> bool:
    """Basic email format validation."""
    if not email:
        return False
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()))
