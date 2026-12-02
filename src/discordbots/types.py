from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Generic, Literal, TypeVar, Union

T = TypeVar("T")

AuthHeaderType = Literal["bearer", "x-api-key"]
WebhookEventName = Literal["VOTE", "TEST"]
WebhookEventKey = Literal["vote", "botVote", "serverVote", "test", "any"]


def _as_str(value: Any, default: str = "") -> str:
    return value if isinstance(value, str) else (str(value) if value is not None else default)


def _as_opt_str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return default


def _as_opt_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return None


def _as_bool(value: Any, default: bool = False) -> bool:
    return value if isinstance(value, bool) else default


def _as_opt_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


@dataclass(frozen=True)
class RateLimitInfo:
    """Rate limit metadata parsed from HTTP response headers."""

    limit: int | None = None
    remaining: int | None = None
    reset: int | None = None
    retry_after: int | None = None


@dataclass(frozen=True)
class BotOwner:
    id: str
    name: str
    discord_id: str
    avatar: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BotOwner:
        return cls(
            id=_as_str(data.get("id")),
            name=_as_str(data.get("name")),
            discord_id=_as_str(data.get("discordId") or data.get("discord_id")),
            avatar=_as_opt_str(data.get("avatar")),
        )


@dataclass(frozen=True)
class BotCategory:
    id: str
    name: str
    slug: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BotCategory:
        return cls(
            id=_as_str(data.get("id")),
            name=_as_str(data.get("name")),
            slug=_as_str(data.get("slug")),
        )


@dataclass(frozen=True)
class BotProfile:
    id: str
    client_id: str
    name: str
    avatar: str | None
    avatar_url: str | None
    prefix: str | None
    short_desc: str | None
    server_count: int
    shard_count: int
    is_approved: bool
    is_certified: bool
    is_featured: bool
    owner: BotOwner
    categories: list[BotCategory] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BotProfile:
        owner_raw = data.get("owner")
        owner = (
            BotOwner.from_dict(owner_raw)
            if isinstance(owner_raw, Mapping)
            else BotOwner(id="", name="", discord_id="")
        )
        cats_raw = data.get("categories")
        categories = (
            [BotCategory.from_dict(c) for c in cats_raw if isinstance(c, Mapping)]
            if isinstance(cats_raw, list)
            else []
        )
        return cls(
            id=_as_str(data.get("id")),
            client_id=_as_str(data.get("clientId") or data.get("client_id")),
            name=_as_str(data.get("name")),
            avatar=_as_opt_str(data.get("avatar")),
            avatar_url=_as_opt_str(data.get("avatarUrl") or data.get("avatar_url")),
            prefix=_as_opt_str(data.get("prefix")),
            short_desc=_as_opt_str(data.get("shortDesc") or data.get("short_desc")),
            server_count=_as_int(data.get("serverCount") or data.get("server_count")),
            shard_count=_as_int(data.get("shardCount") or data.get("shard_count")),
            is_approved=_as_bool(data.get("isApproved") or data.get("is_approved")),
            is_certified=_as_bool(data.get("isCertified") or data.get("is_certified")),
            is_featured=_as_bool(data.get("isFeatured") or data.get("is_featured")),
            owner=owner,
            categories=categories,
        )


@dataclass(frozen=True)
class BotVoteStats:
    total: int
    weekly: int
    monthly: int
    today: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BotVoteStats:
        return cls(
            total=_as_int(data.get("total")),
            weekly=_as_int(data.get("weekly")),
            monthly=_as_int(data.get("monthly")),
            today=_as_int(data.get("today")),
        )


@dataclass(frozen=True)
class BotCommand:
    name: str
    description: str
    category: str | None = None
    usage: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BotCommand:
        return cls(
            name=_as_str(data.get("name")),
            description=_as_str(data.get("description")),
            category=_as_opt_str(data.get("category")),
            usage=_as_opt_str(data.get("usage")),
        )

    def to_dict(self) -> dict[str, str]:
        out: dict[str, str] = {
            "name": self.name,
            "description": self.description,
        }
        if self.category is not None:
            out["category"] = self.category
        if self.usage is not None:
            out["usage"] = self.usage
        return out


