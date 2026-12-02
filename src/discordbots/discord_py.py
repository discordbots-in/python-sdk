from __future__ import annotations

import asyncio
import inspect
import threading
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from .errors import DiscordBotsError
from .types import BotCommand, UpdateStatsInput, UpdateStatsResult

DEFAULT_AUTO_POST_INTERVAL_S = 60.0
MIN_AUTO_POST_INTERVAL_S = 60.0


def is_discord_py_client(value: Any) -> bool:
    """Duck-typed check for a discord.py (or compatible fork) Client/Bot."""
    if value is None or isinstance(value, (str, bytes, int, float, bool, dict, list, tuple)):
        return False
    guilds = getattr(value, "guilds", None)
    return guilds is not None and hasattr(guilds, "__len__")


def get_client_bot_id(client: Any) -> str | None:
    user = getattr(client, "user", None)
    user_id = getattr(user, "id", None)
    return str(user_id) if user_id is not None else None


def extract_dpy_stats(client: Any) -> UpdateStatsInput:
    """Extract server_count and optional shard_count from a discord.py Client/Bot."""
    if not is_discord_py_client(client):
        raise DiscordBotsError(
            "Invalid discord.py client: expected `client.guilds`.",
            "INVALID_DPY_CLIENT",
        )

    server_count = len(client.guilds)
    shard_count: int | None = None

    raw_shard_count = getattr(client, "shard_count", None)
    if (
        isinstance(raw_shard_count, int)
        and not isinstance(raw_shard_count, bool)
        and raw_shard_count >= 0
    ):
        shard_count = raw_shard_count
    else:
        shards = getattr(client, "shards", None)
        if shards is not None and hasattr(shards, "__len__"):
            length = len(shards)
            if length > 0:
                shard_count = length

    return UpdateStatsInput(server_count=server_count, shard_count=shard_count)


def _map_dpy_commands(commands: Iterable[Any]) -> list[BotCommand]:
    result: list[BotCommand] = []
    seen: set[str] = set()
    for cmd in commands:
        name = getattr(cmd, "name", None)
        if not isinstance(name, str) or not name or name in seen:
            continue
        seen.add(name)
        desc = getattr(cmd, "description", None)
        description = desc.strip() if isinstance(desc, str) and desc.strip() else name
        result.append(BotCommand(name=name, description=description))
    return result


def extract_dpy_commands(client: Any) -> list[BotCommand]:
    """Extract slash/app commands (or prefixed commands) from a discord.py Client/Bot."""
    if not is_discord_py_client(client):
        raise DiscordBotsError(
            "Invalid discord.py client: expected `client.guilds`.",
            "INVALID_DPY_CLIENT",
        )

    # 1. discord.py app_commands.CommandTree (client.tree.get_commands())
    tree = getattr(client, "tree", None)
    if tree is not None and callable(getattr(tree, "get_commands", None)):
        cmds = tree.get_commands()
        mapped = _map_dpy_commands(cmds)
        if mapped:
            return mapped

    # 2. py-cord / nextcord style client.application_commands
    app_cmds = getattr(client, "application_commands", None)
    if isinstance(app_cmds, Iterable):
        mapped = _map_dpy_commands(app_cmds)
        if mapped:
            return mapped

    # 3. discord.ext.commands.Bot prefixed commands
    ext_cmds = getattr(client, "commands", None)
    if isinstance(ext_cmds, Iterable):
        return _map_dpy_commands(ext_cmds)

    return []


async def fetch_dpy_commands(client: Any) -> list[BotCommand]:
    """Extract commands from a discord.py Client/Bot, falling back to tree.fetch_commands()."""
    extracted = extract_dpy_commands(client)
    if extracted:
        return extracted

    tree = getattr(client, "tree", None)
    fetcher = getattr(tree, "fetch_commands", None)
    if callable(fetcher):
        fetched = fetcher()
        if inspect.isawaitable(fetched):
            fetched = await fetched
        if isinstance(fetched, Iterable):
            return _map_dpy_commands(fetched)

    return []


