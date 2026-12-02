from __future__ import annotations

from typing import Any

from .handler import WebhookHandler, resolve_webhook_handler


def create_flask_view(
    handler_or_secret: WebhookHandler | str,
    **kwargs: Any,
) -> Any:
    """Create a Flask route view function for DiscordBots.in webhooks."""
    try:
        from flask import jsonify, request
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "Flask is required for discordbots.webhooks.flask. "
            "Install it with `pip install discordbots-sdk[flask]`."
        ) from exc

    handler = resolve_webhook_handler(handler_or_secret, **kwargs)

    def discordbots_webhook() -> tuple[Any, int]:
        raw_body = request.get_data(as_text=False)
        result = handler.handle_raw_sync(raw_body, request.headers)
        return jsonify(result.body), result.status

    return discordbots_webhook
