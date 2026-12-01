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
