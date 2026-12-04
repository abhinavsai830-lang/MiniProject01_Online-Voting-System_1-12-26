from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import SecretStr, field_validator, model_validator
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
    redis_url: SecretStr | None = None
    rate_limit_key_secret: SecretStr | None = None
    trusted_hosts: str = "*"
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8080,http://127.0.0.1:8080"
    )
    ai_assistant_enabled: bool = False
    ai_admin_drafting_enabled: bool = False
    ai_api_key: SecretStr | None = None
    ai_model: str = "gpt-4o-mini"
    ai_provider_base_url: str = "https://api.openai.com/v1"
    ai_timeout_seconds: float = 12.0
    ai_max_tokens: int = 500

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

    @field_validator(
        "supabase_url",
        "platform_admin_user_id",
        "redis_url",
        "rate_limit_key_secret",
        "ai_api_key",
        mode="before",
    )
    @classmethod
    def normalize_empty_optional_setting(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("ai_timeout_seconds")
    @classmethod
    def validate_ai_timeout(cls, value: float) -> float:
        if not 1.0 <= value <= 30.0:
            raise ValueError("AI_TIMEOUT_SECONDS must be between 1 and 30")
        return value

    @field_validator("ai_max_tokens")
    @classmethod
    def validate_ai_max_tokens(cls, value: int) -> int:
        if not 64 <= value <= 2000:
            raise ValueError("AI_MAX_TOKENS must be between 64 and 2000")
        return value

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_hosts(self) -> list[str]:
        return [host.strip() for host in self.trusted_hosts.split(",") if host.strip()]

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.redis_url and (
            self.rate_limit_key_secret is None
            or len(self.rate_limit_key_secret.get_secret_value()) < 32
        ):
            raise ValueError("REDIS_URL requires a RATE_LIMIT_KEY_SECRET of at least 32 characters")

        if self.app_env.casefold() != "production":
            return self

        supabase_url = urlsplit(self.supabase_url or "")
        if (
            supabase_url.scheme != "https"
            or not supabase_url.hostname
            or supabase_url.username
            or supabase_url.password
            or supabase_url.path not in {"", "/"}
            or supabase_url.query
            or supabase_url.fragment
        ):
            raise ValueError("Production requires an HTTPS SUPABASE_URL")
        if not self.allowed_origins or any(
            not self._is_secure_origin(origin) for origin in self.allowed_origins
        ):
            raise ValueError("Production requires explicit HTTPS CORS_ORIGINS")
        if not self.allowed_hosts or any(
            not self._is_valid_trusted_host(host) for host in self.allowed_hosts
        ):
            raise ValueError("Production requires explicit TRUSTED_HOSTS")
        if self.redis_url is None:
            raise ValueError("Production requires REDIS_URL for distributed rate limiting")
        redis_url = urlsplit(self.redis_url.get_secret_value())
        if redis_url.scheme != "rediss" or not redis_url.hostname:
            raise ValueError("Production REDIS_URL must use TLS")
        if (
            self.rate_limit_key_secret is None
            or len(self.rate_limit_key_secret.get_secret_value()) < 32
        ):
            raise ValueError("Production requires a RATE_LIMIT_KEY_SECRET of at least 32 characters")

        database_url = make_url(self.database_url.get_secret_value())
        database_host = (database_url.host or "").casefold()
        if not database_host or database_host in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Production DATABASE_URL must use a remote PostgreSQL host")
        sslmode = database_url.query.get("sslmode")
        if not isinstance(sslmode, str) or sslmode.casefold() not in {
            "require",
            "verify-ca",
            "verify-full",
        }:
            raise ValueError("Production DATABASE_URL must require TLS")

        if self.ai_assistant_enabled and self.ai_api_key is not None:
            ai_url = urlsplit(self.ai_provider_base_url.strip())
            if (
                ai_url.scheme != "https"
                or not ai_url.hostname
                or ai_url.username
                or ai_url.password
                or ai_url.query
                or ai_url.fragment
            ):
                raise ValueError("Production AI_PROVIDER_BASE_URL must use HTTPS without credentials")
        return self

    @staticmethod
    def _is_secure_origin(origin: str) -> bool:
        parsed = urlsplit(origin)
        return (
            parsed.scheme == "https"
            and parsed.hostname is not None
            and parsed.username is None
            and parsed.password is None
            and not parsed.path
            and not parsed.query
            and not parsed.fragment
        )

    @staticmethod
    def _is_valid_trusted_host(host: str) -> bool:
        parsed = urlsplit(f"//{host}")
        return (
            "*" not in host
            and parsed.hostname is not None
            and parsed.username is None
            and parsed.password is None
            and not parsed.path
            and not parsed.query
            and not parsed.fragment
        )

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
