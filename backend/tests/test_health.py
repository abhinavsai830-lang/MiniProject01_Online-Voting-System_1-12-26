from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import main


def test_health_reports_running_api() -> None:
    response = TestClient(main.app).get(
        "/health",
        headers={"Origin": "http://127.0.0.1:5173"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": main.settings.app_name}
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    UUID(response.headers["X-Request-ID"])


def test_readiness_checks_database(monkeypatch) -> None:
    monkeypatch.setattr(main, "check_database", lambda: None)

    response = TestClient(main.app).get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_readiness_fails_when_database_is_unavailable(monkeypatch) -> None:
    def fail_check() -> None:
        raise OperationalError("SELECT 1", {}, RuntimeError("connection refused"))

    monkeypatch.setattr(main, "check_database", fail_check)

    response = TestClient(main.app).get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is unavailable"}
