from __future__ import annotations

import hashlib
import hmac
import inspect
import json
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timezone
from typing import Any

from ..errors import WebhookVerificationError
from ..types import (
    BotVoteWebhookPayload,
    DiscordBotsWebhookPayload,
    ServerVoteWebhookPayload,
    TestWebhookPayload,
    WebhookDeliveryContext,
    WebhookErrorListener,
    WebhookEventKey,
    WebhookHandleResult,
    WebhookListener,
)

DEFAULT_MAX_TIMESTAMP_AGE_S = 5 * 60.0  # 5 minutes


def get_header(headers: Mapping[str, Any], name: str) -> str | None:
    """Case-insensitive header lookup."""
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            if isinstance(value, (list, tuple)):
                return str(value[0]) if value else None
            return str(value) if value is not None else None
    return None


def _to_bytes(raw_body: str | bytes | bytearray) -> bytes:
    if isinstance(raw_body, str):
        return raw_body.encode("utf-8")
    if isinstance(raw_body, bytearray):
        return bytes(raw_body)
    return raw_body


def compute_hmac_sha256_hex(secret: str, raw_body: str | bytes | bytearray) -> str:
    """Compute lowercase hex HMAC-SHA256 digest over the raw request body."""
    return hmac.new(
        secret.encode("utf-8"),
        _to_bytes(raw_body),
        hashlib.sha256,
    ).hexdigest()


