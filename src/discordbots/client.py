from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any
from urllib.parse import quote

import httpx

from .discord_py import (
    DEFAULT_AUTO_POST_INTERVAL_S,
    AsyncAutoPosterHandle,
    SyncAutoPosterHandle,
    extract_dpy_commands,
    extract_dpy_stats,
    fetch_dpy_commands,
    get_client_bot_id,
    is_discord_py_client,
)
from .errors import DiscordBotsError
from .heartbeat import (
    DEFAULT_HEARTBEAT_INTERVAL_S,
    AsyncHeartbeatHandle,
    SyncHeartbeatHandle,
)
from .http import (
    DEFAULT_API_BASE_URL,
    DEFAULT_MONITOR_BASE_URL,
    DEFAULT_TIMEOUT_S,
    AsyncHttpClient,
    HttpClient,
)
from .types import (
    AuthHeaderType,
    BotCommand,
    BotProfileData,
    HeartbeatResult,
    SyncCommandsResult,
    UpdateStatsInput,
    UpdateStatsResult,
    VoteCheckResult,
)

_SNOWFLAKE_RE = re.compile(r"^\d{17,20}$")


def _validate_snowflake(discord_id: str) -> None:
    if not discord_id or not _SNOWFLAKE_RE.match(discord_id):
        raise DiscordBotsError(
            "A valid Discord user snowflake ID (17-20 digits) is required.",
            "INVALID_DISCORD_ID",
        )


def _normalize_commands(
    commands: Sequence[BotCommand | Mapping[str, Any]],
) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    for cmd in commands:
        if isinstance(cmd, BotCommand):
            normalized.append(cmd.to_dict())
        elif isinstance(cmd, Mapping):
            normalized.append(BotCommand.from_dict(cmd).to_dict())
        else:
            raise DiscordBotsError(
                "Commands must be BotCommand instances or dicts.",
                "INVALID_ARGUMENT",
            )
    return normalized


def _validate_stats_payload(payload: UpdateStatsInput) -> None:
    if (
        not isinstance(payload.server_count, int)
        or isinstance(payload.server_count, bool)
        or payload.server_count < 0
    ):
        raise DiscordBotsError(
            "server_count must be a non-negative integer.",
            "INVALID_STATS",
        )
    if payload.shard_count is not None and (
        not isinstance(payload.shard_count, int)
        or isinstance(payload.shard_count, bool)
        or payload.shard_count < 0
    ):
        raise DiscordBotsError(
            "shard_count must be a non-negative integer.",
            "INVALID_STATS",
        )


def _coerce_stats_input(
    stats_or_client_or_count: (
        UpdateStatsInput | Mapping[str, Any] | int | Any | None
    ),
    shard_count: int | None,
    default_client: Any,
) -> tuple[UpdateStatsInput, str | None]:
    inferred_bot_id: str | None = None

    if stats_or_client_or_count is None:
        if default_client is None:
            raise DiscordBotsError(
                "post_stats() requires stats, a discord.py Client, "
                "or a `client` configured on DiscordBots.",
                "INVALID_ARGUMENT",
            )
        payload = extract_dpy_stats(default_client)
        inferred_bot_id = get_client_bot_id(default_client)
    elif isinstance(stats_or_client_or_count, int) and not isinstance(
        stats_or_client_or_count, bool
    ):
        payload = UpdateStatsInput(
            server_count=stats_or_client_or_count,
            shard_count=shard_count,
        )
    elif isinstance(stats_or_client_or_count, UpdateStatsInput):
        payload = stats_or_client_or_count
    elif isinstance(stats_or_client_or_count, Mapping):
        raw_server = (
            stats_or_client_or_count.get("serverCount")
            if "serverCount" in stats_or_client_or_count
            else stats_or_client_or_count.get("server_count")
        )
        raw_shard = (
            stats_or_client_or_count.get("shardCount")
            if "shardCount" in stats_or_client_or_count
            else stats_or_client_or_count.get("shard_count")
        )
        payload = UpdateStatsInput(
            server_count=raw_server if isinstance(raw_server, int) else -1,
            shard_count=raw_shard if isinstance(raw_shard, int) else shard_count,
        )
    elif is_discord_py_client(stats_or_client_or_count):
        payload = extract_dpy_stats(stats_or_client_or_count)
        inferred_bot_id = get_client_bot_id(stats_or_client_or_count)
    else:
        raise DiscordBotsError(
            "Invalid stats argument for post_stats().",
            "INVALID_ARGUMENT",
        )

    _validate_stats_payload(payload)
    return payload, inferred_bot_id


