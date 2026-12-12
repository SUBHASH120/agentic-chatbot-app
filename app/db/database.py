# PostgreSQL/pgvector database setup and async SQLAlchemy session factory.
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


# pool_pre_ping detects and replaces stale database connections.
engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    """Base class from which SQLAlchemy conversation and document models inherit."""
    pass


async def get_db():
    """Provide one async database session per FastAPI request and close it afterward."""
    async with SessionLocal() as session:
        yield session


async def init_db():
    """Create the pgvector extension, tables, and indexes if they do not exist."""
    async with engine.begin() as conn:
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")

        await conn.exec_driver_sql("""
            CREATE TABLE IF NOT EXISTS conversations (
                id SERIAL PRIMARY KEY,
                session_id VARCHAR(128) NOT NULL,
                role VARCHAR(16) NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP WITH TIME ZONE
                    DEFAULT timezone('utc', now())
            )
        """)

        await conn.exec_driver_sql("""
            CREATE TABLE IF NOT EXISTS documents (
                id SERIAL PRIMARY KEY,
                source VARCHAR(512) NOT NULL,
                content TEXT NOT NULL,
                embedding vector(1536) NOT NULL
            )
        """)

        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_conversations_session_id "
            "ON conversations (session_id)"
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_documents_source "
            "ON documents (source)"
        )

        # Let SQLAlchemy metadata create any additional mapped tables.
        await conn.run_sync(Base.metadata.create_all)
