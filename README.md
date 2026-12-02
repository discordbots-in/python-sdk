# discordbots-sdk

Official Python SDK for [DiscordBots.in](https://discordbots.in) — Bot API (sync & async), Public Directory, `discord.py` integration, and Webhook verification.

## Installation

```bash
pip install discordbots-sdk
```

With optional integrations:

```bash
pip install "discordbots-sdk[discord]"   # discord.py integration
pip install "discordbots-sdk[fastapi]"   # FastAPI webhook handler
pip install "discordbots-sdk[flask]"     # Flask webhook view
pip install "discordbots-sdk[aiohttp]"   # aiohttp webhook handler
```

Requires **Python 3.9+**.

## Modules

| Import | Purpose |
| --- | --- |
| `discordbots` | `DiscordBots`, `AsyncDiscordBots`, `PublicDirectoryClient`, `AsyncPublicDirectoryClient`, errors, and types |
| `discordbots.webhooks` | Standalone `WebhookHandler` (sync, async, and raw ASGI) |
| `discordbots.webhooks.fastapi` | FastAPI / Starlette webhook handler and router helper |
| `discordbots.webhooks.flask` | Flask webhook view |
| `discordbots.webhooks.aiohttp` | `aiohttp.web` webhook handler |

---

## Bot API

### Asynchronous (`AsyncDiscordBots`)

```python
import asyncio
import os
from discordbots import AsyncDiscordBots, BotCommand

async def main() -> None:
    async with AsyncDiscordBots(api_key=os.environ["DISCORDBOTS_API_KEY"]) as sdk:
        # Get bot profile, vote totals, and registered commands
        profile = await sdk.get_bot()
        print(profile.bot.name, profile.votes.total)

        # Update server and shard count
        await sdk.post_stats(server_count=1520, shard_count=2)

        # Sync slash commands to your public listing
        await sdk.sync_commands([
            BotCommand(
                name="play",
                description="Plays a track",
                category="Music",
                usage="/play <song>",
            ),
            BotCommand(name="skip", description="Skips the current track", category="Music"),
        ])

        # Check if a user has an active vote (12-hour cooldown)
        voted = await sdk.has_voted("123456789012345678")
        vote_details = await sdk.check_vote("123456789012345678")
        print(voted, vote_details.remaining_ms)

asyncio.run(main())
```

### Synchronous (`DiscordBots`)

```python
import os
from discordbots import DiscordBots

with DiscordBots(api_key=os.environ["DISCORDBOTS_API_KEY"]) as sdk:
    profile = sdk.get_bot()
    sdk.post_stats(1520, shard_count=2)
    voted = sdk.has_voted("123456789012345678")
```

---

## `discord.py` Integration

Pass your `discord.py` `Client` or `commands.Bot` directly to `AsyncDiscordBots` or to `post_stats`, `sync_commands`, and `auto_post`:

```python
import os
import discord
from discord.ext import commands
from discordbots import AsyncDiscordBots

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

sdk = AsyncDiscordBots(
    api_key=os.environ["DISCORDBOTS_API_KEY"],
    client=bot,
)

@bot.event
async def on_ready() -> None:
    # Checks every 60s and only posts when server_count or shard_count changes.
    # Posts immediately on initial run once the client is ready.
    sdk.auto_post(
        on_posted=lambda result, stats: print(f"Posted {result.server_count} servers"),
        on_error=lambda err: print(f"Failed to post stats: {err}"),
    )
    await sdk.sync_commands(bot)

bot.run(os.environ["DISCORD_TOKEN"])
```

You can also manually post or stop the auto-poster at any time:

```python
await sdk.post_stats(bot)
poster.stop()
```

---

## Public Directory

Browse public bots, servers, and categories without an API key:

```python
from discordbots import PublicDirectoryClient

with PublicDirectoryClient() as directory:
    bots = directory.get_bots(search="music", page=1, limit=10)
    bot = directory.get_bot("932627636079976489")
    servers = directory.get_servers(sort="votes")
    categories = directory.get_categories()
```

*(Also available on an authenticated instance via `sdk.directory`, and asynchronously via `AsyncPublicDirectoryClient`.)*

---

## Webhooks

All webhook handlers verify `X-Webhook-Signature-256` (HMAC-SHA256 over the raw body), validate `X-Webhook-Timestamp` (5-minute replay window), and support `Authorization` header fallback.

### Standalone (`discordbots.webhooks`)

```python
import os
from discordbots.webhooks import WebhookHandler

webhook = WebhookHandler(secret=os.environ["DISCORDBOTS_WEBHOOK_SECRET"])

@webhook.on("botVote")
async def handle_bot_vote(payload, context):
    print(f"{payload.user.name} ({payload.user.discord_id}) voted! Weight: {payload.vote.weight}")

@webhook.on("serverVote")
async def handle_server_vote(payload, context):
    print(f"Server {payload.server.name} received a vote from {payload.user.discord_id}")

@webhook.on("test")
async def handle_test(payload, context):
    print("Test webhook received:", payload.message)
```

### FastAPI (`discordbots.webhooks.fastapi`)

```python
import os
from fastapi import FastAPI
from discordbots.webhooks import WebhookHandler
from discordbots.webhooks.fastapi import mount_fastapi_webhook

app = FastAPI()
webhook = WebhookHandler(secret=os.environ["DISCORDBOTS_WEBHOOK_SECRET"])

@webhook.on("botVote")
async def on_vote(payload, context):
    print(f"Vote from {payload.user.discord_id}")

mount_fastapi_webhook(app, path="/webhook/discordbots", handler=webhook)
```

### Flask (`discordbots.webhooks.flask`)

```python
import os
from flask import Flask
from discordbots.webhooks.flask import create_flask_view

app = Flask(__name__)

app.add_url_rule(
    "/webhook/discordbots",
    view_func=create_flask_view(
        os.environ["DISCORDBOTS_WEBHOOK_SECRET"],
        on_bot_vote=lambda payload, ctx: print(f"Vote from {payload.user.discord_id}"),
    ),
    methods=["POST"],
)
```

### aiohttp (`discordbots.webhooks.aiohttp`)

```python
import os
from aiohttp import web
from discordbots.webhooks.aiohttp import create_aiohttp_handler

app = web.Application()
app.router.add_post(
    "/webhook/discordbots",
    create_aiohttp_handler(
        os.environ["DISCORDBOTS_WEBHOOK_SECRET"],
        on_vote=lambda payload, ctx: print(f"Vote from {payload.user.discord_id}"),
    ),
)
```

---

## Error Handling

```python
from discordbots import (
    DiscordBots,
    DiscordBotsApiError,
    DiscordBotsError,
    RateLimitError,
    WebhookVerificationError,
)

sdk = DiscordBots(api_key="...")

try:
    sdk.post_stats(100)
except RateLimitError as err:
    print(f"Rate limited! Retry after {err.retry_after}s (limit: {err.limit})")
except DiscordBotsApiError as err:
    print(f"API error {err.status}: {err.message}")
except DiscordBotsError as err:
    print(f"SDK error [{err.code}]: {err.message}")
```