class _BaseDiscordBots:
    def __init__(
        self,
        api_key: str,
        *,
        bot_id: str | None = None,
        client: Any = None,
    ) -> None:
        if not api_key or not isinstance(api_key, str):
            raise DiscordBotsError(
                "A valid DiscordBots.in Bot API key is required.",
                "MISSING_API_KEY",
            )
        self._default_bot_id = bot_id
        self._dpy_client = client

    def _resolve_bot_id(self, bot_id: str | None = None) -> str | None:
        if bot_id:
            return bot_id
        if self._default_bot_id:
            return self._default_bot_id
        if self._dpy_client is not None:
            return get_client_bot_id(self._dpy_client)
        return None


class DiscordBots(_BaseDiscordBots):
    """Synchronous DiscordBots.in Bot API client."""

    def __init__(
        self,
        api_key: str,
        *,
        bot_id: str | None = None,
        client: Any = None,
        base_url: str | None = None,
        monitor_base_url: str | None = None,
        auth_header: AuthHeaderType = "bearer",
        timeout: float = DEFAULT_TIMEOUT_S,
        user_agent: str | None = None,
        http_client: httpx.Client | None = None,
        monitor_http_client: httpx.Client | None = None,
    ) -> None:
        super().__init__(api_key, bot_id=bot_id, client=client)
        self._http = HttpClient(
            base_url=base_url or DEFAULT_API_BASE_URL,
            api_key=api_key,
            auth_header=auth_header,
            timeout=timeout,
            user_agent=user_agent,
            client=http_client,
        )
        self._monitor_http = HttpClient(
            base_url=monitor_base_url or DEFAULT_MONITOR_BASE_URL,
            api_key=api_key,
            auth_header=auth_header,
            timeout=timeout,
            user_agent=user_agent,
            client=monitor_http_client,
        )

    def close(self) -> None:
        self._http.close()
        self._monitor_http.close()

    def __enter__(self) -> DiscordBots:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def get_bot(
        self, bot_id: str | None = None, *, timeout: float | None = None
    ) -> BotProfileData:
        target_id = self._resolve_bot_id(bot_id)
        path = f"/bots/{quote(target_id, safe='')}" if target_id else "/bots"
        data = self._http.get(path, require_auth=True, timeout=timeout)
        return BotProfileData.from_dict(data if isinstance(data, Mapping) else {})

    def get_profile(
        self, bot_id: str | None = None, *, timeout: float | None = None
    ) -> BotProfileData:
        return self.get_bot(bot_id, timeout=timeout)

    def sync_commands(
        self,
        commands_or_client: Sequence[BotCommand | Mapping[str, Any]] | Any,
        bot_id: str | None = None,
        *,
        timeout: float | None = None,
    ) -> SyncCommandsResult:
        inferred_bot_id = bot_id
        if is_discord_py_client(commands_or_client):
            commands_payload = [c.to_dict() for c in extract_dpy_commands(commands_or_client)]
            if inferred_bot_id is None:
                inferred_bot_id = get_client_bot_id(commands_or_client)
        elif isinstance(commands_or_client, Sequence) and not isinstance(
            commands_or_client, (str, bytes)
        ):
            commands_payload = _normalize_commands(commands_or_client)
        else:
            raise DiscordBotsError(
                "sync_commands requires a sequence of BotCommand/dict objects "
                "or a discord.py Client.",
                "INVALID_ARGUMENT",
            )

        target_id = self._resolve_bot_id(inferred_bot_id)
        path = f"/bots/{quote(target_id, safe='')}/commands" if target_id else "/bots/commands"
        data = self._http.put(path, commands_payload, require_auth=True, timeout=timeout)
        return SyncCommandsResult.from_dict(data if isinstance(data, Mapping) else {})

    def check_vote(
        self,
        discord_id: str,
        bot_id: str | None = None,
        *,
        timeout: float | None = None,
    ) -> VoteCheckResult:
        _validate_snowflake(discord_id)
        target_id = self._resolve_bot_id(bot_id)
        safe_user = quote(discord_id, safe="")
        path = (
            f"/bots/{quote(target_id, safe='')}/votes/{safe_user}"
            if target_id
            else f"/bots/votes/{safe_user}"
        )
        data = self._http.get(path, require_auth=True, timeout=timeout)
        return VoteCheckResult.from_dict(data if isinstance(data, Mapping) else {})

    def has_voted(
        self,
        discord_id: str,
        bot_id: str | None = None,
        *,
        timeout: float | None = None,
    ) -> bool:
        return self.check_vote(discord_id, bot_id, timeout=timeout).has_voted

    def post_stats(
        self,
        stats_or_client_or_count: UpdateStatsInput | Mapping[str, Any] | int | Any | None = None,
        shard_count: int | None = None,
        *,
        bot_id: str | None = None,
        timeout: float | None = None,
    ) -> UpdateStatsResult:
        payload, inferred_id = _coerce_stats_input(
            stats_or_client_or_count, shard_count, self._dpy_client
        )
        resolved_id = self._resolve_bot_id(bot_id or inferred_id)
        path = f"/bots/{quote(resolved_id, safe='')}/stats" if resolved_id else "/bots/stats"
        data = self._http.post(path, payload.to_dict(), require_auth=True, timeout=timeout)
        return UpdateStatsResult.from_dict(data if isinstance(data, Mapping) else {})

    def auto_post(
        self,
        client: Any = None,
        *,
        interval_seconds: float = DEFAULT_AUTO_POST_INTERVAL_S,
        bot_id: str | None = None,
        post_on_start: bool = True,
        on_posted: Callable[[UpdateStatsResult, UpdateStatsInput], Any] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> SyncAutoPosterHandle:
        target_client = client if client is not None else self._dpy_client
        if not is_discord_py_client(target_client):
            raise DiscordBotsError(
                "auto_post requires a discord.py Client either as an argument or on DiscordBots.",
                "INVALID_DPY_CLIENT",
            )
        return SyncAutoPosterHandle(
            lambda stats, b_id: self.post_stats(stats, bot_id=b_id),
            target_client,
            interval_seconds=interval_seconds,
            bot_id=bot_id,
            post_on_start=post_on_start,
            on_posted=on_posted,
            on_error=on_error,
        )

    def heartbeat(self, *, timeout: float | None = None) -> HeartbeatResult:
        """Send a bot heartbeat to the DiscordBots.in monitor service."""
        data = self._monitor_http.post("/heartbeat", require_auth=True, timeout=timeout)
        return HeartbeatResult.from_dict(data if isinstance(data, Mapping) else {})

    def start_heartbeat(
        self,
        *,
        interval_seconds: float = DEFAULT_HEARTBEAT_INTERVAL_S,
        send_on_start: bool = True,
        on_heartbeat: Callable[[HeartbeatResult], Any] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> SyncHeartbeatHandle:
        """Start a background thread sending heartbeats every 60s."""
        return SyncHeartbeatHandle(
            self.heartbeat,
            interval_seconds=interval_seconds,
            send_on_start=send_on_start,
            on_heartbeat=on_heartbeat,
            on_error=on_error,
        )


class AsyncDiscordBots(_BaseDiscordBots):
    """Asynchronous DiscordBots.in Bot API client."""

    def __init__(
        self,
        api_key: str,
        *,
        bot_id: str | None = None,
        client: Any = None,
        base_url: str | None = None,
        monitor_base_url: str | None = None,
        auth_header: AuthHeaderType = "bearer",
        timeout: float = DEFAULT_TIMEOUT_S,
        user_agent: str | None = None,
        http_client: httpx.AsyncClient | None = None,
        monitor_http_client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(api_key, bot_id=bot_id, client=client)
        self._http = AsyncHttpClient(
            base_url=base_url or DEFAULT_API_BASE_URL,
            api_key=api_key,
            auth_header=auth_header,
            timeout=timeout,
            user_agent=user_agent,
            client=http_client,
        )
        self._monitor_http = AsyncHttpClient(
            base_url=monitor_base_url or DEFAULT_MONITOR_BASE_URL,
            api_key=api_key,
            auth_header=auth_header,
            timeout=timeout,
            user_agent=user_agent,
            client=monitor_http_client,
        )

    async def aclose(self) -> None:
        await self._http.aclose()
        await self._monitor_http.aclose()

    async def __aenter__(self) -> AsyncDiscordBots:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def get_bot(
        self, bot_id: str | None = None, *, timeout: float | None = None
    ) -> BotProfileData:
        target_id = self._resolve_bot_id(bot_id)
        path = f"/bots/{quote(target_id, safe='')}" if target_id else "/bots"
        data = await self._http.get(path, require_auth=True, timeout=timeout)
        return BotProfileData.from_dict(data if isinstance(data, Mapping) else {})

    async def get_profile(
        self, bot_id: str | None = None, *, timeout: float | None = None
    ) -> BotProfileData:
        return await self.get_bot(bot_id, timeout=timeout)

    async def sync_commands(
        self,
        commands_or_client: Sequence[BotCommand | Mapping[str, Any]] | Any,
        bot_id: str | None = None,
        *,
        timeout: float | None = None,
    ) -> SyncCommandsResult:
        inferred_bot_id = bot_id
        if is_discord_py_client(commands_or_client):
            dpy_cmds = await fetch_dpy_commands(commands_or_client)
            commands_payload = [c.to_dict() for c in dpy_cmds]
            if inferred_bot_id is None:
                inferred_bot_id = get_client_bot_id(commands_or_client)
        elif isinstance(commands_or_client, Sequence) and not isinstance(
            commands_or_client, (str, bytes)
        ):
            commands_payload = _normalize_commands(commands_or_client)
        else:
            raise DiscordBotsError(
                "sync_commands requires a sequence of BotCommand/dict objects "
                "or a discord.py Client.",
                "INVALID_ARGUMENT",
            )

        target_id = self._resolve_bot_id(inferred_bot_id)
        path = f"/bots/{quote(target_id, safe='')}/commands" if target_id else "/bots/commands"
        data = await self._http.put(path, commands_payload, require_auth=True, timeout=timeout)
        return SyncCommandsResult.from_dict(data if isinstance(data, Mapping) else {})

    async def check_vote(
        self,
        discord_id: str,
        bot_id: str | None = None,
        *,
        timeout: float | None = None,
    ) -> VoteCheckResult:
        _validate_snowflake(discord_id)
        target_id = self._resolve_bot_id(bot_id)
        safe_user = quote(discord_id, safe="")
        path = (
            f"/bots/{quote(target_id, safe='')}/votes/{safe_user}"
            if target_id
            else f"/bots/votes/{safe_user}"
        )
        data = await self._http.get(path, require_auth=True, timeout=timeout)
        return VoteCheckResult.from_dict(data if isinstance(data, Mapping) else {})

    async def has_voted(
        self,
        discord_id: str,
        bot_id: str | None = None,
        *,
        timeout: float | None = None,
    ) -> bool:
        result = await self.check_vote(discord_id, bot_id, timeout=timeout)
        return result.has_voted

    async def post_stats(
        self,
        stats_or_client_or_count: UpdateStatsInput | Mapping[str, Any] | int | Any | None = None,
        shard_count: int | None = None,
        *,
        bot_id: str | None = None,
        timeout: float | None = None,
    ) -> UpdateStatsResult:
        payload, inferred_id = _coerce_stats_input(
            stats_or_client_or_count, shard_count, self._dpy_client
        )
        resolved_id = self._resolve_bot_id(bot_id or inferred_id)
        path = f"/bots/{quote(resolved_id, safe='')}/stats" if resolved_id else "/bots/stats"
        data = await self._http.post(path, payload.to_dict(), require_auth=True, timeout=timeout)
        return UpdateStatsResult.from_dict(data if isinstance(data, Mapping) else {})

    def auto_post(
        self,
        client: Any = None,
        *,
        interval_seconds: float = DEFAULT_AUTO_POST_INTERVAL_S,
        bot_id: str | None = None,
        post_on_start: bool = True,
        on_posted: Callable[[UpdateStatsResult, UpdateStatsInput], Any] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> AsyncAutoPosterHandle:
        target_client = client if client is not None else self._dpy_client
        if not is_discord_py_client(target_client):
            raise DiscordBotsError(
                "auto_post requires a discord.py Client either as an argument "
                "or on AsyncDiscordBots.",
                "INVALID_DPY_CLIENT",
            )

        async def _post(stats: UpdateStatsInput, b_id: str | None) -> UpdateStatsResult:
            return await self.post_stats(stats, bot_id=b_id)

        return AsyncAutoPosterHandle(
            _post,
            target_client,
            interval_seconds=interval_seconds,
            bot_id=bot_id,
            post_on_start=post_on_start,
            on_posted=on_posted,
            on_error=on_error,
        )

    async def heartbeat(self, *, timeout: float | None = None) -> HeartbeatResult:
        """Send a bot heartbeat to the DiscordBots.in monitor service."""
        data = await self._monitor_http.post("/heartbeat", require_auth=True, timeout=timeout)
        return HeartbeatResult.from_dict(data if isinstance(data, Mapping) else {})

    def start_heartbeat(
        self,
        *,
        interval_seconds: float = DEFAULT_HEARTBEAT_INTERVAL_S,
        send_on_start: bool = True,
        on_heartbeat: Callable[[HeartbeatResult], Any] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> AsyncHeartbeatHandle:
        """Start an asyncio background task sending heartbeats every 60s."""
        return AsyncHeartbeatHandle(
            self.heartbeat,
            client=self._dpy_client,
            interval_seconds=interval_seconds,
            send_on_start=send_on_start,
            on_heartbeat=on_heartbeat,
            on_error=on_error,
        )


DiscordBotsClient = DiscordBots
AsyncDiscordBotsClient = AsyncDiscordBots
