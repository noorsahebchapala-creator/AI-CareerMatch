
"""Tests for admin role-based access control."""

import pytest
from fastapi.testclient import TestClient

import app.db.connection as db_connection
import app.core.auth_security as auth_security

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Create a test client with an isolated database."""

    test_database = tmp_path / "test_admin.db"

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


def register_and_login(client, email, password="TestPass123!"):
    """Register a test user and return a login token."""

    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test User",
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 201

    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert login_response.status_code == 200

    return login_response.json()["access_token"]


def promote_to_admin(email):
    """Promote a test user to admin in the isolated database."""

    connection = db_connection.get_connection()

    try:
        connection.execute(
            "UPDATE users SET role = 'admin' WHERE email = ?",
            (email,),
        )
        connection.commit()
    finally:
        connection.close()


def test_admin_dashboard_access(client):
    """Verify admin can access dashboard."""

    email = "admin@example.com"
    register_and_login(client, email)

    promote_to_admin(email)

    token = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "TestPass123!",
        },
    ).json()["access_token"]

    response = client.get(
        "/api/v1/admin/dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["total_users"] == 1
    assert response.json()["admins"] == 1


def test_student_cannot_access_admin_dashboard(client):
    """Verify student receives 403 Forbidden."""

    token = register_and_login(
        client,
        "student@example.com",
    )

    response = client.get(
        "/api/v1/admin/dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_admin_can_view_users(client):
    """Verify admin can access the user list."""

    email = "admin@example.com"
    register_and_login(client, email)

    promote_to_admin(email)

    token = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "TestPass123!",
        },
    ).json()["access_token"]

    response = client.get(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["total_users"] == 1
    assert response.json()["users"][0]["role"] == "admin"


def test_admin_endpoints_require_authentication(client):
    """Verify admin endpoints reject requests without a token."""

    response = client.get("/api/v1/admin/dashboard")

    assert response.status_code == 401


def test_admin_can_promote_student_to_admin(client):
    """Verify admin can change a student's role."""

    admin_email = "admin@example.com"
    register_and_login(client, admin_email)
    promote_to_admin(admin_email)

    student_email = "student@example.com"
    register_and_login(client, student_email)

    token = client.post(
        "/api/v1/auth/login",
        json={
            "email": admin_email,
            "password": "TestPass123!",
        },
    ).json()["access_token"]

    student = client.get(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["users"]

    student_id = next(
        user["id"] for user in student
        if user["email"] == student_email
    )

    response = client.patch(
        f"/api/v1/admin/users/{student_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"role": "admin"},
    )

    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"


def test_admin_can_deactivate_user(client):
    """Verify admin can deactivate a student account."""

    admin_email = "admin@example.com"
    register_and_login(client, admin_email)
    promote_to_admin(admin_email)

    student_email = "student@example.com"
    register_and_login(client, student_email)

    token = client.post(
        "/api/v1/auth/login",
        json={
            "email": admin_email,
            "password": "TestPass123!",
        },
    ).json()["access_token"]

    users = client.get(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["users"]

    student_id = next(
        user["id"] for user in users
        if user["email"] == student_email
    )

    response = client.patch(
        f"/api/v1/admin/users/{student_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"is_active": False},
    )

    assert response.status_code == 200
    assert response.json()["user"]["is_active"] is False


def test_admin_cannot_deactivate_self(client):
    """Verify admin cannot deactivate their own account."""

    email = "admin@example.com"
    register_and_login(client, email)
    promote_to_admin(email)

    token = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "TestPass123!",
        },
    ).json()["access_token"]

    user_id = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    response = client.patch(
        f"/api/v1/admin/users/{user_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"is_active": False},
    )

    assert response.status_code == 400


def test_admin_cannot_remove_last_active_admin(client):
    """Verify the last active admin cannot lose admin access."""

    email = "admin@example.com"
    register_and_login(client, email)
    promote_to_admin(email)

    token = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "TestPass123!",
        },
    ).json()["access_token"]

    user_id = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    response = client.patch(
        f"/api/v1/admin/users/{user_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"role": "student"},
    )

    assert response.status_code == 400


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
