from pathlib import Path

from alembic.config import Config
from sqlalchemy import inspect

from alembic import command
from app.core.config import get_settings


def test_postgres_migration_upgrades_and_downgrades(
    postgres_test_schema,
    monkeypatch,
) -> None:
    backend_dir = Path(__file__).resolve().parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    monkeypatch.setenv("DATABASE_URL", postgres_test_schema.database_url)
    get_settings.cache_clear()

    try:
        command.upgrade(config, "head")
        table_names = set(
            inspect(postgres_test_schema.engine).get_table_names(
                schema=postgres_test_schema.schema_name
            )
        )
        assert {
            "organizations",
            "profiles",
            "elections",
            "ballots",
            "voter_participation",
            "idempotency_records",
        }.issubset(table_names)

        command.downgrade(config, "base")
        table_names = set(
            inspect(postgres_test_schema.engine).get_table_names(
                schema=postgres_test_schema.schema_name
            )
        )
        assert not {
            "organizations",
            "profiles",
            "elections",
            "ballots",
            "voter_participation",
            "idempotency_records",
        }.intersection(table_names)
    finally:
        get_settings.cache_clear()
