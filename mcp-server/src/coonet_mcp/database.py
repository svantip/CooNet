"""Lazy-initialized async database session factory."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

_session_factory: async_sessionmaker[AsyncSession] | None = None


def init_database(database_url: str) -> async_sessionmaker[AsyncSession]:
    """Create the engine and session factory. Call once before tools are used."""
    global _session_factory
    engine = create_async_engine(database_url, echo=False, pool_size=5, max_overflow=10)
    _session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return _session_factory


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the session factory. Raises if init_database() hasn't been called."""
    if _session_factory is None:
        raise RuntimeError("Database not initialized. Call init_database() first.")
    return _session_factory
