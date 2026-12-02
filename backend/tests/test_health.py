from uuid import UUID

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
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
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["permissions-policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )
    UUID(response.headers["X-Request-ID"])


def test_cors_allows_vote_idempotency_header() -> None:
    response = TestClient(main.app).options(
        "/api/v1/elections/00000000-0000-4000-8000-000000000001/votes",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert "idempotency-key" in response.headers["access-control-allow-headers"].lower()


def test_production_health_response_includes_hsts(monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "app_env", "production")

    response = TestClient(main.app).get("/health")

    assert response.status_code == 200
    assert response.headers["strict-transport-security"] == (
        "max-age=31536000; includeSubDomains"
    )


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


def test_readiness_fails_when_rate_limit_store_is_unavailable(monkeypatch) -> None:
    async def fail_check() -> None:
        raise RedisConnectionError("connection refused")

    monkeypatch.setattr(main, "check_database", lambda: None)
    monkeypatch.setattr(main.rate_limiter, "check_ready", fail_check)

    response = TestClient(main.app).get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Request protection is unavailable"}


def test_vote_rate_limit_returns_retry_after(monkeypatch) -> None:
    policy_for = main.rate_limiter.policy_for

    class BlockedLimiter:
        enabled = True

        @staticmethod
        def policy_for(method: str, path: str, api_prefix: str):
            return policy_for(method, path, api_prefix)

        @staticmethod
        async def allow(_request, _policy):
            return False, 7

    monkeypatch.setattr(main, "rate_limiter", BlockedLimiter())

    response = TestClient(main.app).post(
        "/api/v1/elections/00000000-0000-4000-8000-000000000001/votes"
    )

    assert response.status_code == 429
    assert response.headers["retry-after"] == "7"
    assert response.json() == {"detail": "Too many requests"}


def test_rate_limit_fails_closed_when_redis_is_unavailable(monkeypatch) -> None:
    policy_for = main.rate_limiter.policy_for

    class UnavailableLimiter:
        enabled = True

        @staticmethod
        def policy_for(method: str, path: str, api_prefix: str):
            return policy_for(method, path, api_prefix)

        @staticmethod
        async def allow(_request, _policy):
            raise RedisConnectionError("connection refused")

    monkeypatch.setattr(main.settings, "app_env", "production")
    monkeypatch.setattr(main, "rate_limiter", UnavailableLimiter())

    response = TestClient(main.app).post(
        "/api/v1/elections/00000000-0000-4000-8000-000000000001/votes"
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Request protection is temporarily unavailable"}
