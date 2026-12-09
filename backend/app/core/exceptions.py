"""Domain and API exception hierarchy."""

from __future__ import annotations


class AppError(Exception):
    """Base application exception mapped to consistent HTTP JSON error responses."""

    def __init__(self, message: str, status_code: int = 400, code: str = "app_error") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class AuthenticationError(AppError):
    def __init__(self, message: str = "Authentication failed.") -> None:
        super().__init__(message, status_code=401, code="authentication_error")


class ConflictError(AppError):
    def __init__(self, message: str = "Resource already exists.") -> None:
        super().__init__(message, status_code=409, code="conflict_error")


class NotFoundError(AppError):
    def __init__(self, message: str = "Requested resource was not found.") -> None:
        super().__init__(message, status_code=404, code="not_found")


class ForbiddenError(AppError):
    def __init__(self, message: str = "You do not have permission to access this resource.") -> None:
        super().__init__(message, status_code=403, code="forbidden")


class ValidationAppError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422, code="validation_error")


class ProviderConfigError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=503, code="provider_config_error")


class ProviderError(AppError):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message, status_code=status_code, code="provider_error")


class RateLimitError(AppError):
    def __init__(self, message: str = "Too many requests. Please wait and try again.") -> None:
        super().__init__(message, status_code=429, code="rate_limit_exceeded")


class PayloadTooLargeError(AppError):
    def __init__(self, message: str = "Uploaded payload exceeds maximum allowed size.") -> None:
        super().__init__(message, status_code=413, code="payload_too_large")


class ServiceUnavailableError(AppError):
    def __init__(self, message: str = "Service is temporarily unavailable.") -> None:
        super().__init__(message, status_code=503, code="service_unavailable")
