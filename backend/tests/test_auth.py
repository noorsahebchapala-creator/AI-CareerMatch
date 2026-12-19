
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
