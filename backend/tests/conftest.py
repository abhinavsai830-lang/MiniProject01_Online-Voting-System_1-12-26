import os
from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Keep unit tests isolated from developer .env host/env overrides (e.g. TRUSTED_HOSTS=localhost)
# so Starlette TestClient ("testserver") and rate-limit tests behave deterministically.
os.environ["APP_ENV"] = "development"
os.environ["TRUSTED_HOSTS"] = "*"
os.environ["REDIS_URL"] = ""
os.environ["RATE_LIMIT_KEY_SECRET"] = ""
os.environ["AI_ASSISTANT_ENABLED"] = "false"
os.environ["AI_ADMIN_DRAFTING_ENABLED"] = "false"
os.environ["AI_API_KEY"] = ""

from app.core.config import get_settings
from app.models.base import Base

get_settings.cache_clear()


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, expire_on_commit=False)
    with test_session() as session:
        yield session
    engine.dispose()


@pytest.fixture
def ids() -> dict[str, UUID]:
    return {
        "admin": uuid4(),
        "manager": uuid4(),
        "unassigned_manager": uuid4(),
        "voter": uuid4(),
        "auditor": uuid4(),
        "outsider": uuid4(),
        "organization": uuid4(),
        "election": uuid4(),
        "candidate": uuid4(),
        "other_candidate": uuid4(),
    }
