
"""Basic resume information extraction using regex and keyword matching."""

import re
from typing import Any


SKILL_KEYWORDS = [
    "Python",
    "Java",
    "JavaScript",
    "C",
    "C++",
    "SQL",
    "HTML",
    "CSS",
    "FastAPI",
    "Django",
    "Flask",
    "React",
    "Node.js",
    "Git",
    "GitHub",
    "Docker",
    "Machine Learning",
    "Deep Learning",
    "NLP",
    "Data Structures",
    "Algorithms",
    "OOP",
    "DBMS",
    "REST APIs",
    "AWS",
    "Azure",
    "MongoDB",
    "PostgreSQL",
    "MySQL",
]


SECTION_HEADINGS = {
    "career objective": "objective",
    "objective": "objective",
    "summary": "summary",
    "professional summary": "summary",
    "technical skills": "skills",
    "skills": "skills",
    "education": "education",
    "academic details": "education",
    "projects": "projects",
    "personal projects": "projects",
    "experience": "experience",
    "work experience": "experience",
    "internships": "internships",
    "certifications": "certifications",
}


def _extract_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current_section = "other"

    for line in text.splitlines():
        cleaned = line.strip()

        if not cleaned:
            continue

        heading = cleaned.lower().strip(" :")

        if heading in SECTION_HEADINGS:
            current_section = SECTION_HEADINGS[heading]
            sections.setdefault(current_section, [])
        else:
            sections.setdefault(current_section, []).append(cleaned)

    return {
        key: "\n".join(lines)
        for key, lines in sections.items()
    }


def _extract_name(text: str, email: str | None) -> str | None:
    for line in text.splitlines():
        candidate = line.strip()

        if not candidate:
            continue

        if email and email.lower() in candidate.lower():
            continue

        if re.search(r"\d|@", candidate):
            continue

        if len(candidate.split()) > 5:
            continue

        if candidate.lower().strip(" :") in SECTION_HEADINGS:
            continue

        return candidate

    return None


def _extract_skills(text: str) -> list[str]:
    found = []

    for skill in SKILL_KEYWORDS:
        pattern = rf"(?<!\w){re.escape(skill)}(?!\w)"

        if re.search(pattern, text, re.IGNORECASE):
            found.append(skill)

    return found


def parse_resume_text(text: str) -> dict[str, Any]:
    """Extract basic candidate information from resume text."""

    if not text or not text.strip():
        return {
            "name": None,
            "email": None,
            "phone": None,
            "skills": [],
            "education": None,
            "projects": None,
            "experience": None,
            "sections": {},
        }

    email_match = re.search(
        r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
        text,
        re.IGNORECASE,
    )

    phone_match = re.search(
        r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)",
        text,
    )

    email = email_match.group(0) if email_match else None
    phone = phone_match.group(0) if phone_match else None

    sections = _extract_sections(text)

    return {
        "name": _extract_name(text, email),
        "email": email,
        "phone": phone,
        "skills": _extract_skills(text),
        "education": sections.get("education"),
        "projects": sections.get("projects"),
        "experience": sections.get("experience"),
        "sections": sections,
    }
