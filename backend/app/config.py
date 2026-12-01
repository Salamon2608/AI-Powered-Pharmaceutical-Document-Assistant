"""Application configuration loaded from environment variables."""

from functools import lru_cache  # Caches Settings instance so .env is read once
from urllib.parse import quote_plus  # Safely URL-encodes DB username/password
from pydantic_settings import BaseSettings, SettingsConfigDict  # Loads .env into typed fields


class Settings(BaseSettings):
    """Runtime settings for Pharmsight backend."""

    # AI provider selection ("gemini" or "openai") and model credentials
    ai_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-2"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    rag_top_k: int = 5

    # PostgreSQL connection parameters
    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_user: str = "postgres"
    db_password: str = ""
    db_name: str = "pharmsight_db"

    # Upload size limit, OCR cap, CORS origin, and JWT signing settings
    max_file_size_mb: int = 10
    max_ocr_pages: int = 15
    frontend_origin: str = "http://localhost:5173"
    jwt_secret_key: str = "dev-pharmsight-secret-change-me"
    jwt_expire_minutes: int = 720

    # Tell Pydantic to read values from backend/.env and ignore unknown keys
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def max_file_size_bytes(self) -> int:
        # Convert megabytes to bytes for upload size validation
        return self.max_file_size_mb * 1024 * 1024

    @property
    def database_url(self) -> str:
        # Build SQLAlchemy PostgreSQL connection URI using psycopg 3
        user = quote_plus(self.db_user)
        password = quote_plus(self.db_password)
        auth = f"{user}:{password}" if self.db_password else user
        return (
            f"postgresql+psycopg://{auth}@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @property
    def is_ai_configured(self) -> bool:
        # Check that the active AI provider has a non-placeholder API key
        provider = self.ai_provider.strip().lower()
        if provider == "openai":
            return bool(self.openai_api_key and not self.openai_api_key.startswith("your_"))
        return bool(self.gemini_api_key and not self.gemini_api_key.startswith("your_"))


@lru_cache
def get_settings() -> Settings:
    # Return cached Settings object (can be overridden in pytest)
    return Settings()
