from collections.abc import AsyncIterator
from functools import lru_cache
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings

_VALID_SCHEMA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_POSTGRES_SCHEMES = {"postgres", "postgresql", "postgresql+asyncpg", "postgresql+psycopg"}
_SSL_REQUIRE_MODES = {"require", "verify-ca", "verify-full", "prefer"}


def normalize_asyncpg_url(
    raw_url: str, *, db_schema: str | None = None
) -> tuple[str, dict[str, Any], str | None]:
    """Translate libpq-style PostgreSQL URLs into asyncpg-safe URLs and connect_args."""
    schema = db_schema.strip() if db_schema else None
    if schema is not None:
        if not schema:
            schema = None
        elif not _VALID_SCHEMA_RE.match(schema):
            raise ValueError(f"Invalid DB_SCHEMA value: {db_schema!r}")

    parts = urlsplit(raw_url.strip())
    scheme = parts.scheme.lower()
    if scheme not in _POSTGRES_SCHEMES:
        return raw_url, {}, schema

    connect_args: dict[str, Any] = {}
    filtered_params: list[tuple[str, str]] = []
    ssl_mode: str | None = None
    ssl_param: str | None = None

    for key, val in parse_qsl(parts.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered == "sslmode":
            ssl_mode = val.strip().lower()
        elif lowered == "channel_binding":
            # asyncpg rejects libpq's channel_binding keyword argument.
            continue
        elif lowered == "ssl":
            ssl_param = val.strip().lower()
        else:
            filtered_params.append((key, val))

    if ssl_mode in _SSL_REQUIRE_MODES or ssl_param in {"true", "1", "require", "yes"}:
        connect_args["ssl"] = "require"
    elif ssl_mode == "disable" or ssl_param in {"false", "0", "disable", "no"}:
        connect_args["ssl"] = False

    if schema:
        connect_args["server_settings"] = {"search_path": f"{schema}, public"}

    normalized_url = urlunsplit(
        ("postgresql+asyncpg", parts.netloc, parts.path, urlencode(filtered_params), parts.fragment)
    )
    return normalized_url, connect_args, schema


def create_configured_async_engine(
    database_url: str,
    *,
    db_schema: str | None = None,
    **engine_kwargs: Any,
) -> AsyncEngine:
    """Create an AsyncEngine with asyncpg URL normalization and pooled-endpoint search_path support."""
    normalized_url, connect_args, clean_schema = normalize_asyncpg_url(database_url, db_schema=db_schema)
    extra_connect_args = dict(engine_kwargs.pop("connect_args", {}) or {})
    connect_args.update(extra_connect_args)

    engine = create_async_engine(
        normalized_url,
        connect_args=connect_args,
        **engine_kwargs,
    )

    if clean_schema and normalized_url.startswith("postgresql+asyncpg://"):
        # Neon PgBouncer (-pooler) ignores startup server_settings; enforce search_path on connect and begin.
        @sa.event.listens_for(engine.sync_engine, "connect")
        def _set_search_path_on_connect(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute(f"SET search_path TO {clean_schema}, public")
            finally:
                cursor.close()

        @sa.event.listens_for(engine.sync_engine, "begin")
        def _set_local_search_path_on_begin(conn) -> None:
            conn.exec_driver_sql(f"SET LOCAL search_path TO {clean_schema}, public")

    return engine


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if not settings.database_url.strip().lower().startswith("sqlite"):
        kwargs.update(
            pool_size=5,
            max_overflow=10,
            pool_timeout=30,
            pool_recycle=300,
            connect_args={"timeout": 15},
        )
    return create_configured_async_engine(
        settings.database_url,
        db_schema=settings.db_schema,
        **kwargs,
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


async def dispose_engine() -> None:
    await get_engine().dispose()
