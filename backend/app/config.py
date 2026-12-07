"""Application settings, read from environment variables (prefix DOCINTEL_) or .env."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DOCINTEL_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./docintel.db"

    storage_backend: Literal["local", "azure"] = "local"
    local_storage_dir: str = "./storage"
    azure_storage_connection_string: str | None = None
    # Alternative to a connection string: account URL + managed identity (Azure deployments).
    azure_storage_account_url: str | None = None
    azure_storage_container: str = "documents"

    ocr_engine: Literal["tesseract", "paddle"] = "tesseract"
    ocr_languages: str = "eng"
    # Pages whose native text layer has fewer characters than this are OCR'd.
    ocr_min_native_chars: int = 20
    render_dpi: int = 200
    max_upload_mb: int = 50

    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    anthropic_timeout_s: float = 900.0
    # Extraction context: "ocr" (text only), "multimodal" (page images), "hybrid" (both).
    default_strategy: Literal["ocr", "multimodal", "hybrid"] = "hybrid"
    auto_extract: bool = True
    review_threshold: float = 0.75
    batch_concurrency: int = 4
    max_batch_files: int = 200

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:4200"])


@lru_cache
def get_settings() -> Settings:
    return Settings()
