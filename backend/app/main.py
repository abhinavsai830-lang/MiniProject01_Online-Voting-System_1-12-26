import time
from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging, request_logger
from app.db import check_database
from app.security.rate_limit import DistributedRateLimiter

settings = get_settings()
rate_limiter = DistributedRateLimiter(settings)
configure_logging()


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str


class ReadinessResponse(BaseModel):
    status: Literal["ready"]
    database: Literal["connected"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        yield
    finally:
        await rate_limiter.close()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description=(
        "Institutional election API. Supabase Auth and PostgreSQL must be configured "
        "before protected operations can be used."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization", "X-Request-ID", "Idempotency-Key"],
    expose_headers=["X-Request-ID"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)


@app.middleware("http")
async def log_request(request: Request, call_next: RequestResponseEndpoint) -> Response:
    request_id = str(uuid4())
    request.state.request_id = request_id
    started_at = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    request_logger.info(
        "request.completed",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
        },
    )
    return response


@app.middleware("http")
async def add_security_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )
    if settings.app_env.casefold() == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.middleware("http")
async def enforce_distributed_rate_limits(
    request: Request,
    call_next: RequestResponseEndpoint,
) -> Response:
    policy = rate_limiter.policy_for(request.method, request.url.path, settings.api_v1_prefix)
    if policy is None or not rate_limiter.enabled:
        return await call_next(request)

    try:
        allowed, retry_after = await rate_limiter.allow(request, policy)
    except RedisError:
        request_logger.error(
            "rate_limit.store_unavailable",
            extra={"request_id": getattr(request.state, "request_id", None)},
        )
        if settings.app_env.casefold() == "production":
            return JSONResponse(
                status_code=503,
                content={"detail": "Request protection is temporarily unavailable"},
            )
        return await call_next(request)

    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests"},
            headers={"Retry-After": str(retry_after)},
        )
    return await call_next(request)


app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/health", response_model=HealthResponse, tags=["operations"])
def health() -> HealthResponse:
    return HealthResponse(status="ok", service=settings.app_name)


@app.get("/ready", response_model=ReadinessResponse, tags=["operations"])
async def readiness() -> ReadinessResponse:
    try:
        check_database()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database is unavailable") from exc
    try:
        await rate_limiter.check_ready()
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Request protection is unavailable") from exc
    return ReadinessResponse(status="ready", database="connected")
