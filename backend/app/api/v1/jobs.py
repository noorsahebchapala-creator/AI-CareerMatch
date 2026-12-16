
"""API endpoints for job matching and matching history."""

import json
import re

from fastapi import APIRouter, HTTPException, Query

from app.db.connection import get_connection
from app.db.history import initialize_history_table
from app.schemas.job import JobMatchRequest, JobMatchResponse

router = APIRouter(prefix="/jobs", tags=["Job Matching"])

SKILL_ALIASES = {
    "Python": ["python"],
    "Java": ["java"],
    "JavaScript": ["javascript", "js"],
    "SQL": ["sql"],
    "HTML": ["html"],
    "CSS": ["css"],
    "React": ["react", "react.js", "reactjs"],
    "Node.js": ["node.js", "nodejs"],
    "FastAPI": ["fastapi"],
    "Django": ["django"],
    "Flask": ["flask"],
    "REST APIs": ["rest api", "rest apis"],
    "Git": ["git"],
    "GitHub": ["github"],
    "Docker": ["docker"],
    "AWS": ["aws", "amazon web services"],
    "Machine Learning": ["machine learning", "ml"],
    "Deep Learning": ["deep learning"],
    "Data Structures": ["data structures", "dsa"],
    "Algorithms": ["algorithms"],
    "OOP": ["oop", "object oriented programming"],
    "DBMS": ["dbms", "database management systems"],
    "MongoDB": ["mongodb"],
    "MySQL": ["mysql"],
    "PostgreSQL": ["postgresql", "postgres"],
}


def contains_term(text: str, term: str) -> bool:
    pattern = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def extract_required_skills(description: str) -> list[str]:
    return [
        skill
        for skill, aliases in SKILL_ALIASES.items()
        if any(contains_term(description, alias) for alias in aliases)
    ]


