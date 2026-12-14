"""Error taxonomy and classification.

Every failure is mapped to a small set of categories so that the API can return a stable
error contract, retries are only attempted for retryable categories, and dashboards can
aggregate failures by type.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ErrorCategory(StrEnum):
    VALIDATION = "validation"
    NOT_FOUND = "not_found"
    SECURITY = "security"
    RATE_LIMITED = "rate_limited"
    UPSTREAM_UNAVAILABLE = "upstream_unavailable"
    TIMEOUT = "timeout"
    BUDGET_EXCEEDED = "budget_exceeded"
    DATA_QUALITY = "data_quality"
    CONFIGURATION = "configuration"
    INTERNAL = "internal"


_HTTP_STATUS = {
    ErrorCategory.VALIDATION: 422,
    ErrorCategory.NOT_FOUND: 404,
    ErrorCategory.SECURITY: 400,
    ErrorCategory.RATE_LIMITED: 429,
    ErrorCategory.UPSTREAM_UNAVAILABLE: 503,
    ErrorCategory.TIMEOUT: 504,
    ErrorCategory.BUDGET_EXCEEDED: 402,
    ErrorCategory.DATA_QUALITY: 422,
    ErrorCategory.CONFIGURATION: 500,
    ErrorCategory.INTERNAL: 500,
}

_RETRYABLE = {ErrorCategory.RATE_LIMITED, ErrorCategory.UPSTREAM_UNAVAILABLE, ErrorCategory.TIMEOUT}


class FinIntelError(Exception):
    category: ErrorCategory = ErrorCategory.INTERNAL
    code: str = "internal_error"

    def __init__(self, message: str, *, code: str | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}

    @property
    def retryable(self) -> bool:
        return self.category in _RETRYABLE

    @property
    def http_status(self) -> int:
        return _HTTP_STATUS[self.category]


class ConfigurationError(FinIntelError):
    category = ErrorCategory.CONFIGURATION
    code = "configuration_error"


class ValidationError(FinIntelError):
    category = ErrorCategory.VALIDATION
    code = "validation_error"


class NotFoundError(FinIntelError):
    category = ErrorCategory.NOT_FOUND
    code = "not_found"


class SecurityViolation(FinIntelError):
    category = ErrorCategory.SECURITY
    code = "security_violation"


class SQLValidationError(SecurityViolation):
    code = "sql_rejected"


class UpstreamUnavailable(FinIntelError):
    category = ErrorCategory.UPSTREAM_UNAVAILABLE
    code = "upstream_unavailable"


class UpstreamRateLimited(FinIntelError):
    category = ErrorCategory.RATE_LIMITED
    code = "upstream_rate_limited"


class OperationTimeout(FinIntelError):
    category = ErrorCategory.TIMEOUT
    code = "timeout"


class BudgetExceeded(FinIntelError):
    category = ErrorCategory.BUDGET_EXCEEDED
    code = "budget_exceeded"


class DataQualityError(FinIntelError):
    category = ErrorCategory.DATA_QUALITY
    code = "data_quality"


class ParsingError(DataQualityError):
    code = "parsing_error"


class ProviderUnavailable(UpstreamUnavailable):
    code = "provider_unavailable"


@dataclass(frozen=True)
class ErrorInfo:
    category: ErrorCategory
    code: str
    message: str
    retryable: bool
    http_status: int

    def to_dict(self) -> dict:
        return {
            "category": self.category.value,
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
        }


def classify_exception(exc: BaseException) -> ErrorInfo:
    """Map any exception to an ``ErrorInfo`` without leaking internals."""
    if isinstance(exc, FinIntelError):
        return ErrorInfo(exc.category, exc.code, exc.message, exc.retryable, exc.http_status)
    if isinstance(exc, TimeoutError):
        cat = ErrorCategory.TIMEOUT
        return ErrorInfo(cat, "timeout", "Operation timed out", True, _HTTP_STATUS[cat])
    if isinstance(exc, (ConnectionError,)):
        cat = ErrorCategory.UPSTREAM_UNAVAILABLE
        return ErrorInfo(cat, "connection_error", "Upstream connection failed", True, _HTTP_STATUS[cat])
    if isinstance(exc, (ValueError, TypeError)):
        cat = ErrorCategory.VALIDATION
        return ErrorInfo(cat, "invalid_input", str(exc)[:300], False, _HTTP_STATUS[cat])
    cat = ErrorCategory.INTERNAL
    return ErrorInfo(cat, "internal_error", "Internal error", False, _HTTP_STATUS[cat])
