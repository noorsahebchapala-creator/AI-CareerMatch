
"""Shared FastAPI dependencies for configuration and authentication."""

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings
from app.core.auth_security import verify_access_token
from app.db.connection import get_connection
from app.db.users import initialize_users_table

security = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Return app-scoped settings so test overrides propagate to endpoints."""
    settings = getattr(request.app.state, "settings", None)
    if isinstance(settings, Settings):
        return settings
    return get_settings()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
):
    """Verify JWT and return the authenticated active user."""

    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise unauthorized

    payload = verify_access_token(credentials.credentials)

    if not payload or not payload.get("sub"):
        raise unauthorized

    try:
        user_id = int(payload["sub"])
    except (ValueError, TypeError):
        raise unauthorized

    initialize_users_table()
    connection = get_connection()

    try:
        user = connection.execute(
            """
            SELECT id, full_name, email, role, is_active, created_at
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()
    finally:
        connection.close()

    if user is None:
        raise unauthorized

    if not user["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )

    return {
        "id": user["id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
        "is_active": bool(user["is_active"]),
        "created_at": user["created_at"],
    }
def require_role(*allowed_roles: str):
    """Check whether user has permission."""

    def role_checker(
        current_user: dict = Depends(get_current_user),
    ):
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource.",
            )

        return current_user

    return role_checker