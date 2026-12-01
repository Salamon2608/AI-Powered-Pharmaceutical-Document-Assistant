"""PostgreSQL database connection, pgvector detection, and session management."""

from collections.abc import Generator  # Typing for FastAPI generator dependency
import logging
import psycopg  # Low-level PostgreSQL driver used to create the DB if missing
from psycopg import sql  # Safe SQL identifier quoting for CREATE DATABASE
from sqlalchemy import create_engine, text  # SQLAlchemy engine & raw SQL helper
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker  # ORM base & sessions

from app.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all ORM models."""


# Tracks whether the native PostgreSQL pgvector extension is active
PGVECTOR_ENABLED = False


def ensure_database_exists() -> None:
    """Create the target PostgreSQL database if it does not already exist."""
    settings = get_settings()
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        dbname="postgres",
        autocommit=True,
    ) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (settings.db_name,),
            )
            if not cursor.fetchone():
                cursor.execute(
                    sql.SQL("CREATE DATABASE {}").format(
                        sql.Identifier(settings.db_name)
                    )
                )


settings = get_settings()
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_recycle=3600,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Ensure database exists, create tables, enable pgvector if available, and seed users."""
    global PGVECTOR_ENABLED
    ensure_database_exists()
    from app import models  # noqa: F401
    from app.services.auth_service import seed_default_users

    Base.metadata.create_all(bind=engine)

    with engine.begin() as conn:
        # Safely migrate existing tables if upgrading from earlier schema
        conn.execute(
            text(
                "ALTER TABLE documents "
                "ADD COLUMN IF NOT EXISTS access_mode VARCHAR(16) NOT NULL DEFAULT 'all'"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE documents "
                "ADD COLUMN IF NOT EXISTS ocr_used BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE messages "
                "ADD COLUMN IF NOT EXISTS session_id INT NULL "
                "REFERENCES chat_sessions(id) ON DELETE CASCADE"
            )
        )

        # Enable pgvector extension & native vector(3072) column if installed on PostgreSQL
        available = conn.execute(
            text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        ).fetchone()
        if available:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(
                text(
                    "ALTER TABLE document_chunks "
                    "ADD COLUMN IF NOT EXISTS embedding vector(3072)"
                )
            )
            PGVECTOR_ENABLED = True
            logger.info("pgvector extension enabled (native SQL cosine search active).")
        else:
            PGVECTOR_ENABLED = False
            logger.info(
                "pgvector extension not installed on PostgreSQL; using embedding_json fallback."
            )

    db = SessionLocal()
    try:
        seed_default_users(db)
    finally:
        db.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
