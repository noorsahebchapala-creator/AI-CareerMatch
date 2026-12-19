
"""User registration, login, and profile API endpoints."""

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.db.connection import get_connection
from app.db.users import initialize_users_table
from app.schemas.auth import (
    UserRegisterRequest,
    UserResponse,
    UserLoginRequest,
    TokenResponse,
)
from app.core.auth_security import (
    hash_password,
    verify_password,
    create_access_token,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(user: UserRegisterRequest):
    """Register a new student account."""

    email = str(user.email).lower()

    initialize_users_table()
    connection = get_connection()

    try:
        existing_user = connection.execute(
            "SELECT id FROM users WHERE email = ?",
            (email,),
        ).fetchone()

        if existing_user:
            raise HTTPException(
                status_code=409,
                detail="Email is already registered.",
            )

        cursor = connection.execute(
            """
            INSERT INTO users (
                full_name,
                email,
                hashed_password,
                role
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                user.full_name.strip(),
                email,
                hash_password(user.password),
                "student",
            ),
        )

        connection.commit()

        row = connection.execute(
            "SELECT * FROM users WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()

        return {
            "id": row["id"],
            "full_name": row["full_name"],
            "email": row["email"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        }

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Email is already registered.",
        )
    finally:
        connection.close()


@router.post("/login", response_model=TokenResponse)
def login_user(user: UserLoginRequest):
    """Authenticate a user and return a JWT access token."""

    email = str(user.email).lower()

    initialize_users_table()
    connection = get_connection()

    try:
        row = connection.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        connection.close()

    if not row or not verify_password(
        user.password,
        row["hashed_password"],
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )

    access_token = create_access_token(int(row["id"]))

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": row["id"],
            "full_name": row["full_name"],
            "email": row["email"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        },
    }


@router.get("/me", response_model=UserResponse)
def get_my_profile(
    current_user: dict = Depends(get_current_user),
):
    """Return the currently authenticated user's profile."""
    return current_user
