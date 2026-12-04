import hashlib
import hmac
import math
from dataclasses import dataclass

from fastapi import Request
from redis.asyncio import Redis

from app.core.config import Settings


@dataclass(frozen=True)
class RateLimitPolicy:
    scope: str
    limit: int
    window_seconds: int


class DistributedRateLimiter:
    _INCREMENT_SCRIPT = """
    local count = redis.call('INCR', KEYS[1])
    if count == 1 then
        redis.call('PEXPIRE', KEYS[1], ARGV[1])
    end
    local ttl = redis.call('PTTL', KEYS[1])
    if count > tonumber(ARGV[2]) then
        return {0, ttl}
    end
    return {1, 0}
    """

    def __init__(self, settings: Settings) -> None:
        self._secret = (
            settings.rate_limit_key_secret.get_secret_value().encode()
            if settings.rate_limit_key_secret
            else None
        )
        self._client: Redis | None = (
            Redis.from_url(
                settings.redis_url.get_secret_value(),
                decode_responses=True,
                socket_connect_timeout=1,
                socket_timeout=1,
            )
            if settings.redis_url
            else None
        )

    @staticmethod
    def policy_for(method: str, path: str, api_prefix: str = "/api/v1") -> RateLimitPolicy | None:
        if not path.startswith(f"{api_prefix}/"):
            return None
        if method.upper() == "POST" and path.startswith(f"{api_prefix}/ai/"):
            return RateLimitPolicy("ai-assistant", 15, 60)
        if method.upper() == "POST" and path.endswith("/votes"):
            return RateLimitPolicy("vote", 10, 60)
        if method.upper() == "POST" and "/voters/import" in path:
            return RateLimitPolicy("csv-import", 5, 60)
        if (
            method.upper() in {"POST", "PATCH", "DELETE"}
            and ("/organizations" in path or "/elections" in path)
        ):
            return RateLimitPolicy("administration", 40, 60)
        return None

    @property
    def enabled(self) -> bool:
        return self._client is not None

    async def allow(self, request: Request, policy: RateLimitPolicy) -> tuple[bool, int]:
        if self._client is None or self._secret is None:
            return True, 0

        identity = request.headers.get("authorization") or (
            request.client.host if request.client else "unknown"
        )
        digest = hmac.new(
            self._secret,
            f"{policy.scope}:{identity}".encode(),
            hashlib.sha256,
        ).hexdigest()
        key = f"online-voting:rate-limit:{digest}"
        result = await self._client.eval(
            self._INCREMENT_SCRIPT,
            1,
            key,
            policy.window_seconds * 1000,
            policy.limit,
        )
        if not isinstance(result, (list, tuple)) or len(result) != 2:
            raise RuntimeError("Rate-limit store returned an invalid response")
        allowed = int(result[0]) == 1
        retry_after = max(1, math.ceil(int(result[1]) / 1000)) if not allowed else 0
        return allowed, retry_after

    async def check_ready(self) -> None:
        if self._client is not None:
            await self._client.ping()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
