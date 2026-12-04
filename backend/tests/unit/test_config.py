import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from app.core.config import Settings


def test_normalizes_postgresql_urls_to_psycopg_and_keeps_database_url_secret() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://voting:local-test-password@localhost:5432/online_voting",
    )

    assert settings.database_url.get_secret_value().startswith("postgresql+psycopg://")
    assert "local-test-password" not in repr(settings)


def test_requires_tls_for_supabase_pooler_urls() -> None:
    settings = Settings(
        _env_file=None,
        database_url=(
            "postgresql://postgres.project-ref:local-test-password@"
            "aws-0-region.pooler.supabase.com:5432/postgres"
        ),
    )

    url = make_url(settings.database_url.get_secret_value())
    assert url.drivername == "postgresql+psycopg"
    assert url.query["sslmode"] == "require"


def test_preserves_stronger_supabase_tls_mode() -> None:
    settings = Settings(
        _env_file=None,
        database_url=(
            "postgresql://postgres.project-ref:local-test-password@"
            "db.project-ref.supabase.co:5432/postgres?sslmode=verify-full"
        ),
    )

    url = make_url(settings.database_url.get_secret_value())
    assert url.query["sslmode"] == "verify-full"


def test_rejects_insecure_supabase_tls_mode_without_exposing_credentials() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(
            _env_file=None,
            database_url=(
                "postgresql://postgres.project-ref:local-test-password@"
                "aws-0-region.pooler.supabase.com:5432/postgres?sslmode=disable"
            ),
        )

    assert "local-test-password" not in str(error.value)


def _production_settings(**overrides: str) -> Settings:
    values = {
        "_env_file": None,
        "app_env": "production",
        "supabase_url": "https://project.supabase.co",
        "cors_origins": "https://vote.example.org",
        "trusted_hosts": "api.example.org",
        "redis_url": "rediss://rate-limit.example.org:6380",
        "rate_limit_key_secret": "local-test-rate-limit-key-material-32-bytes",
        "database_url": (
            "postgresql://app@db.example.org:5432/voting?sslmode=verify-full"
        ),
    }
    values.update(overrides)
    return Settings(**values)


def test_accepts_explicit_secure_production_settings() -> None:
    settings = _production_settings()

    assert settings.allowed_origins == ["https://vote.example.org"]
    assert settings.allowed_hosts == ["api.example.org"]


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("supabase_url", "http://project.supabase.co"),
        ("cors_origins", "https://vote.example.org, http://localhost:5173"),
        ("cors_origins", "*"),
        ("cors_origins", "https://vote.example.org/"),
        ("trusted_hosts", "https://api.example.org"),
        ("trusted_hosts", "*.example.org"),
        ("redis_url", "redis://rate-limit.example.org:6379"),
        ("rate_limit_key_secret", "short-key"),
        (
            "database_url",
            "postgresql://app@db.example.org:5432/voting?sslmode=disable",
        ),
        (
            "database_url",
            "postgresql://app@localhost:5432/voting?sslmode=require",
        ),
    ],
)
def test_rejects_unsafe_production_settings(setting: str, value: str) -> None:
    with pytest.raises(ValidationError):
        _production_settings(**{setting: value})


def test_ai_settings_keep_api_key_secret_and_require_https_in_production() -> None:
    settings = Settings(
        _env_file=None,
        ai_assistant_enabled=True,
        ai_api_key="sk-secret-value-123456",
    )
    assert "sk-secret-value-123456" not in repr(settings)

    with pytest.raises(ValidationError):
        _production_settings(
            ai_assistant_enabled="true",
            ai_api_key="sk-secret-value-123456",
            ai_provider_base_url="http://insecure.example.org/v1",
        )
