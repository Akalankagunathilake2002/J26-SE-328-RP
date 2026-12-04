import os
import re
import sys
from collections.abc import AsyncIterator
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config.settings import get_settings
from app.db.base import Base

_VALID_SCHEMA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _prepare_asyncpg_connection(
    db_url: str, db_schema: str | None
) -> tuple[str, dict]:
    """Normalize Neon SSL parameters and bind the PostgreSQL search_path to DB_SCHEMA."""
    connect_args: dict = {}

    if db_url.startswith("postgresql"):
        if db_schema:
            schema = db_schema.strip()
            if not _VALID_SCHEMA_RE.match(schema):
                raise ValueError(f"Invalid DB_SCHEMA value: {schema!r}")
            connect_args["server_settings"] = {"search_path": f"{schema}, public"}

        # Translate libpq-style sslmode query parameter so asyncpg accepts Neon connection strings.
        parts = urlsplit(db_url)
        query_params = parse_qsl(parts.query, keep_blank_values=True)
        filtered_params: list[tuple[str, str]] = []
        for key, value in query_params:
            if key == "sslmode":
                if value in ("require", "verify-ca", "verify-full"):
                    connect_args.setdefault("ssl", "require")
                continue
            filtered_params.append((key, value))

        if len(filtered_params) != len(query_params):
            db_url = urlunsplit(
                (parts.scheme, parts.netloc, parts.path, urlencode(filtered_params), parts.fragment)
            )

    return db_url, connect_args


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    db_url = settings.database_url.strip()
    if not db_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL to the shared Neon skillaro connection string."
        )

    # Prevent test execution from connecting to the development or shared database.
    if "pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"):
        db_name = db_url.split("/")[-1].split("?")[0]
        if db_name in ("readiness_engine_db", "skillaro"):
            raise RuntimeError(
                f"Safety check failed: Attempted to connect to database '{db_name}' "
                "during test execution. Tests must use in-memory mocks or a dedicated test database."
            )

    prepared_url, connect_args = _prepare_asyncpg_connection(db_url, settings.db_schema)
    return create_async_engine(prepared_url, pool_pre_ping=True, connect_args=connect_args)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


async def create_tables(engine: AsyncEngine | None = None) -> None:
    # Registers models on metadata before creating tables
    import app.models  # noqa: F401

    target_engine = engine or get_engine()
    async with target_engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
            await connection.execute(
                text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp";')
            )
        await connection.run_sync(Base.metadata.create_all)


async def dispose_engine() -> None:
    cache_info = getattr(get_engine, "cache_info", None)
    if cache_info is not None and cache_info().currsize == 0:
        return
    engine = get_engine()
    await engine.dispose()
