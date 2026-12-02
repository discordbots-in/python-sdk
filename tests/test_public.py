from __future__ import annotations

import httpx

from discordbots import AsyncPublicDirectoryClient, PublicDirectoryClient


def test_public_directory_sync() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/bots":
            assert request.url.params["search"] == "music"
            assert request.url.params["certified"] == "true"
            return httpx.Response(
                200,
                json={
                    "bots": [
                        {
                            "id": "b1",
                            "clientId": "111111111111111111",
                            "name": "MusicBot",
                            "serverCount": 500,
                        }
                    ],
                    "total": 1,
                    "page": 1,
                    "limit": 10,
                    "totalPages": 1,
                },
            )
        if request.url.path == "/api/bots/111111111111111111":
            return httpx.Response(
                200,
                json={
                    "bot": {
                        "id": "b1",
                        "clientId": "111111111111111111",
                        "name": "MusicBot",
                        "serverCount": 500,
                    }
                },
            )
        if request.url.path == "/api/servers":
            return httpx.Response(
                200,
                json=[{"id": "s1", "guildId": "222222222222222222", "name": "Chill"}],
            )
        if request.url.path == "/api/categories":
            return httpx.Response(
                200,
                json={"categories": [{"id": "c1", "name": "Music", "slug": "music"}]},
            )
        return httpx.Response(404)

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    with PublicDirectoryClient(http_client=http_client) as directory:
        bots = directory.get_bots(search="music", certified=True)
        assert bots.total == 1
        assert bots.items[0].name == "MusicBot"

        bot = directory.get_bot("111111111111111111")
        assert bot.server_count == 500

        servers = directory.get_servers()
        assert len(servers.items) == 1
        assert servers.items[0].guild_id == "222222222222222222"

        categories = directory.get_categories()
        assert categories[0].slug == "music"


async def test_public_directory_async() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"server": {"id": "s1", "guildId": "222222222222222222", "name": "Chill"}},
        )

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with AsyncPublicDirectoryClient(http_client=http_client) as directory:
        server = await directory.get_server("222222222222222222")
        assert server.name == "Chill"