@router.post("/match", response_model=JobMatchResponse)
def match_resume_with_job(request: JobMatchRequest):
    required = extract_required_skills(request.job_description)

    if not required:
        raise HTTPException(
            status_code=422,
            detail="No supported skills found in job description."
        )

    resume_skills = {
        skill.strip().lower()
        for skill in request.resume_skills
        if skill.strip()
    }

    matched = [
        skill for skill in required
        if skill.lower() in resume_skills
    ]

    missing = [
        skill for skill in required
        if skill.lower() not in resume_skills
    ]

    percentage = round(len(matched) / len(required) * 100, 2)

    recommendations = [
        f"Consider learning {skill}." for skill in missing
    ]

    if not missing:
        recommendations.append(
            "Your resume contains all detected required skills."
        )

    if percentage >= 80:
        message = "Excellent skill match!"
    elif percentage >= 60:
        message = "Good skill match."
    else:
        message = "Some important skills need improvement."

    result = JobMatchResponse(
        job_title=request.job_title,
        match_percentage=percentage,
        matched_skills=matched,
        missing_skills=missing,
        required_skills=required,
        recommendations=recommendations,
        message=message,
    )

    initialize_history_table()
    connection = get_connection()

    try:
        connection.execute(
            """
            INSERT INTO job_match_history (
                job_title,
                match_percentage,
                matched_skills,
                missing_skills,
                required_skills,
                recommendations,
                message
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result.job_title,
                result.match_percentage,
                json.dumps(result.matched_skills),
                json.dumps(result.missing_skills),
                json.dumps(result.required_skills),
                json.dumps(result.recommendations),
                result.message,
            ),
        )
        connection.commit()
    finally:
        connection.close()

    return result


@router.get("/history")
def get_job_matching_history():
    """Retrieve previously saved job matching results."""

    initialize_history_table()
    connection = get_connection()

    try:
        rows = connection.execute(
            """
            SELECT *
            FROM job_match_history
            ORDER BY id DESC
            """
        ).fetchall()

        return [
            {
                "id": row["id"],
                "job_title": row["job_title"],
                "match_percentage": row["match_percentage"],
                "matched_skills": json.loads(row["matched_skills"]),
                "missing_skills": json.loads(row["missing_skills"]),
                "required_skills": json.loads(row["required_skills"]),
                "recommendations": json.loads(row["recommendations"]),
                "message": row["message"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
    finally:
        connection.close()

@router.get("/history/paginated")
def get_paginated_job_matching_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=100),
):
    """Retrieve job matching history using pagination."""

    initialize_history_table()
    connection = get_connection()

    try:
        total_records = connection.execute(
            "SELECT COUNT(*) FROM job_match_history"
        ).fetchone()[0]

        total_pages = (total_records + limit - 1) // limit
        offset = (page - 1) * limit

        rows = connection.execute(
            """
            SELECT *
            FROM job_match_history
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

        items = [
            {
                "id": row["id"],
                "job_title": row["job_title"],
                "match_percentage": row["match_percentage"],
                "matched_skills": json.loads(row["matched_skills"]),
                "missing_skills": json.loads(row["missing_skills"]),
                "required_skills": json.loads(row["required_skills"]),
                "recommendations": json.loads(row["recommendations"]),
                "message": row["message"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

        return {
            "total_records": total_records,
            "total_pages": total_pages,
            "current_page": page,
            "limit": limit,
            "items": items,
        }
    finally:
        connection.close()

@router.get("/history/search")
def search_job_matching_history(
    job_title: str | None = Query(default=None, min_length=1),
    min_match: float | None = Query(default=None, ge=0, le=100),
    max_match: float | None = Query(default=None, ge=0, le=100),
):
    """Search and filter job matching history."""

    if (
        min_match is not None
        and max_match is not None
        and min_match > max_match
    ):
        raise HTTPException(
            status_code=422,
            detail="min_match cannot be greater than max_match.",
        )

    initialize_history_table()
    connection = get_connection()

    try:
        query = "SELECT * FROM job_match_history WHERE 1=1"
        parameters = []

        if job_title:
            query += " AND job_title LIKE ?"
            parameters.append(f"%{job_title}%")

        if min_match is not None:
            query += " AND match_percentage >= ?"
            parameters.append(min_match)

        if max_match is not None:
            query += " AND match_percentage <= ?"
            parameters.append(max_match)

        query += " ORDER BY id DESC"

        rows = connection.execute(
            query, parameters
        ).fetchall()

        return [
            {
                "id": row["id"],
                "job_title": row["job_title"],
                "match_percentage": row["match_percentage"],
                "matched_skills": json.loads(row["matched_skills"]),
                "missing_skills": json.loads(row["missing_skills"]),
                "required_skills": json.loads(row["required_skills"]),
                "recommendations": json.loads(row["recommendations"]),
                "message": row["message"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
    finally:
        connection.close()

@router.get("/history/{history_id}")
def get_job_matching_history_by_id(history_id: int):
    """Retrieve a single job matching history record by ID."""

    initialize_history_table()
    connection = get_connection()

    try:
        row = connection.execute(
            """
            SELECT *
            FROM job_match_history
            WHERE id = ?
            """,
            (history_id,),
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=404,
                detail="Job matching history record not found.",
            )

        return {
            "id": row["id"],
            "job_title": row["job_title"],
            "match_percentage": row["match_percentage"],
            "matched_skills": json.loads(row["matched_skills"]),
            "missing_skills": json.loads(row["missing_skills"]),
            "required_skills": json.loads(row["required_skills"]),
            "recommendations": json.loads(row["recommendations"]),
            "message": row["message"],
            "created_at": row["created_at"],
        }
    finally:
        connection.close()

@router.delete("/history/{history_id}")
def delete_job_matching_history(history_id: int):
    """Delete a job matching history record by ID."""

    initialize_history_table()
    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            DELETE FROM job_match_history
            WHERE id = ?
            """,
            (history_id,),
        )

        connection.commit()

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Job matching history record not found.",
            )

        return {
            "message": "Job matching history deleted successfully.",
            "deleted_id": history_id,
        }
    finally:
        connection.close()
