from __future__ import annotations

import asyncio
import inspect
import threading
from collections.abc import Awaitable, Callable
from typing import Any

from .discord_py import get_client_bot_id
from .types import HeartbeatResult

DEFAULT_HEARTBEAT_INTERVAL_S = 60.0
MIN_HEARTBEAT_INTERVAL_S = 20.0  # API enforces 3 requests/min per API key


class AsyncHeartbeatHandle:
    """Handle for an asynchronous periodic bot heartbeat task."""

    def __init__(
        self,
        beat_fn: Callable[[], Awaitable[HeartbeatResult]],
        *,
        client: Any = None,
        interval_seconds: float = DEFAULT_HEARTBEAT_INTERVAL_S,
        send_on_start: bool = True,
        on_heartbeat: Callable[[HeartbeatResult], Any] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> None:
        self._beat_fn = beat_fn
        self._client = client
        self._interval = max(float(interval_seconds), MIN_HEARTBEAT_INTERVAL_S)
        self._send_on_start = send_on_start
        self._on_heartbeat = on_heartbeat
        self._on_error = on_error

        self._running = True
        self._task: asyncio.Task[None] | None = None
        self._start()

    @property
    def is_running(self) -> bool:
        return self._running

    async def _invoke_callback(self, cb: Callable[..., Any] | None, arg: Any) -> None:
        if cb is None:
            return
        res = cb(arg)
        if inspect.isawaitable(res):
            await res

    async def beat_now(self) -> HeartbeatResult:
        result = await self._beat_fn()
        await self._invoke_callback(self._on_heartbeat, result)
        return result

    async def _send_safe(self) -> None:
        try:
            await self.beat_now()
        except Exception as exc:  # noqa: BLE001
            await self._invoke_callback(self._on_error, exc)

    async def _run_loop(self) -> None:
        if self._client is not None:
            wait_until_ready = getattr(self._client, "wait_until_ready", None)
            is_ready = getattr(self._client, "is_ready", None)
            already_ready = (
                is_ready()
                if callable(is_ready)
                else get_client_bot_id(self._client) is not None
            )
            if not already_ready and callable(wait_until_ready):
                maybe_coro = wait_until_ready()
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro

        if not self._running:
            return

        if self._send_on_start:
            await self._send_safe()

        while self._running:
            await asyncio.sleep(self._interval)
            if not self._running:
                break
            await self._send_safe()

    def _start(self) -> None:
        loop = asyncio.get_running_loop()
        self._task = loop.create_task(self._run_loop())

    def stop(self) -> None:
        self._running = False
        if self._task is not None and not self._task.done():
            self._task.cancel()
            self._task = None


class SyncHeartbeatHandle:
    """Handle for a synchronous threaded periodic bot heartbeat."""

    def __init__(
        self,
        beat_fn: Callable[[], HeartbeatResult],
        *,
        interval_seconds: float = DEFAULT_HEARTBEAT_INTERVAL_S,
        send_on_start: bool = True,
        on_heartbeat: Callable[[HeartbeatResult], Any] | None = None,
        on_error: Callable[[Exception], Any] | None = None,
    ) -> None:
        self._beat_fn = beat_fn
        self._interval = max(float(interval_seconds), MIN_HEARTBEAT_INTERVAL_S)
        self._send_on_start = send_on_start
        self._on_heartbeat = on_heartbeat
        self._on_error = on_error

        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    @property
    def is_running(self) -> bool:
        return not self._stop_event.is_set()

    def beat_now(self) -> HeartbeatResult:
        result = self._beat_fn()
        if self._on_heartbeat is not None:
            self._on_heartbeat(result)
        return result

    def _send_safe(self) -> None:
        try:
            self.beat_now()
        except Exception as exc:  # noqa: BLE001
            if self._on_error is not None:
                self._on_error(exc)

    def _run_loop(self) -> None:
        if self._send_on_start and not self._stop_event.is_set():
            self._send_safe()
        while not self._stop_event.wait(self._interval):
            self._send_safe()

    def stop(self) -> None:
        self._stop_event.set()