class AsyncAutoPosterHandle:
    """Handle for an asynchronous discord.py stats auto-poster."""

    def __init__(
        self,
        post_fn: Callable[[UpdateStatsInput, str | None], Awaitable[UpdateStatsResult]],
        client: Any,
        *,
        interval_seconds: float = DEFAULT_AUTO_POST_INTERVAL_S,
        bot_id: str | None = None,
        post_on_start: bool = True,
        on_posted: Callable[[UpdateStatsResult, UpdateStatsInput], Any] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> None:
        self._post_fn = post_fn
        self._client = client
        self._interval = max(float(interval_seconds), MIN_AUTO_POST_INTERVAL_S)
        self._bot_id = bot_id
        self._post_on_start = post_on_start
        self._on_posted = on_posted
        self._on_error = on_error

        self._running = True
        self._last_posted: UpdateStatsInput | None = None
        self._task: asyncio.Task[None] | None = None
        self._start()

    @property
    def is_running(self) -> bool:
        return self._running

    def _resolve_bot_id(self) -> str | None:
        return self._bot_id or get_client_bot_id(self._client)

    def _has_changed(self, stats: UpdateStatsInput) -> bool:
        if self._last_posted is None:
            return True
        return (
            stats.server_count != self._last_posted.server_count
            or stats.shard_count != self._last_posted.shard_count
        )

    async def _invoke_callback(self, cb: Callable[..., Any] | None, *args: Any) -> None:
        if cb is None:
            return
        res = cb(*args)
        if inspect.isawaitable(res):
            await res

    async def post_now(self) -> UpdateStatsResult:
        stats = extract_dpy_stats(self._client)
        result = await self._post_fn(stats, self._resolve_bot_id())
        self._last_posted = stats
        await self._invoke_callback(self._on_posted, result, stats)
        return result

    async def _check_and_post(self) -> None:
        try:
            stats = extract_dpy_stats(self._client)
            if not self._has_changed(stats):
                return
            result = await self._post_fn(stats, self._resolve_bot_id())
            self._last_posted = stats
            await self._invoke_callback(self._on_posted, result, stats)
        except Exception as exc:  # noqa: BLE001
            await self._invoke_callback(self._on_error, exc)

    async def _run_loop(self) -> None:
        wait_until_ready = getattr(self._client, "wait_until_ready", None)
        is_ready = getattr(self._client, "is_ready", None)
        already_ready = (
            is_ready() if callable(is_ready) else get_client_bot_id(self._client) is not None
        )

        if not already_ready and callable(wait_until_ready):
            maybe_coro = wait_until_ready()
            if inspect.isawaitable(maybe_coro):
                await maybe_coro

        if not self._running:
            return

        if self._post_on_start:
            await self._check_and_post()

        while self._running:
            await asyncio.sleep(self._interval)
            if not self._running:
                break
            await self._check_and_post()

    def _start(self) -> None:
        loop = asyncio.get_running_loop()
        self._task = loop.create_task(self._run_loop())

    def stop(self) -> None:
        self._running = False
        if self._task is not None and not self._task.done():
            self._task.cancel()
            self._task = None


class SyncAutoPosterHandle:
    """Handle for a synchronous threaded stats auto-poster."""

    def __init__(
        self,
        post_fn: Callable[[UpdateStatsInput, str | None], UpdateStatsResult],
        client: Any,
        *,
        interval_seconds: float = DEFAULT_AUTO_POST_INTERVAL_S,
        bot_id: str | None = None,
        post_on_start: bool = True,
        on_posted: Callable[[UpdateStatsResult, UpdateStatsInput], Any] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> None:
        self._post_fn = post_fn
        self._client = client
        self._interval = max(float(interval_seconds), MIN_AUTO_POST_INTERVAL_S)
        self._bot_id = bot_id
        self._post_on_start = post_on_start
        self._on_posted = on_posted
        self._on_error = on_error

        self._stop_event = threading.Event()
        self._last_posted: UpdateStatsInput | None = None
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    @property
    def is_running(self) -> bool:
        return not self._stop_event.is_set()

    def _resolve_bot_id(self) -> str | None:
        return self._bot_id or get_client_bot_id(self._client)

    def _has_changed(self, stats: UpdateStatsInput) -> bool:
        if self._last_posted is None:
            return True
        return (
            stats.server_count != self._last_posted.server_count
            or stats.shard_count != self._last_posted.shard_count
        )

    def post_now(self) -> UpdateStatsResult:
        stats = extract_dpy_stats(self._client)
        result = self._post_fn(stats, self._resolve_bot_id())
        self._last_posted = stats
        if self._on_posted is not None:
            self._on_posted(result, stats)
        return result

    def _check_and_post(self) -> None:
        try:
            stats = extract_dpy_stats(self._client)
            if not self._has_changed(stats):
                return
            result = self._post_fn(stats, self._resolve_bot_id())
            self._last_posted = stats
            if self._on_posted is not None:
                self._on_posted(result, stats)
        except Exception as exc:  # noqa: BLE001
            if self._on_error is not None:
                self._on_error(exc)

    def _run_loop(self) -> None:
        if self._post_on_start and not self._stop_event.is_set():
            self._check_and_post()
        while not self._stop_event.wait(self._interval):
            self._check_and_post()

    def stop(self) -> None:
        self._stop_event.set()