@dataclass(frozen=True)
class BotProfileData:
    bot: BotProfile
    votes: BotVoteStats
    commands: list[BotCommand] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BotProfileData:
        bot_raw = data.get("bot")
        votes_raw = data.get("votes")
        cmds_raw = data.get("commands")
        return cls(
            bot=BotProfile.from_dict(bot_raw if isinstance(bot_raw, Mapping) else {}),
            votes=BotVoteStats.from_dict(votes_raw if isinstance(votes_raw, Mapping) else {}),
            commands=(
                [BotCommand.from_dict(c) for c in cmds_raw if isinstance(c, Mapping)]
                if isinstance(cmds_raw, list)
                else []
            ),
        )


@dataclass(frozen=True)
class SyncCommandsResult:
    bot_id: str
    client_id: str
    count: int
    updated_at: str
    commands: list[BotCommand] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SyncCommandsResult:
        cmds_raw = data.get("commands")
        return cls(
            bot_id=_as_str(data.get("botId") or data.get("bot_id")),
            client_id=_as_str(data.get("clientId") or data.get("client_id")),
            count=_as_int(data.get("count")),
            updated_at=_as_str(data.get("updatedAt") or data.get("updated_at")),
            commands=(
                [BotCommand.from_dict(c) for c in cmds_raw if isinstance(c, Mapping)]
                if isinstance(cmds_raw, list)
                else []
            ),
        )


@dataclass(frozen=True)
class VoteCheckResult:
    discord_id: str
    user_id: str
    username: str
    has_voted: bool
    voted: Literal[0, 1]
    can_vote: bool
    last_vote_at: str | None
    expires_at: str | None
    remaining_ms: int
    user_total_votes: int
    vote_weight: int | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VoteCheckResult:
        has_voted = _as_bool(data.get("hasVoted") if "hasVoted" in data else data.get("has_voted"))
        voted_raw = data.get("voted")
        voted: Literal[0, 1] = 1 if (voted_raw == 1 or (voted_raw is None and has_voted)) else 0
        return cls(
            discord_id=_as_str(data.get("discordId") or data.get("discord_id")),
            user_id=_as_str(data.get("userId") or data.get("user_id")),
            username=_as_str(data.get("username")),
            has_voted=has_voted,
            voted=voted,
            can_vote=_as_bool(data.get("canVote") if "canVote" in data else data.get("can_vote")),
            last_vote_at=_as_opt_str(data.get("lastVoteAt") or data.get("last_vote_at")),
            expires_at=_as_opt_str(data.get("expiresAt") or data.get("expires_at")),
            remaining_ms=_as_int(data.get("remainingMs") or data.get("remaining_ms")),
            user_total_votes=_as_int(
                data.get("userTotalVotes") or data.get("user_total_votes")
            ),
            vote_weight=_as_opt_int(data.get("voteWeight") or data.get("vote_weight")),
        )


@dataclass(frozen=True)
class UpdateStatsInput:
    server_count: int
    shard_count: int | None = None

    def to_dict(self) -> dict[str, int]:
        payload: dict[str, int] = {"serverCount": self.server_count}
        if self.shard_count is not None:
            payload["shardCount"] = self.shard_count
        return payload


@dataclass(frozen=True)
class UpdateStatsResult:
    bot_id: str
    client_id: str
    name: str
    server_count: int
    shard_count: int
    updated_at: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> UpdateStatsResult:
        return cls(
            bot_id=_as_str(data.get("botId") or data.get("bot_id")),
            client_id=_as_str(data.get("clientId") or data.get("client_id")),
            name=_as_str(data.get("name")),
            server_count=_as_int(data.get("serverCount") or data.get("server_count")),
            shard_count=_as_int(data.get("shardCount") or data.get("shard_count")),
            updated_at=_as_str(data.get("updatedAt") or data.get("updated_at")),
        )


