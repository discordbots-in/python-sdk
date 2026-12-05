from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx

from .errors import DiscordBotsApiError, DiscordBotsError, RateLimitError
from .types import AuthHeaderType, RateLimitInfo

DEFAULT_API_BASE_URL = "https://api.discordbots.in/api/v1"
DEFAULT_MONITOR_BASE_URL = "https://bot-monitor.discordbots.in/api/v1"
DEFAULT_TIMEOUT_S = 10.0
SDK_VERSION = "1.0.8"


def parse_rate_limit_headers(headers: httpx.Headers | Mapping[str, str]) -> RateLimitInfo | None:
    """Parse standard rate limit headers into a RateLimitInfo instance."""
    limit_raw = headers.get("x-ratelimit-limit")
    remaining_raw = headers.get("x-ratelimit-remaining")
    reset_raw = headers.get("x-ratelimit-reset")
    retry_after_raw = headers.get("retry-after")

    if not any([limit_raw, remaining_raw, reset_raw, retry_after_raw]):
        return None

    def _to_int(val: str | None) -> int | None:
        if not val:
            return None
        try:
            return int(float(val))
        except ValueError:
            return None

    return RateLimitInfo(
        limit=_to_int(limit_raw),
        remaining=_to_int(remaining_raw),
        reset=_to_int(reset_raw),
        retry_after=_to_int(retry_after_raw),
    )


def _extract_error_message(body: Any, status: int, reason_phrase: str) -> str:
    if isinstance(body, Mapping):
        for key in ("message", "error", "detail"):
            val = body.get(key)
            if isinstance(val, str) and val.strip():
                return val
    if isinstance(body, str) and body.strip():
        return body.strip()
    return f"HTTP {status}{f' {reason_phrase}' if reason_phrase else ''}"


def _is_api_envelope(value: Any) -> bool:
    return (
        isinstance(value, Mapping)
        and "success" in value
        and isinstance(value["success"], bool)
        and "data" in value
    )


def _process_response(response: httpx.Response, path: str) -> Any:
    rate_limit = parse_rate_limit_headers(response.headers)
    raw_text = response.text
    parsed: Any = None

    if raw_text:
        try:
            parsed = response.json()
        except ValueError:
            parsed = raw_text

    if not response.is_success:
        message = _extract_error_message(parsed, response.status_code, response.reason_phrase)
        if response.status_code == 429:
            raise RateLimitError(message, path=path, body=parsed, rate_limit=rate_limit)
        raise DiscordBotsApiError(
            message,
            status=response.status_code,
            path=path,
            body=parsed,
            rate_limit=rate_limit,
        )

    if _is_api_envelope(parsed):
        if not parsed["success"]:
            msg = parsed.get("message") or "API request returned success: false"
            raise DiscordBotsApiError(
                str(msg),
                status=response.status_code,
                path=path,
                body=parsed,
                rate_limit=rate_limit,
                code="API_FAILURE",
            )
        return parsed["data"]

    return parsed


class _BaseHttpClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        auth_header: AuthHeaderType = "bearer",
        timeout: float = DEFAULT_TIMEOUT_S,
        user_agent: str | None = None,
    ) -> None:
        self.base_url = (base_url or DEFAULT_API_BASE_URL).rstrip("/")
        self._api_key = api_key
        self._auth_header: AuthHeaderType = auth_header
        self._timeout = timeout
        self._user_agent = (
            f"discordbots-sdk/{SDK_VERSION} ({user_agent})"
            if user_agent
            else f"discordbots-sdk/{SDK_VERSION}"
        )

    def build_url(
        self,
        path: str,
        query: Mapping[str, str | int | bool | None] | None = None,
    ) -> str:
        normalized_path = path if path.startswith("/") else f"/{path}"
        url = httpx.URL(f"{self.base_url}{normalized_path}")
        if query:
            params: dict[str, str] = {}
            for key, value in query.items():
                if value is not None:
                    if isinstance(value, bool):
                        params[key] = "true" if value else "false"
                    else:
                        params[key] = str(value)
            if params:
                url = url.copy_merge_params(params)
        return str(url)

    def _prepare_headers(
        self,
        *,
        require_auth: bool,
        has_body: bool,
        extra_headers: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        if require_auth and not self._api_key:
            raise DiscordBotsError(
                "An API key is required for this endpoint.",
                "MISSING_API_KEY",
            )

        headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": self._user_agent,
        }
        if extra_headers:
            headers.update(extra_headers)

        if self._api_key:
            if self._auth_header == "x-api-key":
                headers["x-api-key"] = self._api_key
            else:
                headers["Authorization"] = f"Bearer {self._api_key}"

        if has_body:
            headers.setdefault("Content-Type", "application/json")

        return headers


