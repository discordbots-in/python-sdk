from __future__ import annotations

from typing import Any

from .handler import WebhookHandler, resolve_webhook_handler


def create_fastapi_handler(
    handler_or_secret: WebhookHandler | str,
    **kwargs: Any,
) -> Any:
    """Create a FastAPI / Starlette POST route handler for DiscordBots.in webhooks."""
    try:
        from fastapi import Request
        from fastapi.responses import JSONResponse
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "FastAPI is required for discordbots.webhooks.fastapi. "
            "Install it with `pip install discordbots-sdk[fastapi]`."
        ) from exc

    handler = resolve_webhook_handler(handler_or_secret, **kwargs)

    async def discordbots_webhook(request: Request) -> JSONResponse:
        raw_body = await request.body()
        result = await handler.handle_raw(raw_body, request.headers)
        return JSONResponse(content=result.body, status_code=result.status)

    return discordbots_webhook


def mount_fastapi_webhook(
    app: Any,
    path: str = "/webhook/discordbots",
    *,
    handler: WebhookHandler | None = None,
    secret: str | None = None,
    **kwargs: Any,
) -> WebhookHandler:
    """Register a DiscordBots.in webhook POST route directly on a FastAPI app."""
    if handler is None:
        if not secret:
            raise ValueError("Either `handler` or `secret` must be provided.")
        handler = WebhookHandler(secret, **kwargs)

    endpoint = create_fastapi_handler(handler)
    app.post(path)(endpoint)
    return handler
