"""FastAPI route dependencies for DB, auth, CSRF verification, rate limits, and LLM providers."""

from __future__ import annotations

import asyncio
import secrets
from contextlib import asynccontextmanager
from typing import AsyncIterator, Generator, Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.service import AuthService
from app.core.config import Settings, get_settings
from app.core.exceptions import ServiceUnavailableError
from app.core.metrics import MetricsRegistry
from app.llm.factory import get_llm_provider
from app.llm.provider import LLMProvider
from app.models.models import User
from app.security.auth import TokenError, decode_access_token
from app.security.rate_limit import extract_client_ip


def get_app_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if settings is not None else get_settings()


def get_metrics(request: Request) -> Optional[MetricsRegistry]:
    return getattr(request.app.state, "metrics", None)


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


async def enforce_auth_rate_limit(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> None:
    limiter = request.app.state.rate_limiter
    client_ip = extract_client_ip(request, settings.trusted_proxies_list)
    await limiter.enforce(
        policy="auth",
        key=f"{client_ip}:{request.url.path}",
        max_requests=settings.AUTH_RATE_LIMIT_REQUESTS,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
        fail_open=settings.RATE_LIMIT_AUTH_FAIL_OPEN,
    )


def _extract_token(request: Request, settings: Settings) -> tuple[Optional[str], bool]:
    cookie_token = request.cookies.get(settings.COOKIE_NAME)
    if cookie_token:
        return cookie_token, True
    auth_header = request.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip(), False
    return None, False


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    token, used_cookie = _extract_token(request, settings)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if used_cookie and request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
        csrf_cookie = request.cookies.get(settings.CSRF_COOKIE_NAME)
        csrf_header = request.headers.get("x-csrf-token")
        if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed. Please refresh and try again.",
            )

    try:
        payload = decode_access_token(token, settings)
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )

    user = AuthService.get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found.",
        )
    return user


async def enforce_chat_rate_limit(
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> None:
    limiter = request.app.state.rate_limiter
    client_ip = extract_client_ip(request, settings.trusted_proxies_list)
    await limiter.enforce(
        policy="chat",
        key=f"user:{current_user.id}:{client_ip}",
        max_requests=settings.CHAT_RATE_LIMIT_REQUESTS,
        window_seconds=settings.CHAT_RATE_LIMIT_WINDOW_SECONDS,
        fail_open=settings.RATE_LIMIT_CHAT_FAIL_OPEN,
    )


async def enforce_upload_rate_limit(
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> None:
    limiter = request.app.state.rate_limiter
    await limiter.enforce(
        policy="upload",
        key=f"user:{current_user.id}",
        max_requests=settings.UPLOAD_RATE_LIMIT_REQUESTS,
        window_seconds=settings.UPLOAD_RATE_LIMIT_WINDOW_SECONDS,
        fail_open=settings.RATE_LIMIT_UPLOAD_FAIL_OPEN,
    )


async def enforce_optimization_rate_limit(
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
) -> None:
    limiter = request.app.state.rate_limiter
    await limiter.enforce(
        policy="optimization",
        key=f"user:{current_user.id}",
        max_requests=settings.OPT_RATE_LIMIT_REQUESTS,
        window_seconds=settings.OPT_RATE_LIMIT_WINDOW_SECONDS,
        fail_open=settings.RATE_LIMIT_OPT_FAIL_OPEN,
    )


@asynccontextmanager
async def acquire_bounded_slot(
    semaphore: Optional[asyncio.Semaphore],
    *,
    timeout_seconds: float = 2.0,
    busy_message: str = "Server capacity reached. Please retry shortly.",
    metrics: Optional[MetricsRegistry] = None,
    metric_name: str = "concurrency",
) -> AsyncIterator[None]:
    if semaphore is None:
        yield
        return
    try:
        await asyncio.wait_for(semaphore.acquire(), timeout=timeout_seconds)
    except asyncio.TimeoutError as exc:
        if metrics:
            metrics.inc(f"backpressure.{metric_name}.rejected")
        raise ServiceUnavailableError(busy_message) from exc
    if metrics:
        metrics.inc(f"backpressure.{metric_name}.acquired")
    try:
        yield
    finally:
        semaphore.release()


def get_provider(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> LLMProvider:
    http_client = getattr(request.app.state, "http_client", None)
    return get_llm_provider(settings, http_client=http_client)
