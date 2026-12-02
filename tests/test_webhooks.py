from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import pytest

from discordbots import WebhookVerificationError
from discordbots.webhooks import (
    WebhookHandler,
    compute_hmac_sha256_hex,
    verify_webhook_signature,
)

SECRET = "super-secret-webhook-key"


def _bot_vote_payload() -> dict[str, object]:
    return {
        "event": "VOTE",
        "type": "BOT_VOTE",
        "botId": "bot-1",
        "bot": {
            "id": "bot-1",
            "clientId": "932627636079976489",
            "name": "TestBot",
            "votesCount": 10,
            "weeklyVotes": 4,
            "monthlyVotes": 8,
        },
        "user": {
            "id": "u-1",
            "discordId": "123456789012345678",
            "name": "Harsh",
            "avatar": "https://cdn.discordapp.com/avatars/1.png",
        },
        "vote": {
            "id": "v-1",
            "weight": 2,
            "cooldownExpiresAt": "2026-01-01T12:00:00Z",
        },
        "timestamp": "2026-01-01T00:00:00Z",
    }


def test_hmac_verification_and_authorization_fallback() -> None:
    raw = json.dumps(_bot_vote_payload())
    sig = compute_hmac_sha256_hex(SECRET, raw)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    ctx = verify_webhook_signature(
        raw,
        {
            "X-Webhook-Signature-256": f"sha256={sig}",
            "X-Webhook-Timestamp": now_iso,
            "X-Webhook-Event": "VOTE",
            "X-Webhook-Delivery": "deliv-1",
        },
        secret=SECRET,
    )
    assert ctx.verified_by == "hmac-sha256"
    assert ctx.delivery_id == "deliv-1"

    ctx_auth = verify_webhook_signature(
        raw,
        {"Authorization": SECRET},
        secret=SECRET,
    )
    assert ctx_auth.verified_by == "authorization"


def test_rejects_bad_signature_and_expired_timestamp() -> None:
    raw = json.dumps(_bot_vote_payload())
    sig = compute_hmac_sha256_hex(SECRET, raw)

    with pytest.raises(WebhookVerificationError) as exc_bad:
        verify_webhook_signature(
            raw,
            {"X-Webhook-Signature-256": "deadbeef"},
            secret=SECRET,
        )
    assert exc_bad.value.code == "INVALID_SIGNATURE"

    old_ts = datetime.fromtimestamp(time.time() - 600, tz=timezone.utc).isoformat()
    with pytest.raises(WebhookVerificationError) as exc_exp:
        verify_webhook_signature(
            raw,
            {"X-Webhook-Signature-256": sig, "X-Webhook-Timestamp": old_ts},
            secret=SECRET,
        )
    assert exc_exp.value.code == "TIMESTAMP_EXPIRED"


async def test_webhook_handler_dispatch_async_and_sync() -> None:
    events: list[str] = []
    handler = WebhookHandler(secret=SECRET)

    @handler.on("botVote")
    async def on_bot_vote(payload, ctx):
        events.append(f"botVote:{payload.user.discord_id}:{payload.vote.weight}")

    @handler.on("vote")
    def on_vote(payload, ctx):
        events.append(f"vote:{payload.event}")

    @handler.on("any")
    def on_any(payload, ctx):
        events.append(f"any:{payload.type}")

    raw = json.dumps(_bot_vote_payload())
    sig = compute_hmac_sha256_hex(SECRET, raw)
    result = await handler.handle_raw(raw, {"x-webhook-signature-256": sig})

    assert result.ok is True
    assert result.status == 200
    assert result.body == {"received": True}
    assert "any:BOT_VOTE" in events
    assert "vote:VOTE" in events
    assert "botVote:123456789012345678:2" in events


async def test_webhook_handler_asgi() -> None:
    handler = WebhookHandler(secret=SECRET)
    received_msg: list[str] = []

    @handler.on("test")
    async def on_test(payload, ctx):
        received_msg.append(payload.message)

    payload = {
        "event": "TEST",
        "type": "BOT_TEST",
        "target": {"id": "bot-1", "name": "TestBot", "type": "BOT"},
        "message": "hello from test",
        "timestamp": "2026-01-01T00:00:00Z",
    }
    raw = json.dumps(payload).encode("utf-8")
    sig = compute_hmac_sha256_hex(SECRET, raw)

    sent: list[dict[str, object]] = []

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(msg):
        sent.append(msg)

    scope = {
        "type": "http",
        "method": "POST",
        "headers": [(b"x-webhook-signature-256", sig.encode("ascii"))],
    }

    await handler.handle_asgi(scope, receive, send)
    assert sent[0]["status"] == 200
    assert json.loads(sent[1]["body"].decode("utf-8")) == {"received": True}
    assert received_msg == ["hello from test"]
