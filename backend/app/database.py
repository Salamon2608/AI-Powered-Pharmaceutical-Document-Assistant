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


# Tracks whether the native PostgreSQL pgvector extension is active at runtime
PGVECTOR_ENABLED = False


def ensure_database_exists() -> None:
    """Create the target PostgreSQL database if it does not already exist."""
    settings = get_settings()
    # Connect to built-in 'postgres' maintenance DB with autocommit=True (required for CREATE DATABASE)
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        dbname="postgres",
        autocommit=True,
    ) as conn:
        with conn.cursor() as cursor:
            # Query system catalog to check if pharmsight_db already exists
            cursor.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (settings.db_name,),
            )
            if not cursor.fetchone():
                # Safely quote database name and create it
                cursor.execute(
                    sql.SQL("CREATE DATABASE {}").format(
                        sql.Identifier(settings.db_name)
                    )
                )


# Load .env settings and build SQLAlchemy connection pool
settings = get_settings()
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,  # Test idle connections before using them
    pool_recycle=3600,   # Recycle connections every 60 minutes
)
# Factory for creating per-request SQLAlchemy Session objects
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Ensure database exists, create tables, enable pgvector if available, and seed users."""
    global PGVECTOR_ENABLED
    ensure_database_exists()  # Step 1: Create DB if missing
    from app import models  # noqa: F401  # Register all ORM models on Base.metadata
    from app.services.auth_service import seed_default_users

    Base.metadata.create_all(bind=engine)  # Step 2: Create any missing tables

    with engine.begin() as conn:
        # Step 3: Safe idempotent column migrations for existing databases
        conn.execute(
            text(
                "ALTER TABLE users "
                "ADD COLUMN IF NOT EXISTS can_upload BOOLEAN NOT NULL DEFAULT TRUE"
            )
        )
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

        # Step 4: Detect & enable pgvector extension if installed on PostgreSQL server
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
            # Fall back to embedding_json + Python cosine similarity when pgvector is absent
            PGVECTOR_ENABLED = False
            logger.info(
                "pgvector extension not installed on PostgreSQL; using embedding_json fallback."
            )

    # Step 5: Seed default 'admin' and 'user' demo accounts
    db = SessionLocal()
    try:
        seed_default_users(db)
    finally:
        db.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db  # Hand session to route handler
    finally:
        db.close()  # Always release connection back to pool