@dataclass(frozen=True)
class DirectoryListOptions:
    page: int | None = None
    limit: int | None = None
    search: str | None = None
    category: str | None = None
    sort: str | None = None
    certified: bool | None = None
    featured: bool | None = None

    def to_query(self) -> dict[str, str | int | bool]:
        query: dict[str, str | int | bool] = {}
        if self.page is not None:
            query["page"] = self.page
        if self.limit is not None:
            query["limit"] = self.limit
        if self.search is not None:
            query["search"] = self.search
        if self.category is not None:
            query["category"] = self.category
        if self.sort is not None:
            query["sort"] = self.sort
        if self.certified is not None:
            query["certified"] = self.certified
        if self.featured is not None:
            query["featured"] = self.featured
        return query


@dataclass(frozen=True)
class PaginatedDirectoryResponse(Generic[T]):
    items: list[T]
    total: int | None = None
    page: int | None = None
    limit: int | None = None
    total_pages: int | None = None


@dataclass(frozen=True)
class PublicBot:
    id: str
    client_id: str
    name: str
    avatar: str | None = None
    avatar_url: str | None = None
    prefix: str | None = None
    short_desc: str | None = None
    long_desc: str | None = None
    server_count: int = 0
    shard_count: int | None = None
    votes_count: int | None = None
    weekly_votes: int | None = None
    monthly_votes: int | None = None
    is_approved: bool | None = None
    is_certified: bool | None = None
    is_featured: bool | None = None
    invite_url: str | None = None
    support_server: str | None = None
    website: str | None = None
    github: str | None = None
    owner: BotOwner | None = None
    categories: list[BotCategory] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PublicBot:
        owner_raw = data.get("owner")
        cats_raw = data.get("categories")
        tags_raw = data.get("tags")
        return cls(
            id=_as_str(data.get("id")),
            client_id=_as_str(data.get("clientId") or data.get("client_id")),
            name=_as_str(data.get("name")),
            avatar=_as_opt_str(data.get("avatar")),
            avatar_url=_as_opt_str(data.get("avatarUrl") or data.get("avatar_url")),
            prefix=_as_opt_str(data.get("prefix")),
            short_desc=_as_opt_str(data.get("shortDesc") or data.get("short_desc")),
            long_desc=_as_opt_str(data.get("longDesc") or data.get("long_desc")),
            server_count=_as_int(data.get("serverCount") or data.get("server_count")),
            shard_count=_as_opt_int(data.get("shardCount") or data.get("shard_count")),
            votes_count=_as_opt_int(data.get("votesCount") or data.get("votes_count")),
            weekly_votes=_as_opt_int(data.get("weeklyVotes") or data.get("weekly_votes")),
            monthly_votes=_as_opt_int(data.get("monthlyVotes") or data.get("monthly_votes")),
            is_approved=_as_opt_bool(
                data.get("isApproved") if "isApproved" in data else data.get("is_approved")
            ),
            is_certified=_as_opt_bool(
                data.get("isCertified") if "isCertified" in data else data.get("is_certified")
            ),
            is_featured=_as_opt_bool(
                data.get("isFeatured") if "isFeatured" in data else data.get("is_featured")
            ),
            invite_url=_as_opt_str(data.get("inviteUrl") or data.get("invite_url")),
            support_server=_as_opt_str(data.get("supportServer") or data.get("support_server")),
            website=_as_opt_str(data.get("website")),
            github=_as_opt_str(data.get("github")),
            owner=BotOwner.from_dict(owner_raw) if isinstance(owner_raw, Mapping) else None,
            categories=(
                [BotCategory.from_dict(c) for c in cats_raw if isinstance(c, Mapping)]
                if isinstance(cats_raw, list)
                else []
            ),
            tags=(
                [str(t) for t in tags_raw if t is not None]
                if isinstance(tags_raw, list)
                else []
            ),
            extra=dict(data),
        )


