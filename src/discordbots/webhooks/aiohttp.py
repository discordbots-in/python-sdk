from __future__ import annotations

from typing import Any

from .handler import WebhookHandler, resolve_webhook_handler


def create_aiohttp_handler(
    handler_or_secret: WebhookHandler | str,
    **kwargs: Any,
) -> Any:
    """Create an aiohttp.web route handler for DiscordBots.in webhooks."""
    try:
        from aiohttp import web
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "aiohttp is required for discordbots.webhooks.aiohttp. "
            "Install it with `pip install discordbots-sdk[aiohttp]`."
        ) from exc

    handler = resolve_webhook_handler(handler_or_secret, **kwargs)

    async def discordbots_webhook(request: web.Request) -> web.Response:
        raw_body = await request.read()
        result = await handler.handle_raw(raw_body, request.headers)
        return web.json_response(result.body, status=result.status)

    return discordbots_webhook
