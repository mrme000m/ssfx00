"""
Async database engine, session factory, and helpers.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.core.config import settings
from backend.models.db import Base

# Postgres-only configuration
def _create_engine():
    db_url = settings.resolved_database_url
    if not db_url:
        raise RuntimeError(
            "Database URL is not configured. Set POSTGRES_URI/DATABASE_URL for Postgres or SQLITE_DEV_URL for a dev fallback."
        )

    connect_args = {"statement_cache_size": 0} if settings.is_postgres else None
    kwargs = {
        "echo": False,
        "future": True,
    }
    if connect_args:
        kwargs["connect_args"] = connect_args

    return create_async_engine(db_url, **kwargs)

engine = _create_engine()

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def init_db() -> None:
    """Create all tables if they don't exist (dev convenience)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncSession:  # type: ignore[misc]
    """FastAPI dependency that yields an async DB session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session  # type: ignore[misc]
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
