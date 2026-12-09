"""Authentication, JWT validation, bcrypt storage, and cross-user isolation tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.main import create_app
from app.models.models import User
from tests.conftest import csrf_headers


def test_register_login_logout_and_bcrypt_hash(client: TestClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "Alice@Example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["user"]["email"] == "alice@example.com"
    assert "password_hash" not in body["user"]
    csrf = body["csrf_token"]

    # Duplicate email must fail with 409
    dup = client.post(
        "/api/auth/register",
        json={
            "email": "alice@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert dup.status_code == 409

    # Verify bcrypt hash in DB (never plaintext)
    session_factory = client.app.state.session_factory
    with session_factory() as db:
        u = db.scalar(select(User).where(User.email == "alice@example.com"))
        assert u is not None
        assert u.password_hash != "Password123"
        assert u.password_hash.startswith("$2b$")

    # Logout clears session
    out = client.post("/api/auth/logout", headers=csrf_headers(csrf))
    assert out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Invalid password rejected
    bad = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword1"},
    )
    assert bad.status_code == 401

    # Valid login succeeds
    ok = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "Password123"},
    )
    assert ok.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_expired_and_tampered_jwt_rejected(client: TestClient, test_settings: Settings) -> None:
    assert client.get("/api/conversations").status_code == 401

    now = datetime.now(timezone.utc)
    expired_tok = jwt.encode(
        {
            "sub": "user-123",
            "email": "a@example.com",
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(hours=1)).timestamp()),
        },
        test_settings.JWT_SECRET,
        algorithm="HS256",
    )
    r_exp = client.get("/api/conversations", headers={"Authorization": f"Bearer {expired_tok}"})
    assert r_exp.status_code == 401

    tampered = jwt.encode(
        {
            "sub": "user-123",
            "email": "a@example.com",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        "wrong-secret-key-0000000000000000",
        algorithm="HS256",
    )
    r_bad = client.get("/api/conversations", headers={"Authorization": f"Bearer {tampered}"})
    assert r_bad.status_code == 401


def test_strict_cross_user_data_isolation(test_settings: Settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client_a, TestClient(app) as client_b:
        reg_a = client_a.post(
            "/api/auth/register",
            json={"email": "usera@example.com", "password": "Password123"},
        )
        reg_b = client_b.post(
            "/api/auth/register",
            json={"email": "userb@example.com", "password": "Password123"},
        )
        csrf_a = reg_a.json()["csrf_token"]
        csrf_b = reg_b.json()["csrf_token"]

        # User A creates conversation, message, memory, uploaded file, and optimization run
        chat_a = client_a.post(
            "/api/chat",
            headers=csrf_headers(csrf_a),
            json={"message": "Secret project codename is ObsidianFox."},
        )
        assert chat_a.status_code == 200
        conv_a_id = chat_a.json()["conversation_id"]
        msg_a_id = chat_a.json()["assistant_message"]["id"]

        mem_a = client_a.post(
            "/api/memories",
            headers=csrf_headers(csrf_a),
            json={"content": "User A secret preference: Rust", "category": "preference"},
        )
        assert mem_a.status_code == 201
        mem_a_id = mem_a.json()["id"]

        file_a = client_a.post(
            "/api/files/upload",
            headers=csrf_headers(csrf_a),
            files={"file": ("secret_a.txt", b"Confidential User A doc", "text/plain")},
        )
        assert file_a.status_code == 201
        file_a_id = file_a.json()["id"]

        run_a = client_a.post(
            "/api/optimization/runs",
            headers=csrf_headers(csrf_a),
            json={"search_policy": "ucb", "provider_mode": "mock", "budget_max_rollouts": 2},
        )
        assert run_a.status_code == 201
        run_a_id = run_a.json()["id"]

        # User B MUST NOT see or access any of User A's records
        assert client_b.get(f"/api/conversations/{conv_a_id}").status_code == 404
        assert client_b.patch(
            f"/api/conversations/{conv_a_id}",
            headers=csrf_headers(csrf_b),
            json={"title": "Hijacked"},
        ).status_code == 404
        assert client_b.delete(
            f"/api/conversations/{conv_a_id}", headers=csrf_headers(csrf_b)
        ).status_code == 404
        assert client_b.post(
            f"/api/conversations/{conv_a_id}/branches/activate",
            headers=csrf_headers(csrf_b),
            json={"message_id": msg_a_id},
        ).status_code == 404

        assert all(m["id"] != mem_a_id for m in client_b.get("/api/memories").json())
        assert client_b.delete(f"/api/memories/{mem_a_id}", headers=csrf_headers(csrf_b)).status_code == 404

        assert client_b.get(f"/api/files/{file_a_id}").status_code == 404
        assert client_b.delete(f"/api/files/{file_a_id}", headers=csrf_headers(csrf_b)).status_code == 404

        assert client_b.get(f"/api/optimization/runs/{run_a_id}").status_code == 404
        assert client_b.get(f"/api/optimization/runs/{run_a_id}/tree").status_code == 404
        assert client_b.get(f"/api/optimization/runs/{run_a_id}/results").status_code == 404
