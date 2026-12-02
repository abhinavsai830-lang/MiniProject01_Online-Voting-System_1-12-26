from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError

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
            "organization_memberships",
            "elections",
            "election_managers",
            "candidates",
            "election_voters",
            "ballots",
            "voter_participation",
            "idempotency_records",
            "election_results",
            "audit_events",
            "notifications",
        }.issubset(table_names)

        inspector = inspect(postgres_test_schema.engine)
        notification_fks = {
            (tuple(item["constrained_columns"]), item["referred_table"])
            for item in inspector.get_foreign_keys(
                "notifications",
                schema=postgres_test_schema.schema_name,
            )
        }
        assert notification_fks == {
            (("recipient_id",), "profiles"),
            (("organization_id",), "organizations"),
            (("election_id",), "elections"),
        }
        assert {
            item["name"]
            for item in inspector.get_indexes(
                "notifications",
                schema=postgres_test_schema.schema_name,
            )
        } == {
            "ix_notifications_recipient_created",
            "ix_notifications_recipient_read_created",
        }

        event_id = uuid4()
        with postgres_test_schema.engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO audit_events "
                    "(id, event_type, resource_type, metadata, created_at) "
                    "VALUES (:id, 'test.event', 'test', '{}', now())"
                ),
                {"id": event_id},
            )
        for statement in (
            "UPDATE audit_events SET event_type = 'changed' WHERE id = :id",
            "DELETE FROM audit_events WHERE id = :id",
            "TRUNCATE audit_events",
        ):
            with pytest.raises(DBAPIError), postgres_test_schema.engine.begin() as connection:
                connection.execute(text(statement), {"id": event_id})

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
            "audit_events",
            "notifications",
        }.intersection(table_names)
    finally:
        get_settings.cache_clear()
