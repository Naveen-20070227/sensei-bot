"""Authentication routes: register, login, logout, and session validation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    enforce_auth_rate_limit,
    get_app_settings,
    get_current_user,
    get_db,
)
from app.auth.service import AuthService
from app.core.config import Settings
from app.models.models import User
from app.schemas import AuthResponse, LoginRequest, RegisterRequest, UserResponse
from app.security.auth import create_access_token, generate_csrf_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_auth_cookies(response: Response, token: str, csrf_token: str, settings: Settings) -> None:
    max_age = settings.JWT_EXPIRE_MINUTES * 60
    response.set_cookie(
        key=settings.COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=settings.CSRF_COOKIE_NAME,
        path="/",
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
def register(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AuthResponse:
    user = AuthService.register_user(
        db,
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
    )
    token = create_access_token(user.id, user.email, settings)
    csrf = generate_csrf_token()
    _set_auth_cookies(response, token, csrf, settings)
    return AuthResponse(user=UserResponse.model_validate(user), csrf_token=csrf)


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AuthResponse:
    user = AuthService.authenticate_user(db, email=payload.email, password=payload.password)
    token = create_access_token(user.id, user.email, settings)
    csrf = generate_csrf_token()
    _set_auth_cookies(response, token, csrf, settings)
    return AuthResponse(user=UserResponse.model_validate(user), csrf_token=csrf)


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    response: Response,
    _current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    _clear_auth_cookies(response, settings)
    return {"message": "Signed out successfully."}


@router.get("/me", response_model=UserResponse)
def me(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> UserResponse:
    csrf = request.cookies.get(settings.CSRF_COOKIE_NAME) or generate_csrf_token()
    response.headers["X-CSRF-Token"] = csrf
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=csrf,
        max_age=settings.JWT_EXPIRE_MINUTES * 60,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )
    return UserResponse.model_validate(current_user)
