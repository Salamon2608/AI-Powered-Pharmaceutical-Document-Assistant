"""PostgreSQL database connection and session management."""

from collections.abc import Generator  # Typing for FastAPI generator dependency
import psycopg  # Low-level PostgreSQL driver used to create the DB if missing
from psycopg import sql  # Safe SQL identifier quoting for CREATE DATABASE
from sqlalchemy import create_engine, text  # SQLAlchemy engine & raw SQL helper
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker  # ORM base & sessions

from app.config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all ORM models."""


def ensure_database_exists() -> None:
    """Create the target PostgreSQL database if it does not already exist."""
    settings = get_settings()
    # Connect to the built-in 'postgres' maintenance DB with autocommit enabled
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        dbname="postgres",
        autocommit=True,
    ) as conn:
        with conn.cursor() as cursor:
            # Check pg_database catalog to see if our app database already exists
            cursor.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (settings.db_name,),
            )
            if not cursor.fetchone():
                # Safely create the database if missing
                cursor.execute(
                    sql.SQL("CREATE DATABASE {}").format(
                        sql.Identifier(settings.db_name)
                    )
                )


# Load settings and create the SQLAlchemy connection pool
settings = get_settings()
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,  # Verify connections before using them from the pool
    pool_recycle=3600,   # Recycle connections every hour
)
# Factory for creating per-request database sessions
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Ensure database exists, create tables, migrate columns, and seed default RBAC users."""
    ensure_database_exists()
    from app import models  # Import models so Base.metadata knows all tables
    from app.services.auth_service import seed_default_users

    # Create any missing tables (users, documents, chat_sessions, messages)
    Base.metadata.create_all(bind=engine)

    # Safely add session_id and access_mode to existing tables if upgrading
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE documents "
                "ADD COLUMN IF NOT EXISTS access_mode VARCHAR(16) NOT NULL DEFAULT 'all'"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE messages "
                "ADD COLUMN IF NOT EXISTS session_id INT NULL "
                "REFERENCES chat_sessions(id) ON DELETE CASCADE"
            )
        )

    # Seed default admin and user demo accounts if they don't exist yet
    db = SessionLocal()
    try:
        seed_default_users(db)
    finally:
        db.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db  # Provide session to the route handler
    finally:
        db.close()  # Always close session after request completes