@dataclass(frozen=True)
class PublicServer:
    id: str
    guild_id: str
    name: str
    icon: str | None = None
    icon_url: str | None = None
    short_desc: str | None = None
    long_desc: str | None = None
    member_count: int | None = None
    votes_count: int | None = None
    weekly_votes: int | None = None
    monthly_votes: int | None = None
    invite_url: str | None = None
    categories: list[BotCategory] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PublicServer:
        cats_raw = data.get("categories")
        tags_raw = data.get("tags")
        return cls(
            id=_as_str(data.get("id")),
            guild_id=_as_str(data.get("guildId") or data.get("guild_id")),
            name=_as_str(data.get("name")),
            icon=_as_opt_str(data.get("icon")),
            icon_url=_as_opt_str(data.get("iconUrl") or data.get("icon_url")),
            short_desc=_as_opt_str(data.get("shortDesc") or data.get("short_desc")),
            long_desc=_as_opt_str(data.get("longDesc") or data.get("long_desc")),
            member_count=_as_opt_int(data.get("memberCount") or data.get("member_count")),
            votes_count=_as_opt_int(data.get("votesCount") or data.get("votes_count")),
            weekly_votes=_as_opt_int(data.get("weeklyVotes") or data.get("weekly_votes")),
            monthly_votes=_as_opt_int(data.get("monthlyVotes") or data.get("monthly_votes")),
            invite_url=_as_opt_str(data.get("inviteUrl") or data.get("invite_url")),
            categories=(
                [BotCategory.from_dict(c) for c in cats_raw if isinstance(c, Mapping)]
                if isinstance(cats_raw, list)
                else []
            ),
            tags=(
                [str(t) for t in tags_raw if t is not None]
                if isinstance(tags_raw, list)
                else []
            ),
            extra=dict(data),
        )


@dataclass(frozen=True)
class WebhookVoter:
    id: str
    discord_id: str
    name: str
    avatar: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WebhookVoter:
        return cls(
            id=_as_str(data.get("id")),
            discord_id=_as_str(data.get("discordId") or data.get("discord_id")),
            name=_as_str(data.get("name")),
            avatar=_as_str(data.get("avatar")),
        )


@dataclass(frozen=True)
class WebhookVoteInfo:
    id: str
    weight: int
    cooldown_expires_at: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WebhookVoteInfo:
        return cls(
            id=_as_str(data.get("id")),
            weight=_as_int(data.get("weight"), default=1),
            cooldown_expires_at=_as_str(
                data.get("cooldownExpiresAt") or data.get("cooldown_expires_at")
            ),
        )


@dataclass(frozen=True)
class WebhookBotTarget:
    id: str
    client_id: str
    name: str
    votes_count: int
    weekly_votes: int
    monthly_votes: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WebhookBotTarget:
        return cls(
            id=_as_str(data.get("id")),
            client_id=_as_str(data.get("clientId") or data.get("client_id")),
            name=_as_str(data.get("name")),
            votes_count=_as_int(data.get("votesCount") or data.get("votes_count")),
            weekly_votes=_as_int(data.get("weeklyVotes") or data.get("weekly_votes")),
            monthly_votes=_as_int(data.get("monthlyVotes") or data.get("monthly_votes")),
        )


@dataclass(frozen=True)
class WebhookServerTarget:
    id: str
    guild_id: str
    name: str
    votes_count: int
    weekly_votes: int
    monthly_votes: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WebhookServerTarget:
        return cls(
            id=_as_str(data.get("id")),
            guild_id=_as_str(data.get("guildId") or data.get("guild_id")),
            name=_as_str(data.get("name")),
            votes_count=_as_int(data.get("votesCount") or data.get("votes_count")),
            weekly_votes=_as_int(data.get("weeklyVotes") or data.get("weekly_votes")),
            monthly_votes=_as_int(data.get("monthlyVotes") or data.get("monthly_votes")),
        )