def timing_safe_equal(a: str, b: str) -> bool:
    """Constant-time string comparison."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _parse_timestamp_seconds(timestamp: str) -> float | None:
    stripped = timestamp.strip()
    if not stripped:
        return None
    # Support numeric epoch seconds or milliseconds
    try:
        numeric = float(stripped)
        if numeric > 1e12:  # milliseconds
            return numeric / 1000.0
        return numeric
    except ValueError:
        pass

    # ISO-8601 (handle trailing Z for Python < 3.11)
    iso = stripped[:-1] + "+00:00" if stripped.endswith("Z") else stripped
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def verify_webhook_timestamp(
    timestamp: str | None,
    *,
    max_age_seconds: float | None = DEFAULT_MAX_TIMESTAMP_AGE_S,
    require_timestamp: bool = False,
    now_seconds: float | None = None,
) -> None:
    """Validate X-Webhook-Timestamp against replay window."""
    if max_age_seconds is None or max_age_seconds <= 0:
        return

    if not timestamp:
        if require_timestamp:
            raise WebhookVerificationError(
                "Missing X-Webhook-Timestamp header.",
                400,
                "MISSING_TIMESTAMP",
            )
        return

    sent_time = _parse_timestamp_seconds(timestamp)
    now = now_seconds if now_seconds is not None else time.time()
    if sent_time is None or abs(now - sent_time) > max_age_seconds:
        raise WebhookVerificationError(
            "Webhook timestamp expired or invalid.",
            400,
            "TIMESTAMP_EXPIRED",
        )


def verify_webhook_signature(
    raw_body: str | bytes | bytearray,
    headers: Mapping[str, Any],
    *,
    secret: str,
    max_timestamp_age_seconds: float | None = DEFAULT_MAX_TIMESTAMP_AGE_S,
    require_timestamp: bool = False,
    allow_authorization_fallback: bool = True,
    now_seconds: float | None = None,
) -> WebhookDeliveryContext:
    """Verify incoming webhook HMAC-SHA256 signature (or Authorization fallback)."""
    if not secret:
        raise WebhookVerificationError(
            "Webhook secret is required for verification.",
            500,
            "MISSING_SECRET",
        )

    signature = get_header(headers, "x-webhook-signature-256")
    timestamp = get_header(headers, "x-webhook-timestamp")
    auth_header = get_header(headers, "authorization")
    event_header = get_header(headers, "x-webhook-event")
    delivery_id = get_header(headers, "x-webhook-delivery")

    verify_webhook_timestamp(
        timestamp,
        max_age_seconds=max_timestamp_age_seconds,
        require_timestamp=require_timestamp,
        now_seconds=now_seconds,
    )

    if signature:
        normalized_sig = signature.strip()
        if normalized_sig.lower().startswith("sha256="):
            normalized_sig = normalized_sig[7:]
        normalized_sig = normalized_sig.lower()
        expected_sig = compute_hmac_sha256_hex(secret, raw_body)

        if not timing_safe_equal(normalized_sig, expected_sig):
            raise WebhookVerificationError(
                "Invalid webhook signature.",
                401,
                "INVALID_SIGNATURE",
            )

        return WebhookDeliveryContext(
            verified_by="hmac-sha256",
            event_header=event_header,
            delivery_id=delivery_id,
            timestamp=timestamp,
            signature=normalized_sig,
        )

    if allow_authorization_fallback and auth_header:
        if not timing_safe_equal(auth_header, secret):
            raise WebhookVerificationError(
                "Invalid authorization token.",
                401,
                "INVALID_AUTHORIZATION",
            )

        return WebhookDeliveryContext(
            verified_by="authorization",
            event_header=event_header,
            delivery_id=delivery_id,
            timestamp=timestamp,
        )

    raise WebhookVerificationError(
        "Missing webhook signature and authorization headers.",
        401,
        "MISSING_SIGNATURE",
    )


def _parse_payload(data: Any) -> DiscordBotsWebhookPayload:
    if not isinstance(data, Mapping) or "event" not in data:
        raise WebhookVerificationError(
            "Malformed webhook payload: missing `event` field.",
            400,
            "INVALID_PAYLOAD",
        )

    event = data.get("event")
    payload_type = data.get("type")

    if event == "VOTE":
        if payload_type == "SERVER_VOTE":
            return ServerVoteWebhookPayload.from_dict(data)
        return BotVoteWebhookPayload.from_dict(data)

    if event == "TEST":
        return TestWebhookPayload.from_dict(data)

    raise WebhookVerificationError(
        f"Unsupported webhook event: {event!r}",
        400,
        "INVALID_PAYLOAD",
    )


class WebhookHandler:
    """Verifies and dispatches DiscordBots.in webhooks (sync & async)."""

    def __init__(
        self,
        secret: str,
        *,
        max_timestamp_age_seconds: float | None = DEFAULT_MAX_TIMESTAMP_AGE_S,
        require_timestamp: bool = False,
        allow_authorization_fallback: bool = True,
        on_vote: WebhookListener[Any] | None = None,
        on_bot_vote: WebhookListener[BotVoteWebhookPayload] | None = None,
        on_server_vote: WebhookListener[ServerVoteWebhookPayload] | None = None,
        on_test: WebhookListener[TestWebhookPayload] | None = None,
        on_error: WebhookErrorListener | None = None,
    ) -> None:
        if not secret:
            raise WebhookVerificationError(
                "WebhookHandler requires a `secret`.",
                500,
                "MISSING_SECRET",
            )
        self.secret = secret
        self.max_timestamp_age_seconds = max_timestamp_age_seconds
        self.require_timestamp = require_timestamp
        self.allow_authorization_fallback = allow_authorization_fallback
        self.on_error = on_error

        self._listeners: dict[WebhookEventKey, list[WebhookListener[Any]]] = {
            "vote": [],
            "botVote": [],
            "serverVote": [],
            "test": [],
            "any": [],
        }

        if on_vote is not None:
            self.on("vote", on_vote)
        if on_bot_vote is not None:
            self.on("botVote", on_bot_vote)
        if on_server_vote is not None:
            self.on("serverVote", on_server_vote)
        if on_test is not None:
            self.on("test", on_test)

    def on(
        self,
        event: WebhookEventKey,
        listener: WebhookListener[Any] | None = None,
    ) -> Any:
        """Register a listener for a webhook event. Can also be used as a decorator."""
        if listener is None:
            def decorator(fn: WebhookListener[Any]) -> WebhookListener[Any]:
                self.on(event, fn)
                return fn

            return decorator

        if listener not in self._listeners[event]:
            self._listeners[event].append(listener)
        return self

    def off(self, event: WebhookEventKey, listener: WebhookListener[Any]) -> WebhookHandler:
        """Remove a previously registered listener."""
        if listener in self._listeners[event]:
            self._listeners[event].remove(listener)
        return self

    def verify_and_parse(
        self,
        raw_body: str | bytes | bytearray,
        headers: Mapping[str, Any],
    ) -> tuple[DiscordBotsWebhookPayload, WebhookDeliveryContext]:
        context = verify_webhook_signature(
            raw_body,
            headers,
            secret=self.secret,
            max_timestamp_age_seconds=self.max_timestamp_age_seconds,
            require_timestamp=self.require_timestamp,
            allow_authorization_fallback=self.allow_authorization_fallback,
        )

        body_text = _to_bytes(raw_body).decode("utf-8")
        try:
            raw_json = json.loads(body_text)
        except ValueError as exc:
            raise WebhookVerificationError(
                "Invalid JSON webhook payload.",
                400,
                "INVALID_PAYLOAD",
            ) from exc

        payload = _parse_payload(raw_json)
        return payload, context

    def _collect_listeners(
        self, payload: DiscordBotsWebhookPayload
    ) -> list[WebhookListener[Any]]:
        targets: list[WebhookListener[Any]] = list(self._listeners["any"])
        if isinstance(payload, (BotVoteWebhookPayload, ServerVoteWebhookPayload)):
            targets.extend(self._listeners["vote"])
            if isinstance(payload, BotVoteWebhookPayload):
                targets.extend(self._listeners["botVote"])
            else:
                targets.extend(self._listeners["serverVote"])
        elif isinstance(payload, TestWebhookPayload):
            targets.extend(self._listeners["test"])
        return targets

    async def dispatch(
        self,
        payload: DiscordBotsWebhookPayload,
        context: WebhookDeliveryContext,
    ) -> None:
        for listener in self._collect_listeners(payload):
            res = listener(payload, context)
            if inspect.isawaitable(res):
                await res

    def dispatch_sync(
        self,
        payload: DiscordBotsWebhookPayload,
        context: WebhookDeliveryContext,
    ) -> None:
        for listener in self._collect_listeners(payload):
            res = listener(payload, context)
            if inspect.isawaitable(res):
                raise RuntimeError(
                    "Async webhook listener cannot be executed in synchronous mode. "
                    "Use `await handler.handle_raw(...)` instead."
                )

    async def handle_raw(
        self,
        raw_body: str | bytes | bytearray,
        headers: Mapping[str, Any],
    ) -> WebhookHandleResult:
        try:
            payload, context = self.verify_and_parse(raw_body, headers)
        except WebhookVerificationError as err:
            return WebhookHandleResult(
                ok=False,
                status=err.status,
                body={"ok": False, "error": err.message, "code": err.code},
            )
        except Exception:  # noqa: BLE001
            return WebhookHandleResult(
                ok=False,
                status=400,
                body={"ok": False, "error": "Webhook verification failed."},
            )

        try:
            await self.dispatch(payload, context)
        except Exception as err:  # noqa: BLE001
            if self.on_error is not None:
                err_res = self.on_error(err, payload)
                if inspect.isawaitable(err_res):
                    await err_res
            return WebhookHandleResult(
                ok=False,
                status=500,
                body={"ok": False, "error": str(err) or "Webhook listener error."},
                payload=payload,
                context=context,
            )

        return WebhookHandleResult(
            ok=True,
            status=200,
            body={"received": True},
            payload=payload,
            context=context,
        )

    def handle_raw_sync(
        self,
        raw_body: str | bytes | bytearray,
        headers: Mapping[str, Any],
    ) -> WebhookHandleResult:
        try:
            payload, context = self.verify_and_parse(raw_body, headers)
        except WebhookVerificationError as err:
            return WebhookHandleResult(
                ok=False,
                status=err.status,
                body={"ok": False, "error": err.message, "code": err.code},
            )
        except Exception:  # noqa: BLE001
            return WebhookHandleResult(
                ok=False,
                status=400,
                body={"ok": False, "error": "Webhook verification failed."},
            )

        try:
            self.dispatch_sync(payload, context)
        except Exception as err:  # noqa: BLE001
            if self.on_error is not None:
                err_res = self.on_error(err, payload)
                if inspect.isawaitable(err_res):
                    pass
            return WebhookHandleResult(
                ok=False,
                status=500,
                body={"ok": False, "error": str(err) or "Webhook listener error."},
                payload=payload,
                context=context,
            )

        return WebhookHandleResult(
            ok=True,
            status=200,
            body={"received": True},
            payload=payload,
            context=context,
        )

    async def handle_asgi(
        self,
        scope: Mapping[str, Any],
        receive: Callable[[], Awaitable[Mapping[str, Any]]],
        send: Callable[[Mapping[str, Any]], Awaitable[None]],
    ) -> None:
        """Handle a raw ASGI HTTP request (compatible with Uvicorn, Hypercorn, Starlette)."""
        if scope.get("type") != "http":
            return

        method = str(scope.get("method", "GET")).upper()
        if method != "POST":
            body_bytes = json.dumps({"ok": False, "error": "Method Not Allowed"}).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 405,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"allow", b"POST"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body_bytes})
            return

        chunks: list[bytes] = []
        more_body = True
        while more_body:
            message = await receive()
            chunks.append(message.get("body", b""))
            more_body = bool(message.get("more_body", False))

        raw_headers = scope.get("headers") or []
        headers: dict[str, str] = {
            k.decode("latin-1"): v.decode("latin-1") for k, v in raw_headers
        }

        result = await self.handle_raw(b"".join(chunks), headers)
        resp_bytes = json.dumps(result.body).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": result.status,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": resp_bytes})


def create_webhook_handler(secret: str, **kwargs: Any) -> WebhookHandler:
    return WebhookHandler(secret, **kwargs)


def resolve_webhook_handler(
    handler_or_secret: WebhookHandler | str,
    **kwargs: Any,
) -> WebhookHandler:
    if isinstance(handler_or_secret, WebhookHandler):
        return handler_or_secret
    return WebhookHandler(handler_or_secret, **kwargs)
