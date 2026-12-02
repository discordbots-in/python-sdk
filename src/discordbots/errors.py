from __future__ import annotations

from typing import Any

from .types import RateLimitInfo


class DiscordBotsError(Exception):
    """Base exception for all DiscordBots.in SDK errors."""

    def __init__(self, message: str, code: str = "DISCORDBOTS_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class DiscordBotsApiError(DiscordBotsError):
    """Raised when the DiscordBots.in API returns a non-success response."""

    def __init__(
        self,
        message: str,
        *,
        status: int,
        path: str,
        body: Any = None,
        rate_limit: RateLimitInfo | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message, code or f"HTTP_{status}")
        self.status = status
        self.path = path
        self.body = body
        self.rate_limit = rate_limit


class RateLimitError(DiscordBotsApiError):
    """Raised when the API responds with HTTP 429 Too Many Requests."""

    def __init__(
        self,
        message: str,
        *,
        path: str,
        body: Any = None,
        rate_limit: RateLimitInfo | None = None,
    ) -> None:
        super().__init__(
            message,
            status=429,
            path=path,
            body=body,
            rate_limit=rate_limit,
            code="RATE_LIMITED",
        )
        self.retry_after: int = (
            rate_limit.retry_after if rate_limit and rate_limit.retry_after is not None else 60
        )
        self.limit: int | None = rate_limit.limit if rate_limit else None


class WebhookVerificationError(DiscordBotsError):
    """Raised when incoming webhook signature, timestamp, or payload verification fails."""

    def __init__(
        self,
        message: str,
        status: int = 401,
        code: str = "WEBHOOK_VERIFICATION_FAILED",
    ) -> None:
        super().__init__(message, code)
        self.status = status