@dataclass(frozen=True)
class BotVoteWebhookPayload:
    event: Literal["VOTE"]
    type: Literal["BOT_VOTE"]
    bot_id: str
    bot: WebhookBotTarget
    user: WebhookVoter
    vote: WebhookVoteInfo
    timestamp: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> BotVoteWebhookPayload:
        bot_raw = data.get("bot")
        user_raw = data.get("user")
        vote_raw = data.get("vote")
        return cls(
            event="VOTE",
            type="BOT_VOTE",
            bot_id=_as_str(data.get("botId") or data.get("bot_id")),
            bot=WebhookBotTarget.from_dict(bot_raw if isinstance(bot_raw, Mapping) else {}),
            user=WebhookVoter.from_dict(user_raw if isinstance(user_raw, Mapping) else {}),
            vote=WebhookVoteInfo.from_dict(vote_raw if isinstance(vote_raw, Mapping) else {}),
            timestamp=_as_str(data.get("timestamp")),
        )


@dataclass(frozen=True)
class ServerVoteWebhookPayload:
    event: Literal["VOTE"]
    type: Literal["SERVER_VOTE"]
    server_id: str
    server: WebhookServerTarget
    user: WebhookVoter
    vote: WebhookVoteInfo
    timestamp: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ServerVoteWebhookPayload:
        server_raw = data.get("server")
        user_raw = data.get("user")
        vote_raw = data.get("vote")
        return cls(
            event="VOTE",
            type="SERVER_VOTE",
            server_id=_as_str(data.get("serverId") or data.get("server_id")),
            server=WebhookServerTarget.from_dict(
                server_raw if isinstance(server_raw, Mapping) else {}
            ),
            user=WebhookVoter.from_dict(user_raw if isinstance(user_raw, Mapping) else {}),
            vote=WebhookVoteInfo.from_dict(vote_raw if isinstance(vote_raw, Mapping) else {}),
            timestamp=_as_str(data.get("timestamp")),
        )


@dataclass(frozen=True)
class TestWebhookTarget:
    id: str
    name: str
    type: Literal["BOT", "SERVER"]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TestWebhookTarget:
        raw_type = data.get("type")
        target_type: Literal["BOT", "SERVER"] = "SERVER" if raw_type == "SERVER" else "BOT"
        return cls(
            id=_as_str(data.get("id")),
            name=_as_str(data.get("name")),
            type=target_type,
        )


@dataclass(frozen=True)
class TestWebhookPayload:
    event: Literal["TEST"]
    type: Literal["BOT_TEST", "SERVER_TEST"]
    target: TestWebhookTarget
    message: str
    timestamp: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TestWebhookPayload:
        raw_type = data.get("type")
        payload_type: Literal["BOT_TEST", "SERVER_TEST"] = (
            "SERVER_TEST" if raw_type == "SERVER_TEST" else "BOT_TEST"
        )
        target_raw = data.get("target")
        return cls(
            event="TEST",
            type=payload_type,
            target=TestWebhookTarget.from_dict(
                target_raw if isinstance(target_raw, Mapping) else {}
            ),
            message=_as_str(data.get("message")),
            timestamp=_as_str(data.get("timestamp")),
        )


DiscordBotsWebhookPayload = Union[
    BotVoteWebhookPayload,
    ServerVoteWebhookPayload,
    TestWebhookPayload,
]


@dataclass(frozen=True)
class WebhookDeliveryContext:
    verified_by: Literal["hmac-sha256", "authorization"]
    event_header: str | None = None
    delivery_id: str | None = None
    timestamp: str | None = None
    signature: str | None = None


@dataclass(frozen=True)
class WebhookHandleResult:
    ok: bool
    status: int
    body: dict[str, Any]
    payload: DiscordBotsWebhookPayload | None = None
    context: WebhookDeliveryContext | None = None


TPayload_contra = TypeVar(
    "TPayload_contra",
    bound=DiscordBotsWebhookPayload,
    contravariant=True,
)
WebhookListener = Callable[
    [TPayload_contra, WebhookDeliveryContext],
    Union[None, Awaitable[None]],
]
WebhookErrorListener = Callable[
    [Exception, Union[DiscordBotsWebhookPayload, None]],
    Union[None, Awaitable[None]],
]
