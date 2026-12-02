from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, TypeVar

import httpx

from .errors import DiscordBotsError
from .http import DEFAULT_TIMEOUT_S, AsyncHttpClient, HttpClient
from .types import (
    BotCategory,
    DirectoryListOptions,
    PaginatedDirectoryResponse,
    PublicBot,
    PublicServer,
)

DEFAULT_PUBLIC_BASE_URL = "https://discordbots.in/api"

T = TypeVar("T")


def _to_directory_query(
    options: DirectoryListOptions | Mapping[str, Any] | None = None,
    *,
    page: int | None = None,
    limit: int | None = None,
    search: str | None = None,
    category: str | None = None,
    sort: str | None = None,
    certified: bool | None = None,
    featured: bool | None = None,
) -> dict[str, str | int | bool] | None:
    query: dict[str, str | int | bool] = {}
    if isinstance(options, DirectoryListOptions):
        query.update(options.to_query())
    elif isinstance(options, Mapping):
        for key in ("page", "limit", "search", "category", "sort", "certified", "featured"):
            val = options.get(key)
            if val is not None:
                query[key] = val

    overrides: dict[str, Any] = {
        "page": page,
        "limit": limit,
        "search": search,
        "category": category,
        "sort": sort,
        "certified": certified,
        "featured": featured,
    }
    for key, val in overrides.items():
        if val is not None:
            query[key] = val

    return query or None


def _normalize_paginated(
    raw: Any,
    collection_key: str,
    factory: Callable[[Mapping[str, Any]], T],
) -> PaginatedDirectoryResponse[T]:
    if isinstance(raw, list):
        items = [factory(item) for item in raw if isinstance(item, Mapping)]
        return PaginatedDirectoryResponse(items=items, total=len(items))

    if isinstance(raw, Mapping):
        raw_items = raw.get("items")
        if not isinstance(raw_items, list):
            raw_items = raw.get(collection_key)
        items = (
            [factory(item) for item in raw_items if isinstance(item, Mapping)]
            if isinstance(raw_items, list)
            else []
        )
        total = raw.get("total")
        page = raw.get("page")
        limit = raw.get("limit")
        total_pages = raw.get("totalPages") if "totalPages" in raw else raw.get("total_pages")
        return PaginatedDirectoryResponse(
            items=items,
            total=total if isinstance(total, int) else None,
            page=page if isinstance(page, int) else None,
            limit=limit if isinstance(limit, int) else None,
            total_pages=total_pages if isinstance(total_pages, int) else None,
        )

    return PaginatedDirectoryResponse(items=[])


def _unwrap_bot(raw: Any) -> PublicBot:
    if isinstance(raw, Mapping) and isinstance(raw.get("bot"), Mapping):
        return PublicBot.from_dict(raw["bot"])
    if isinstance(raw, Mapping):
        return PublicBot.from_dict(raw)
    return PublicBot.from_dict({})


def _unwrap_server(raw: Any) -> PublicServer:
    if isinstance(raw, Mapping) and isinstance(raw.get("server"), Mapping):
        return PublicServer.from_dict(raw["server"])
    if isinstance(raw, Mapping):
        return PublicServer.from_dict(raw)
    return PublicServer.from_dict({})


def _unwrap_categories(raw: Any) -> list[BotCategory]:
    if isinstance(raw, list):
        return [BotCategory.from_dict(c) for c in raw if isinstance(c, Mapping)]
    if isinstance(raw, Mapping) and isinstance(raw.get("categories"), list):
        return [
            BotCategory.from_dict(c) for c in raw["categories"] if isinstance(c, Mapping)
        ]
    return []


