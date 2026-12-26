"""Async SQLAlchemy engine, session factory, and schema initialization helpers."""

from collections.abc import AsyncGenerator
from functools import lru_cache
from typing import Any
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

from fastapi import Depends
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings
from app.db.models import Base

_UNSUPPORTED_ASYNCPG_QUERY_KEYS = {"sslmode", "channel_binding", "pgbouncer"}


def _encode_postgres_userinfo(url: str) -> str:
    """Percent-encode unescaped '@' or '#' characters in database credentials safely."""
    if "://" not in url:
        return url
    scheme, rest = url.split("://", 1)
    if "@" not in rest:
        return url
    raw_auth, _, after_at = rest.rpartition("@")
    host_part = after_at
    suffix = ""
    for idx, ch in enumerate(after_at):
        if ch in "/?#":
            host_part = after_at[:idx]
            suffix = after_at[idx:]
            break
    user, sep, pwd = raw_auth.partition(":")
    encoded_user = quote(unquote(user), safe="")
    encoded_auth = f"{encoded_user}:{quote(unquote(pwd), safe='')}" if sep else encoded_user
    return f"{scheme}://{encoded_auth}@{host_part}{suffix}"


def build_async_engine_config(
    raw_url: str,
    *,
    use_null_pool: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Normalize DB URLs (including Supabase Pooler/TLS params) for async SQLAlchemy."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    if url.startswith("sqlite"):
        kwargs: dict[str, Any] = {"future": True}
        if use_null_pool:
            kwargs["poolclass"] = pool.NullPool
        return url, kwargs

    parsed = urlsplit(_encode_postgres_userinfo(url))
    hostname = (parsed.hostname or "").lower()
    raw_query = parse_qsl(parsed.query, keep_blank_values=True)
    query_map = {k.lower(): v for k, v in raw_query}
    filtered_query = [
        (k, v) for k, v in raw_query if k.lower() not in _UNSUPPORTED_ASYNCPG_QUERY_KEYS
    ]
    clean_url = urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urlencode(filtered_query), parsed.fragment)
    )

    connect_args: dict[str, Any] = {}
    sslmode = query_map.get("sslmode", "").lower()
    is_supabase_host = hostname.endswith(".supabase.co") or hostname.endswith(".supabase.com")
    if sslmode in {"require", "verify-ca", "verify-full"} or (
        is_supabase_host and sslmode != "disable"
    ):
        connect_args["ssl"] = "require"

    # Disable asyncpg prepared statement caching when talking to Supavisor / PgBouncer.
    is_pooler = (
        parsed.port == 6543
        or "pooler.supabase" in hostname
        or query_map.get("pgbouncer", "").lower() == "true"
    )
    if is_pooler:
        connect_args["statement_cache_size"] = 0
        connect_args["prepared_statement_cache_size"] = 0

    engine_kwargs: dict[str, Any] = {
        "future": True,
        "pool_pre_ping": True,
        "connect_args": connect_args,
    }
    if use_null_pool:
        engine_kwargs["poolclass"] = pool.NullPool
    else:
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 5
    return clean_url, engine_kwargs


@lru_cache(maxsize=4)
def get_engine(database_url: str) -> AsyncEngine:
    """Create and cache AsyncEngine for the given connection string."""
    clean_url, engine_kwargs = build_async_engine_config(database_url)
    return create_async_engine(clean_url, **engine_kwargs)


def get_session_factory(database_url: str | None = None) -> async_sessionmaker[AsyncSession]:
    """Return an async session maker bound to the configured database URL."""
    url = database_url or get_settings().database_url
    return async_sessionmaker(get_engine(url), expire_on_commit=False)


async def get_db_session(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a scoped AsyncSession."""
    factory = get_session_factory(settings.database_url)
    async with factory() as session:
        yield session


async def init_db(database_url: str | None = None) -> None:
    """Create schema tables for local development or test fixtures."""
    url = database_url or get_settings().database_url
    engine = get_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
