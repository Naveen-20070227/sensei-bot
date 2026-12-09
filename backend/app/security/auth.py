"""Password hashing with bcrypt, JWT issuance/validation, and CSRF token generation."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import bcrypt
import jwt

from app.core.config import Settings


class TokenError(Exception):
    """Raised when a JWT access token is expired, malformed, or invalid."""


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt (12 rounds)."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time verification of a plaintext password against a bcrypt hash."""
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: str, email: str, settings: Settings) -> str:
    """Issue a signed JWT with explicit expiration, optional issuer/audience, and required claims."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload: Dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": secrets.token_hex(12),
    }
    if settings.JWT_ISSUER.strip():
        payload["iss"] = settings.JWT_ISSUER.strip()
    if settings.JWT_AUDIENCE.strip():
        payload["aud"] = settings.JWT_AUDIENCE.strip()
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> Dict[str, Any]:
    """Decode and strictly verify a JWT access token using the configured algorithm and claims."""
    try:
        kwargs: Dict[str, Any] = {
            "algorithms": [settings.JWT_ALGORITHM],
            "options": {"require": ["sub", "exp", "iat", "email"]},
        }
        if settings.JWT_ISSUER.strip():
            kwargs["issuer"] = settings.JWT_ISSUER.strip()
        if settings.JWT_AUDIENCE.strip():
            kwargs["audience"] = settings.JWT_AUDIENCE.strip()
        else:
            kwargs["options"]["verify_aud"] = False
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            **kwargs,
        )
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Session expired. Please sign in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Invalid authentication credentials.") from exc


def generate_csrf_token() -> str:
    """Generate a high-entropy CSRF double-submit token."""
    return secrets.token_urlsafe(32)
