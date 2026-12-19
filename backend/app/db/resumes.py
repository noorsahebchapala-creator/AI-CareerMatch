
"""Database operations for user-owned resume records."""

import json

from app.db.connection import get_connection
from app.db.users import initialize_users_table


def initialize_resumes_table() -> None:
    """Create the resumes table if it does not exist."""

    initialize_users_table()

    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS resumes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                resume_id TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                file_size_bytes INTEGER NOT NULL,
                content_hash_sha256 TEXT NOT NULL,
                page_count INTEGER NOT NULL,
                character_count INTEGER NOT NULL,
                word_count INTEGER NOT NULL,
                extraction_status TEXT NOT NULL,
                resume_data TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
                    ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_resumes_user_id
            ON resumes(user_id)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_resumes_user_created
            ON resumes(user_id, id)
            """
        )


def save_resume(user_id: int, resume_data: dict) -> None:
    """Save a resume belonging to a specific user."""

    initialize_resumes_table()

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO resumes (
                resume_id,
                user_id,
                filename,
                file_size_bytes,
                content_hash_sha256,
                page_count,
                character_count,
                word_count,
                extraction_status,
                resume_data
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                resume_data["resume_id"],
                user_id,
                resume_data["filename"],
                resume_data["file_size_bytes"],
                resume_data["content_hash_sha256"],
                resume_data["page_count"],
                resume_data["character_count"],
                resume_data["word_count"],
                resume_data["extraction_status"],
                json.dumps(resume_data),
            ),
        )


def get_resume_history(
    user_id: int,
    limit: int = 20,
    offset: int = 0,
    search: str | None = None,
    extraction_status: str | None = None,
    sort_order: str = "newest",
) -> dict:
    """Return filtered, sorted, paginated resume history."""

    initialize_resumes_table()

    if sort_order not in ("newest", "oldest"):
        raise ValueError("sort_order must be newest or oldest.")

    conditions = ["user_id = ?"]
    parameters: list = [user_id]

    if search:
        conditions.append("LOWER(filename) LIKE LOWER(?)")
        parameters.append(f"%{search.strip()}%")

    if extraction_status:
        if extraction_status not in (
            "success",
            "scanned_or_low_text",
        ):
            raise ValueError("Invalid extraction status.")

        conditions.append("extraction_status = ?")
        parameters.append(extraction_status)

    where_clause = " AND ".join(conditions)
    order_clause = "DESC" if sort_order == "newest" else "ASC"

    with get_connection() as connection:
        total = connection.execute(
            f"""
            SELECT COUNT(*)
            FROM resumes
            WHERE {where_clause}
            """,
            parameters,
        ).fetchone()[0]

        rows = connection.execute(
            f"""
            SELECT
                resume_id,
                filename,
                file_size_bytes,
                page_count,
                character_count,
                word_count,
                extraction_status,
                created_at
            FROM resumes
            WHERE {where_clause}
            ORDER BY id {order_clause}
            LIMIT ? OFFSET ?
            """,
            parameters + [limit, offset],
        ).fetchall()

    return {
        "total_records": total,
        "items": [
            {
                "resume_id": row["resume_id"],
                "filename": row["filename"],
                "file_size_bytes": row["file_size_bytes"],
                "page_count": row["page_count"],
                "character_count": row["character_count"],
                "word_count": row["word_count"],
                "extraction_status": row["extraction_status"],
                "created_at": row["created_at"],
            }
            for row in rows
        ],
    }


def get_resume_by_id(user_id: int, resume_id: str) -> dict | None:
    """Get a resume only if it belongs to the requested user."""

    initialize_resumes_table()

    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT resume_data, created_at
            FROM resumes
            WHERE user_id = ? AND resume_id = ?
            """,
            (user_id, resume_id),
        ).fetchone()

    if row is None:
        return None

    resume = json.loads(row["resume_data"])
    resume["created_at"] = row["created_at"]

    return resume


def delete_resume(user_id: int, resume_id: str) -> bool:
    """Delete a resume only if it belongs to the requested user."""

    initialize_resumes_table()

    with get_connection() as connection:
        cursor = connection.execute(
            """
            DELETE FROM resumes
            WHERE user_id = ? AND resume_id = ?
            """,
            (user_id, resume_id),
        )

        return cursor.rowcount > 0
