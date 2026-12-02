from __future__ import annotations

import json
from dataclasses import dataclass

import httpx

from discordbots import (
    AsyncDiscordBots,
    extract_dpy_commands,
    extract_dpy_stats,
    is_discord_py_client,
)


@dataclass
class _FakeUser:
    id: int


@dataclass
class _FakeCmd:
    name: str
    description: str


class _FakeTree:
    def __init__(self, cmds: list[_FakeCmd]) -> None:
        self._cmds = cmds

    def get_commands(self) -> list[_FakeCmd]:
        return self._cmds


class _FakeDpyClient:
    def __init__(self, guild_count: int, shard_count: int | None = None) -> None:
        self.user = _FakeUser(id=932627636079976489)
        self.guilds = [object() for _ in range(guild_count)]
        self.shard_count = shard_count
        self.tree = _FakeTree([_FakeCmd(name="ping", description="Check latency")])

    def is_ready(self) -> bool:
        return True


def test_extract_dpy_stats_and_commands() -> None:
    fake = _FakeDpyClient(guild_count=125, shard_count=3)
    assert is_discord_py_client(fake) is True
    assert is_discord_py_client({"guilds": []}) is False

    stats = extract_dpy_stats(fake)
    assert stats.server_count == 125
    assert stats.shard_count == 3

    cmds = extract_dpy_commands(fake)
    assert len(cmds) == 1
    assert cmds[0].name == "ping"
    assert cmds[0].description == "Check latency"


async def test_async_client_auto_post_and_sync_with_dpy_client() -> None:
    posted: list[dict[str, int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if request.url.path.endswith("/stats"):
            posted.append(body)
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "botId": "b1",
                        "clientId": "932627636079976489",
                        "name": "FakeBot",
                        "serverCount": body["serverCount"],
                        "shardCount": body.get("shardCount", 1),
                        "updatedAt": "2026-01-01T00:00:00Z",
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "botId": "b1",
                    "clientId": "932627636079976489",
                    "count": len(body),
                    "updatedAt": "2026-01-01T00:00:00Z",
                    "commands": body,
                },
            },
        )

    fake = _FakeDpyClient(guild_count=50, shard_count=2)
    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with AsyncDiscordBots("secret-key", client=fake, http_client=async_client) as sdk:
        res = await sdk.post_stats()
        assert res.server_count == 50
        assert res.shard_count == 2

        sync_res = await sdk.sync_commands(fake)
        assert sync_res.count == 1
        assert sync_res.commands[0].name == "ping"

        poster = sdk.auto_post(post_on_start=False)
        assert poster.is_running is True
        await poster.post_now()
        poster.stop()
        assert poster.is_running is False
        assert len(posted) == 2