class HttpClient(_BaseHttpClient):
    """Synchronous HTTP client for DiscordBots.in APIs."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        auth_header: AuthHeaderType = "bearer",
        timeout: float = DEFAULT_TIMEOUT_S,
        user_agent: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        super().__init__(
            base_url=base_url,
            api_key=api_key,
            auth_header=auth_header,
            timeout=timeout,
            user_agent=user_agent,
        )
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        query: Mapping[str, str | int | bool | None] | None = None,
        require_auth: bool = False,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        url = self.build_url(path, query)
        req_headers = self._prepare_headers(
            require_auth=require_auth,
            has_body=body is not None,
            extra_headers=headers,
        )
        req_timeout = timeout if timeout is not None else self._timeout

        try:
            response = self._client.request(
                method,
                url,
                headers=req_headers,
                json=body,
                timeout=req_timeout,
            )
        except httpx.TimeoutException as exc:
            raise DiscordBotsError(
                f"Request to {path} timed out after {req_timeout}s",
                "REQUEST_TIMEOUT",
            ) from exc
        except httpx.RequestError as exc:
            raise DiscordBotsError(
                f"Network request to {path} failed: {exc}",
                "NETWORK_ERROR",
            ) from exc

        return _process_response(response, path)

    def get(
        self,
        path: str,
        *,
        query: Mapping[str, str | int | bool | None] | None = None,
        require_auth: bool = False,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        return self.request(
            "GET",
            path,
            query=query,
            require_auth=require_auth,
            timeout=timeout,
            headers=headers,
        )

    def post(
        self,
        path: str,
        body: Any = None,
        *,
        require_auth: bool = False,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        return self.request(
            "POST",
            path,
            body=body,
            require_auth=require_auth,
            timeout=timeout,
            headers=headers,
        )

    def put(
        self,
        path: str,
        body: Any = None,
        *,
        require_auth: bool = False,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        return self.request(
            "PUT",
            path,
            body=body,
            require_auth=require_auth,
            timeout=timeout,
            headers=headers,
        )


class AsyncHttpClient(_BaseHttpClient):
    """Asynchronous HTTP client for DiscordBots.in APIs."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        auth_header: AuthHeaderType = "bearer",
        timeout: float = DEFAULT_TIMEOUT_S,
        user_agent: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(
            base_url=base_url,
            api_key=api_key,
            auth_header=auth_header,
            timeout=timeout,
            user_agent=user_agent,
        )
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> AsyncHttpClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        query: Mapping[str, str | int | bool | None] | None = None,
        require_auth: bool = False,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        url = self.build_url(path, query)
        req_headers = self._prepare_headers(
            require_auth=require_auth,
            has_body=body is not None,
            extra_headers=headers,
        )
        req_timeout = timeout if timeout is not None else self._timeout

        try:
            response = await self._client.request(
                method,
                url,
                headers=req_headers,
                json=body,
                timeout=req_timeout,
            )
        except httpx.TimeoutException as exc:
            raise DiscordBotsError(
                f"Request to {path} timed out after {req_timeout}s",
                "REQUEST_TIMEOUT",
            ) from exc
        except httpx.RequestError as exc:
            raise DiscordBotsError(
                f"Network request to {path} failed: {exc}",
                "NETWORK_ERROR",
            ) from exc

        return _process_response(response, path)

    async def get(
        self,
        path: str,
        *,
        query: Mapping[str, str | int | bool | None] | None = None,
        require_auth: bool = False,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        return await self.request(
            "GET",
            path,
            query=query,
            require_auth=require_auth,
            timeout=timeout,
            headers=headers,
        )

    async def post(
        self,
        path: str,
        body: Any = None,
        *,
        require_auth: bool = False,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        return await self.request(
            "POST",
            path,
            body=body,
            require_auth=require_auth,
            timeout=timeout,
            headers=headers,
        )

    async def put(
        self,
        path: str,
        body: Any = None,
        *,
        require_auth: bool = False,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        return await self.request(
            "PUT",
            path,
            body=body,
            require_auth=require_auth,
            timeout=timeout,
            headers=headers,
        )
