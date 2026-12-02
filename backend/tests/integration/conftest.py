import os
from collections.abc import Iterator
from dataclasses import dataclass
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError

from app.models.base import Base


@dataclass(frozen=True)
class PostgreSQLTestSchema:
    engine: Engine
    schema_name: str
    database_url: str


@pytest.fixture(scope="module")
def postgres_test_schema() -> Iterator[PostgreSQLTestSchema]:
    raw_url = os.getenv("TEST_DATABASE_URL")
    if not raw_url or os.getenv("ALLOW_TEST_DATABASE_SCHEMA_CLEANUP") != "1":
        message = (
            "PostgreSQL integration tests require TEST_DATABASE_URL and "
            "ALLOW_TEST_DATABASE_SCHEMA_CLEANUP=1"
        )
        if os.getenv("CI", "").casefold() == "true":
            pytest.fail(message, pytrace=False)
        pytest.skip(message)

    try:
        url = make_url(raw_url)
    except ArgumentError:
        pytest.fail(
            "TEST_DATABASE_URL must be a valid PostgreSQL URL; its value is not displayed",
            pytrace=False,
        )
    if url.drivername != "postgresql+psycopg" or not (url.database or "").endswith("_test"):
        pytest.fail("TEST_DATABASE_URL must use psycopg and target a database ending in _test")

    schema_name = f"voting_test_{uuid4().hex}"
    test_url = url.update_query_dict({"options": f"-csearch_path={schema_name}"})
    admin_engine = create_engine(raw_url, pool_pre_ping=True)
    test_engine: Engine | None = None
    schema_created = False
    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
        schema_created = True
        test_engine = create_engine(test_url, pool_pre_ping=True)
        yield PostgreSQLTestSchema(
            engine=test_engine,
            schema_name=schema_name,
            database_url=test_url.render_as_string(hide_password=False),
        )
    finally:
        if test_engine is not None:
            test_engine.dispose()
        if schema_created:
            with admin_engine.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
        admin_engine.dispose()


@pytest.fixture(scope="module")
def postgres_engine(postgres_test_schema: PostgreSQLTestSchema) -> Engine:
    Base.metadata.create_all(postgres_test_schema.engine)
    return postgres_test_schema.engine
