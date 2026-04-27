from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "Traffic Finder"
    app_env: str = "development"
    secret_key: str = "dev-secret-key"
    session_secret: str = "dev-session-secret"
    token_encryption_key: str | None = None
    database_url: str | None = None
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://127.0.0.1:8000/auth/google/callback"
    clickup_api_token: str | None = None
    clickup_list_id: str | None = None
    clickup_open_status: str | None = None
    clickup_resolved_status: str | None = None

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @computed_field
    @property
    def effective_database_url(self) -> str:
        return self.database_url or f"sqlite:///{(BASE_DIR / 'traffic_finder.db').as_posix()}"

    @computed_field
    @property
    def google_oauth_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @computed_field
    @property
    def using_sqlite(self) -> bool:
        return self.effective_database_url.startswith("sqlite")

    @computed_field
    @property
    def clickup_enabled(self) -> bool:
        return bool(self.clickup_api_token)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
