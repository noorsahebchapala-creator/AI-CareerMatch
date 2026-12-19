
"""Tests for user registration, login, and JWT authentication."""

import pytest
from fastapi.testclient import TestClient

import app.db.connection as db_connection
import app.core.auth_security as auth_security

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Create a test client with an isolated temporary database."""
    test_database = tmp_path / "test_auth.db"

    monkeypatch.setattr(
        db_connection,
        "get_database_path",
        lambda: test_database,
    )

    test_settings = Settings(
        app_env="testing",
        jwt_secret_key="test-only-secret-key-at-least-32-bytes-long",
    )

    monkeypatch.setattr(
        auth_security,
        "get_settings",
        lambda: test_settings,
    )

    application = create_app(test_settings)

    with TestClient(application) as test_client:
        yield test_client


def test_user_registration(client):
    """Verify that a new user can register successfully."""
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Student",
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["full_name"] == "Test Student"
    assert data["email"] == "student@example.com"
    assert data["role"] == "student"
    assert data["is_active"] is True
    assert "hashed_password" not in data


def test_duplicate_registration_is_rejected(client):
    """Verify duplicate email registration returns conflict."""
    user = {
        "full_name": "Test Student",
        "email": "student@example.com",
        "password": "TestPass123!",
    }

    first_response = client.post("/api/v1/auth/register", json=user)
    second_response = client.post("/api/v1/auth/register", json=user)

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_login_with_valid_credentials(client):
    """Verify valid credentials return a JWT access token."""
    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Student",
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["user"]["email"] == "student@example.com"


def test_login_with_wrong_password_is_rejected(client):
    """Verify incorrect passwords return unauthorized."""
    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Student",
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "student@example.com",
            "password": "WrongPass123!",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."


def test_profile_requires_authentication(client):
    """Verify the profile endpoint rejects requests without a token."""
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401


def test_profile_with_valid_token(client):
    """Verify a valid JWT can access the user's profile."""
    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Student",
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    token = login_response.json()["access_token"]

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["full_name"] == "Test Student"
    assert data["email"] == "student@example.com"
    assert data["role"] == "student"


def test_user_can_update_own_profile(client):
    """Verify authenticated users can update their profile."""

    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Student",
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    token = login.json()["access_token"]

    response = client.put(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "full_name": "Updated Student",
            "email": "updated@example.com",
        },
    )

    assert response.status_code == 200
    assert response.json()["full_name"] == "Updated Student"
    assert response.json()["email"] == "updated@example.com"


def test_profile_update_rejects_duplicate_email(client):
    """Verify users cannot take another user's email."""

    for name, email in [
        ("Student One", "one@example.com"),
        ("Student Two", "two@example.com"),
    ]:
        client.post(
            "/api/v1/auth/register",
            json={
                "full_name": name,
                "email": email,
                "password": "TestPass123!",
            },
        )

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "one@example.com",
            "password": "TestPass123!",
        },
    )

    token = login.json()["access_token"]

    response = client.put(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "full_name": "Student One",
            "email": "two@example.com",
        },
    )

    assert response.status_code == 409


def test_user_can_change_password(client):
    """Verify users can change their password."""

    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Student",
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    token = login.json()["access_token"]

    response = client.put(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "current_password": "TestPass123!",
            "new_password": "NewPass123!",
        },
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Password changed successfully."

    new_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "student@example.com",
            "password": "NewPass123!",
        },
    )

    assert new_login.status_code == 200


def test_password_change_rejects_wrong_current_password(client):
    """Verify an incorrect current password is rejected."""

    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Student",
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "student@example.com",
            "password": "TestPass123!",
        },
    )

    token = login.json()["access_token"]

    response = client.put(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "current_password": "WrongPass123!",
            "new_password": "NewPass123!",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Current password is incorrect."