class PublicDirectoryClient:
    """Synchronous client for DiscordBots.in public directory endpoints."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._http = HttpClient(
            base_url=base_url or DEFAULT_PUBLIC_BASE_URL,
            timeout=timeout,
            client=http_client,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> PublicDirectoryClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def get_bots(
        self,
        options: DirectoryListOptions | Mapping[str, Any] | None = None,
        *,
        page: int | None = None,
        limit: int | None = None,
        search: str | None = None,
        category: str | None = None,
        sort: str | None = None,
        certified: bool | None = None,
        featured: bool | None = None,
        timeout: float | None = None,
    ) -> PaginatedDirectoryResponse[PublicBot]:
        query = _to_directory_query(
            options,
            page=page,
            limit=limit,
            search=search,
            category=category,
            sort=sort,
            certified=certified,
            featured=featured,
        )
        raw = self._http.get("/bots", query=query, timeout=timeout)
        return _normalize_paginated(raw, "bots", PublicBot.from_dict)

    def get_bot(self, id_or_client_id: str, *, timeout: float | None = None) -> PublicBot:
        if not id_or_client_id:
            raise DiscordBotsError("id_or_client_id is required", "INVALID_ARGUMENT")
        raw = self._http.get(f"/bots/{id_or_client_id}", timeout=timeout)
        return _unwrap_bot(raw)

    def get_servers(
        self,
        options: DirectoryListOptions | Mapping[str, Any] | None = None,
        *,
        page: int | None = None,
        limit: int | None = None,
        search: str | None = None,
        category: str | None = None,
        sort: str | None = None,
        certified: bool | None = None,
        featured: bool | None = None,
        timeout: float | None = None,
    ) -> PaginatedDirectoryResponse[PublicServer]:
        query = _to_directory_query(
            options,
            page=page,
            limit=limit,
            search=search,
            category=category,
            sort=sort,
            certified=certified,
            featured=featured,
        )
        raw = self._http.get("/servers", query=query, timeout=timeout)
        return _normalize_paginated(raw, "servers", PublicServer.from_dict)

    def get_server(self, id_or_guild_id: str, *, timeout: float | None = None) -> PublicServer:
        if not id_or_guild_id:
            raise DiscordBotsError("id_or_guild_id is required", "INVALID_ARGUMENT")
        raw = self._http.get(f"/servers/{id_or_guild_id}", timeout=timeout)
        return _unwrap_server(raw)

    def get_categories(self, *, timeout: float | None = None) -> list[BotCategory]:
        raw = self._http.get("/categories", timeout=timeout)
        return _unwrap_categories(raw)


class AsyncPublicDirectoryClient:
    """Asynchronous client for DiscordBots.in public directory endpoints."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._http = AsyncHttpClient(
            base_url=base_url or DEFAULT_PUBLIC_BASE_URL,
            timeout=timeout,
            client=http_client,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> AsyncPublicDirectoryClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def get_bots(
        self,
        options: DirectoryListOptions | Mapping[str, Any] | None = None,
        *,
        page: int | None = None,
        limit: int | None = None,
        search: str | None = None,
        category: str | None = None,
        sort: str | None = None,
        certified: bool | None = None,
        featured: bool | None = None,
        timeout: float | None = None,
    ) -> PaginatedDirectoryResponse[PublicBot]:
        query = _to_directory_query(
            options,
            page=page,
            limit=limit,
            search=search,
            category=category,
            sort=sort,
            certified=certified,
            featured=featured,
        )
        raw = await self._http.get("/bots", query=query, timeout=timeout)
        return _normalize_paginated(raw, "bots", PublicBot.from_dict)

    async def get_bot(self, id_or_client_id: str, *, timeout: float | None = None) -> PublicBot:
        if not id_or_client_id:
            raise DiscordBotsError("id_or_client_id is required", "INVALID_ARGUMENT")
        raw = await self._http.get(f"/bots/{id_or_client_id}", timeout=timeout)
        return _unwrap_bot(raw)

    async def get_servers(
        self,
        options: DirectoryListOptions | Mapping[str, Any] | None = None,
        *,
        page: int | None = None,
        limit: int | None = None,
        search: str | None = None,
        category: str | None = None,
        sort: str | None = None,
        certified: bool | None = None,
        featured: bool | None = None,
        timeout: float | None = None,
    ) -> PaginatedDirectoryResponse[PublicServer]:
        query = _to_directory_query(
            options,
            page=page,
            limit=limit,
            search=search,
            category=category,
            sort=sort,
            certified=certified,
            featured=featured,
        )
        raw = await self._http.get("/servers", query=query, timeout=timeout)
        return _normalize_paginated(raw, "servers", PublicServer.from_dict)

    async def get_server(
        self, id_or_guild_id: str, *, timeout: float | None = None
    ) -> PublicServer:
        if not id_or_guild_id:
            raise DiscordBotsError("id_or_guild_id is required", "INVALID_ARGUMENT")
        raw = await self._http.get(f"/servers/{id_or_guild_id}", timeout=timeout)
        return _unwrap_server(raw)

    async def get_categories(self, *, timeout: float | None = None) -> list[BotCategory]:
        raw = await self._http.get("/categories", timeout=timeout)
        return _unwrap_categories(raw)
