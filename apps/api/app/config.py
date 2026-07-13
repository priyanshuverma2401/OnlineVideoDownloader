"""Application configuration, loaded from environment / .env file."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "OnlineVideoDownloader API"

    # Comma-separated list of origins allowed to call the API (the Astro BFF).
    allowed_origins: str = "http://localhost:4321,http://localhost:3000"

    # Bound how many yt-dlp/ffmpeg processes run at once (protects CPU/RAM on Render).
    max_concurrent_downloads: int = 4

    # Global per-IP rate limit (requests / minute).
    rate_limit_per_min: int = 30

    # yt-dlp network timeout (seconds).
    request_timeout_sec: int = 60

    # Optional cookies.txt for auth-gated Instagram / Facebook content.
    ytdlp_cookies_file: str | None = None

    # Cap the templated filename length written to the temp dir.
    max_filename_len: int = 80

    def origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
