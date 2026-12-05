from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from discordbots import (
    AsyncDiscordBots,
    BotCommand,
    DiscordBots,
    DiscordBotsApiError,
    DiscordBotsError,
    RateLimitError,
)


def _mock_transport(
    handler: Any,
) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def test_requires_api_key() -> None:
    with pytest.raises(DiscordBotsError) as exc_info:
        DiscordBots("")
    assert exc_info.value.code == "MISSING_API_KEY"


def test_sync_get_bot_and_auth_headers() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "bot": {
                        "id": "bot-1",
                        "clientId": "932627636079976489",
                        "name": "TestBot",
                        "avatar": None,
                        "avatarUrl": None,
                        "prefix": "!",
                        "shortDesc": "A test bot",
                        "serverCount": 42,
                        "shardCount": 1,
                        "isApproved": True,
                        "isCertified": False,
                        "isFeatured": False,
                        "owner": {
                            "id": "u-1",
                            "name": "Harsh",
                            "discordId": "123456789012345678",
                            "avatar": None,
                        },
                        "categories": [{"id": "c-1", "name": "Music", "slug": "music"}],
                    },
                    "votes": {"total": 100, "weekly": 10, "monthly": 40, "today": 2},
                    "commands": [{"name": "ping", "description": "Pong!"}],
                },
            },
        )

    client = httpx.Client(transport=_mock_transport(handler))
    with DiscordBots("secret-key", bot_id="932627636079976489", http_client=client) as sdk:
        profile = sdk.get_bot()

    assert len(seen) == 1
    assert seen[0].headers["Authorization"] == "Bearer secret-key"
    assert seen[0].url.path == "/api/v1/bots/932627636079976489"
    assert profile.bot.name == "TestBot"
    assert profile.bot.server_count == 42
    assert profile.votes.total == 100
    assert profile.commands[0].name == "ping"


def test_x_api_key_header_and_post_stats() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "botId": "bot-1",
                    "clientId": "932627636079976489",
                    "name": "TestBot",
                    "serverCount": body["serverCount"],
                    "shardCount": body.get("shardCount", 1),
                    "updatedAt": "2026-01-01T00:00:00Z",
                },
            },
        )

    client = httpx.Client(transport=_mock_transport(handler))
    with DiscordBots("secret-key", auth_header="x-api-key", http_client=client) as sdk:
        result = sdk.post_stats(1520, shard_count=2)

    assert seen[0].headers["x-api-key"] == "secret-key"
    assert seen[0].url.path == "/api/v1/bots/stats"
    assert result.server_count == 1520
    assert result.shard_count == 2


def test_post_stats_validation() -> None:
    sdk = DiscordBots("secret-key")
    with pytest.raises(DiscordBotsError) as exc_info:
        sdk.post_stats(-5)
    assert exc_info.value.code == "INVALID_STATS"
    sdk.close()


def test_check_vote_and_snowflake_validation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "discordId": "123456789012345678",
                    "userId": "u-1",
                    "username": "harsh",
                    "hasVoted": True,
                    "voted": 1,
                    "canVote": False,
                    "lastVoteAt": "2026-01-01T00:00:00Z",
                    "voteWeight": 2,
                    "expiresAt": "2026-01-01T12:00:00Z",
                    "remainingMs": 3600000,
                    "userTotalVotes": 5,
                },
            },
        )

    client = httpx.Client(transport=_mock_transport(handler))
    with DiscordBots("secret-key", http_client=client) as sdk:
        with pytest.raises(DiscordBotsError) as exc_info:
            sdk.check_vote("not-a-snowflake")
        assert exc_info.value.code == "INVALID_DISCORD_ID"

        assert sdk.has_voted("123456789012345678") is True
        res = sdk.check_vote("123456789012345678")
        assert res.vote_weight == 2
        assert res.voted == 1


def test_rate_limit_and_api_errors() -> None:
    def rate_limit_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"Retry-After": "45", "X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "0"},
            json={"message": "Too many requests"},
        )

    client = httpx.Client(transport=_mock_transport(rate_limit_handler))
    with DiscordBots("secret-key", http_client=client) as sdk:
        with pytest.raises(RateLimitError) as exc_info:
            sdk.get_bot()
        assert exc_info.value.retry_after == 45
        assert exc_info.value.limit == 60
        assert exc_info.value.status == 429

    def api_error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Bot not found"})

    client2 = httpx.Client(transport=_mock_transport(api_error_handler))
    with DiscordBots("secret-key", http_client=client2) as sdk2:
        with pytest.raises(DiscordBotsApiError) as exc_info2:
            sdk2.get_bot("932627636079976489")
        assert exc_info2.value.status == 404
        assert exc_info2.value.message == "Bot not found"


async def test_async_sync_commands() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        cmds = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "botId": "bot-1",
                    "clientId": "932627636079976489",
                    "count": len(cmds),
                    "updatedAt": "2026-01-01T00:00:00Z",
                    "commands": cmds,
                },
            },
        )

    async_client = httpx.AsyncClient(transport=_mock_transport(handler))
    async with AsyncDiscordBots("secret-key", http_client=async_client) as sdk:
        res = await sdk.sync_commands(
            [
                BotCommand(name="play", description="Play music", category="Music", usage="/play"),
                {"name": "skip", "description": "Skip track"},
            ]
        )

    assert seen[0].method == "PUT"
    assert seen[0].url.path == "/api/v1/bots/commands"
    assert res.count == 2
    assert res.commands[0].category == "Music"
    assert res.commands[1].name == "skip"


def test_sync_heartbeat() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"discordbotId": "123456789012345678", "status": "online"},
        )

    monitor_client = httpx.Client(transport=_mock_transport(handler))
    with DiscordBots("secret-key", monitor_http_client=monitor_client) as sdk:
        res = sdk.heartbeat()
        assert res.discordbot_id == "123456789012345678"
        assert res.status == "online"

        handle = sdk.start_heartbeat(send_on_start=False)
        assert handle.is_running is True
        beat_res = handle.beat_now()
        assert beat_res.status == "online"
        handle.stop()
        assert handle.is_running is False

    assert len(seen) == 2
    assert seen[0].method == "POST"
    assert str(seen[0].url) == "https://bot-monitor.discordbots.in/api/v1/heartbeat"
    assert seen[0].headers["Authorization"] == "Bearer secret-key"


async def test_async_heartbeat() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"discordbotId": "123456789012345678", "status": "online"},
        )

    monitor_client = httpx.AsyncClient(transport=_mock_transport(handler))
    async with AsyncDiscordBots(
        "secret-key", auth_header="x-api-key", monitor_http_client=monitor_client
    ) as sdk:
        res = await sdk.heartbeat()
        assert res.discordbot_id == "123456789012345678"
        assert res.status == "online"

        handle = sdk.start_heartbeat(send_on_start=False)
        assert handle.is_running is True
        beat_res = await handle.beat_now()
        assert beat_res.status == "online"
        handle.stop()
        assert handle.is_running is False

    assert seen[0].headers["x-api-key"] == "secret-key"
