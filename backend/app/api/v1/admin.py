
"""Admin dashboard and user management APIs."""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import require_role
from app.db.connection import get_connection
from app.db.users import initialize_users_table
from app.schemas.auth import AdminUserUpdateRequest

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
)


@router.get("/dashboard")
def admin_dashboard(
    current_user: dict = Depends(require_role("admin")),
):
    """Return admin dashboard statistics."""

    initialize_users_table()
    connection = get_connection()

    try:
        total_users = connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        active_users = connection.execute(
            "SELECT COUNT(*) FROM users WHERE is_active = 1"
        ).fetchone()[0]

        student_count = connection.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'student'"
        ).fetchone()[0]

        admin_count = connection.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin'"
        ).fetchone()[0]

        return {
            "message": "Admin dashboard loaded successfully.",
            "total_users": total_users,
            "active_users": active_users,
            "students": student_count,
            "admins": admin_count,
        }

    finally:
        connection.close()


@router.get("/users")
def get_all_users(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=100),
    current_user: dict = Depends(require_role("admin")),
):
    """Return paginated user information."""

    initialize_users_table()
    connection = get_connection()

    try:
        total_users = connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        offset = (page - 1) * limit

        rows = connection.execute(
            """
            SELECT id, full_name, email, role, is_active, created_at
            FROM users
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

        return {
            "total_users": total_users,
            "page": page,
            "limit": limit,
            "users": [
                {
                    "id": row["id"],
                    "full_name": row["full_name"],
                    "email": row["email"],
                    "role": row["role"],
                    "is_active": bool(row["is_active"]),
                    "created_at": row["created_at"],
                }
                for row in rows
            ],
        }

    finally:
        connection.close()


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    user_data: AdminUserUpdateRequest,
    current_user: dict = Depends(require_role("admin")),
):
    """Update a user's role or account status."""

    initialize_users_table()
    connection = get_connection()

    try:
        target_user = connection.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

        if not target_user:
            raise HTTPException(
                status_code=404,
                detail="User not found.",
            )

        new_role = (
            user_data.role
            if user_data.role is not None
            else target_user["role"]
        )

        new_is_active = (
            user_data.is_active
            if user_data.is_active is not None
            else bool(target_user["is_active"])
        )

        # Prevent administrators from locking themselves out.
        if user_id == current_user["id"]:
            if new_role != "admin" or not new_is_active:
                raise HTTPException(
                    status_code=400,
                    detail="You cannot demote or deactivate your own account.",
                )

        # Prevent removing or deactivating the last active admin.
        removes_admin_access = (
            target_user["role"] == "admin"
            and bool(target_user["is_active"])
            and (new_role != "admin" or not new_is_active)
        )

        if removes_admin_access:
            active_admins = connection.execute(
                """
                SELECT COUNT(*) FROM users
                WHERE role = 'admin' AND is_active = 1
                """
            ).fetchone()[0]

            if active_admins <= 1:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot remove the last active administrator.",
                )

        connection.execute(
            """
            UPDATE users
            SET role = ?, is_active = ?
            WHERE id = ?
            """,
            (new_role, int(new_is_active), user_id),
        )
        connection.commit()

        updated_user = connection.execute(
            """
            SELECT id, full_name, email, role, is_active, created_at
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()

        return {
            "message": "User updated successfully.",
            "user": {
                "id": updated_user["id"],
                "full_name": updated_user["full_name"],
                "email": updated_user["email"],
                "role": updated_user["role"],
                "is_active": bool(updated_user["is_active"]),
                "created_at": updated_user["created_at"],
            },
        }

    finally:
        connection.close()
