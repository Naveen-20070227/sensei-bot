"""User registration, authentication, and lookup service."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, ConflictError
from app.models.models import User
from app.security.auth import hash_password, verify_password


class AuthService:
    """Handles user registration and credential verification using bcrypt."""

    @staticmethod
    def register_user(
        db: Session,
        *,
        email: str,
        password: str,
        display_name: Optional[str] = None,
    ) -> User:
        normalized_email = email.strip().lower()
        existing = db.scalar(select(User).where(User.email == normalized_email))
        if existing is not None:
            raise ConflictError("An account with this email already exists.")

        user = User(
            email=normalized_email,
            password_hash=hash_password(password),
            display_name=display_name.strip() if display_name else None,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    @staticmethod
    def authenticate_user(db: Session, *, email: str, password: str) -> User:
        normalized_email = email.strip().lower()
        user = db.scalar(select(User).where(User.email == normalized_email))
        if user is None or not verify_password(password, user.password_hash):
            raise AuthenticationError("Invalid email or password.")
        return user

    @staticmethod
    def get_user_by_id(db: Session, user_id: str) -> Optional[User]:
        return db.scalar(select(User).where(User.id == user_id))
