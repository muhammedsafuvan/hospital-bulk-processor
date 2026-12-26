from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, overridable through BULK_* environment variables."""

    model_config = SettingsConfigDict(env_prefix="BULK_", env_file=".env", extra="ignore")

    directory_api_base_url: str = "https://hospital-directory.onrender.com"
    request_timeout_seconds: float = Field(default=60.0, gt=0)
    max_concurrency: int = Field(default=20, ge=1)
    max_retries: int = Field(default=3, ge=0)
    max_csv_rows: int = Field(default=20, ge=1)
    max_csv_bytes: int = Field(default=65_536, ge=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
