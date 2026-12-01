from functools import lru_cache
from pathlib import Path
from uuid import UUID

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

PROJECT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    app_name: str = "Online Voting System"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://voting:voting-local-only@localhost:5432/online_voting"
    )
    supabase_url: str | None = None
    supabase_audience: str = "authenticated"
    platform_admin_user_id: UUID | None = None
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8080,http://127.0.0.1:8080"
    )

    model_config = SettingsConfigDict(
        env_file=PROJECT_ENV_FILE,
        extra="ignore",
        hide_input_in_errors=True,
    )

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        if not isinstance(value, str):
            return value

        try:
            url = make_url(value.strip())
        except ArgumentError as exc:
            raise ValueError("DATABASE_URL must be a valid PostgreSQL connection URL") from exc

        if url.drivername in {"postgres", "postgresql"}:
            url = url.set(drivername="postgresql+psycopg")
        if url.drivername != "postgresql+psycopg":
            raise ValueError("DATABASE_URL must use the PostgreSQL psycopg 3 driver")

        hostname = (url.host or "").lower()
        if hostname.endswith((".supabase.com", ".supabase.co")):
            sslmode = url.query.get("sslmode")
            secure_ssl_modes = {"require", "verify-ca", "verify-full"}
            if sslmode is None:
                url = url.update_query_dict({"sslmode": "require"})
            elif not isinstance(sslmode, str) or sslmode.lower() not in secure_ssl_modes:
                raise ValueError("Supabase DATABASE_URL must use sslmode=require or stronger")

        return url.render_as_string(hide_password=False)

    @field_validator("supabase_url", "platform_admin_user_id", mode="before")
    @classmethod
    def normalize_empty_optional_setting(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def supabase_issuer(self) -> str | None:
        if self.supabase_url is None:
            return None
        return f"{self.supabase_url.rstrip('/')}/auth/v1"

    @property
    def supabase_jwks_url(self) -> str | None:
        issuer = self.supabase_issuer
        if issuer is None:
            return None
        return f"{issuer}/.well-known/jwks.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
