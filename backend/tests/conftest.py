"""Pytest fixtures providing isolated temp SQLite DBs, test clients, and multi-user helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    db_path = tmp_path / "test_sensei.db"
    return Settings(
        APP_NAME="Sensei Bot Test",
        ENVIRONMENT="test",
        DATABASE_URL=f"sqlite:///{db_path.as_posix()}",
        JWT_SECRET="pytest-secret-key-9876543210abcdef9876543210",
        JWT_ALGORITHM="HS256",
        JWT_EXPIRE_MINUTES=60,
        COOKIE_SECURE=False,
        COOKIE_SAMESITE="lax",
        LLM_PROVIDER_MODE="mock",
        NVIDIA_API_KEY="",
        NEMOTRON_MODEL="nvidia/nemotron-3-ultra-550b-a55b:free",
        NEMOTRON_SUPPORTS_IMAGES=False,
        UPLOAD_DIR=str(tmp_path / "uploads"),
        SNAPSHOT_DIR=str(tmp_path / "snapshots"),
        AUTH_RATE_LIMIT_REQUESTS=500,
    )


@pytest.fixture()
def client(test_settings: Settings):
    app = create_app(test_settings)
    with TestClient(app) as tc:
        yield tc


def register_user_client(
    test_settings: Settings, email: str, password: str = "Passw0rd123"
) -> Tuple[TestClient, str, str]:
    app = create_app(test_settings)
    tc = TestClient(app)
    tc.__enter__()
    resp = tc.post(
        "/api/auth/register",
        json={"email": email, "password": password, "confirm_password": password},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return tc, data["user"]["id"], data["csrf_token"]


def csrf_headers(csrf_token: str) -> Dict[str, str]:
    return {"X-CSRF-Token": csrf_token}
