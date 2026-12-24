from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # No default on purpose: the app must not start with a guessable signing key.
    secret_key: str = Field(min_length=32)
    database_url: str = "sqlite:///./adda.db"

    access_token_minutes: int = 15
    refresh_token_days: int = 30
    cookie_secure: bool = True

    media_dir: Path = Path("media")
    max_upload_bytes: int = 8 * 1024 * 1024
    max_image_pixels: int = 40_000_000

    auth_attempts_per_minute: int = 10


@lru_cache
def get_settings() -> Settings:
    return Settings()
