"""FastAPI application entry point for Pharmsight Document Assistant."""

from contextlib import asynccontextmanager  # Manages startup/shutdown lifecycle
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware  # Allows React frontend to call API
from sqlalchemy import text  # Used for simple SELECT 1 health check

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.routers.auth import router as auth_router
from app.routers.documents import router as documents_router
from app.schemas import HealthResponse

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Initialize PostgreSQL database, tables, and default users on server startup
    try:
        init_db()
        logger.info("PostgreSQL database initialized successfully.")
    except Exception as exc:
        logger.warning(
            "Could not initialize PostgreSQL on startup: %s",
            exc,
        )
    yield  # Application runs while yielded


settings = get_settings()

# Create FastAPI instance with Swagger metadata
app = FastAPI(
    title="Pharmsight AI Document Assistant API",
    version="1.0.0",
    description="Upload pharmaceutical documents, generate summaries, and ask grounded questions.",
    lifespan=lifespan,
)

# Enable CORS for the Vite React dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register authentication and document/Q&A routers
app.include_router(auth_router)
app.include_router(documents_router)


@app.get("/", tags=["health"])
def root() -> dict[str, str]:
    """Root endpoint pointing to API docs and frontend UI."""
    return {
        "message": "Pharmsight API is running.",
        "docs": "/docs",
        "health": "/api/health",
        "frontend": settings.frontend_origin,
    }


@app.get("/api/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    """Check API, AI configuration, and PostgreSQL connectivity."""
    db_status = "connected"
    db = SessionLocal()
    try:
        # Execute lightweight query to verify live DB connection
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "disconnected"
    finally:
        db.close()

    return HealthResponse(
        status="ok",
        ai_provider=settings.ai_provider,
        ai_configured=settings.is_ai_configured,
        database=db_status,
    )
