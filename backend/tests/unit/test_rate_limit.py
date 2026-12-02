import asyncio

from starlette.requests import Request

from app.core.config import Settings
from app.security.rate_limit import DistributedRateLimiter


class RedisStub:
    def __init__(self, result: list[int]) -> None:
        self.result = result
        self.arguments: tuple[object, ...] | None = None

    async def eval(self, script: str, numkeys: int, *keys_and_args: str | int) -> list[int]:
        self.arguments = (script, numkeys, *keys_and_args)
        return self.result

    async def aclose(self) -> None:
        return None


def make_request(authorization: str | None = None) -> Request:
    headers = []
    if authorization:
        headers.append((b"authorization", authorization.encode()))
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "https",
            "path": "/api/v1/elections/123/votes",
            "raw_path": b"/api/v1/elections/123/votes",
            "query_string": b"",
            "headers": headers,
            "client": ("192.0.2.10", 1234),
            "server": ("api.example.org", 443),
        }
    )


def test_policies_cover_votes_imports_and_administration() -> None:
    assert DistributedRateLimiter.policy_for(
        "POST", "/api/v1/elections/123/votes"
    ).scope == "vote"
    assert DistributedRateLimiter.policy_for(
        "POST", "/api/v1/elections/123/voters/import"
    ).scope == "csv-import"
    assert DistributedRateLimiter.policy_for(
        "PATCH", "/api/v1/organizations/123"
    ).scope == "administration"
    assert DistributedRateLimiter.policy_for("GET", "/api/v1/elections/123") is None


def test_rate_limit_uses_a_keyed_digest_and_returns_retry_after() -> None:
    settings = Settings(
        _env_file=None,
        redis_url="redis://rate-limit.example.org:6379",
        rate_limit_key_secret="local-test-rate-limit-key-material-32-bytes",
    )
    limiter = DistributedRateLimiter(settings)
    client = RedisStub([0, 1200])
    limiter._client = client
    policy = DistributedRateLimiter.policy_for(
        "POST", "/api/v1/elections/123/votes"
    )

    allowed, retry_after = asyncio.run(limiter.allow(make_request("Bearer test-token"), policy))

    assert allowed is False
    assert retry_after == 2
    assert client.arguments is not None
    redis_key = client.arguments[2]
    assert isinstance(redis_key, str)
    assert "test-token" not in redis_key
    assert "192.0.2.10" not in redis_key
