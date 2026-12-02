from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError

from app.core.config import Settings
from app.main import app
from app.security import auth


@pytest.fixture
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def settings():
    return Settings(supabase_url="https://project.supabase.co")


def make_token(key, *, kid="test-key", **overrides):
    claims = {
        "iss": "https://project.supabase.co/auth/v1",
        "aud": "authenticated",
        "sub": str(uuid4()),
        "exp": datetime.now(UTC) + timedelta(minutes=5),
        "email": "voter@example.test",
    }
    claims.update(overrides)
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def install_signing_key(monkeypatch, key):
    client = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=key.public_key())
    )
    monkeypatch.setattr(auth, "get_jwks_client", lambda _url: client)


def test_verifies_supabase_access_token(monkeypatch, signing_key, settings):
    install_signing_key(monkeypatch, signing_key)
    user_id = uuid4()
    token = make_token(signing_key, sub=str(user_id))

    principal = auth.verify_supabase_access_token(token, settings)

    assert principal.user_id == user_id
    assert principal.email == "voter@example.test"


@pytest.mark.parametrize(
    "claim",
    [
        {"iss": "https://attacker.example/auth/v1"},
        {"aud": "other"},
        {"exp": datetime.now(UTC) - timedelta(minutes=1)},
    ],
)
def test_rejects_invalid_claims(monkeypatch, signing_key, settings, claim):
    install_signing_key(monkeypatch, signing_key)
    token = make_token(signing_key, **claim)

    with pytest.raises(HTTPException) as error:
        auth.verify_supabase_access_token(token, settings)

    assert error.value.status_code == 401
    assert error.value.headers == {"WWW-Authenticate": "Bearer"}


def test_rejects_invalid_signature(monkeypatch, signing_key, settings):
    install_signing_key(monkeypatch, signing_key)
    token = make_token(rsa.generate_private_key(public_exponent=65537, key_size=2048))

    with pytest.raises(HTTPException) as error:
        auth.verify_supabase_access_token(token, settings)

    assert error.value.status_code == 401


def test_rejects_malformed_access_token(settings):
    with pytest.raises(HTTPException) as error:
        auth.verify_supabase_access_token("not-a-jwt", settings)

    assert error.value.status_code == 401
    assert error.value.headers == {"WWW-Authenticate": "Bearer"}


def test_rejects_unsupported_algorithm(monkeypatch, signing_key, settings):
    install_signing_key(monkeypatch, signing_key)
    token = jwt.encode(
        {
            "iss": "https://project.supabase.co/auth/v1",
            "aud": "authenticated",
            "sub": str(uuid4()),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "not-a-signing-key-that-is-at-least-32-bytes",
        algorithm="HS256",
        headers={"kid": "test-key"},
    )

    with pytest.raises(HTTPException) as error:
        auth.verify_supabase_access_token(token, settings)

    assert error.value.status_code == 401


def test_refreshes_jwks_when_signing_key_rotates(monkeypatch, settings):
    old_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rotated_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def as_jwk(key, kid):
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
        return jwk

    jwks_url = settings.supabase_jwks_url
    assert jwks_url is not None
    client = PyJWKClient(jwks_url)
    responses = iter(
        [
            {"keys": [as_jwk(old_key, "old-key")]},
            {"keys": [as_jwk(rotated_key, "rotated-key")]},
        ]
    )
    fetch_count = 0

    def fetch_data():
        nonlocal fetch_count
        fetch_count += 1
        return next(responses)

    monkeypatch.setattr(client, "fetch_data", fetch_data)
    monkeypatch.setattr(auth, "get_jwks_client", lambda _url: client)
    token = make_token(rotated_key, kid="rotated-key")

    principal = auth.verify_supabase_access_token(token, settings)

    assert principal.email == "voter@example.test"
    assert fetch_count == 2


def test_reports_missing_auth_provider_configuration():
    with pytest.raises(HTTPException) as error:
        auth.verify_supabase_access_token("token", Settings(supabase_url=None))

    assert error.value.status_code == 503


def test_reports_jwks_service_unavailable(monkeypatch, settings):
    def fail(_url):
        raise PyJWKClientConnectionError("unavailable")

    monkeypatch.setattr(auth, "get_jwks_client", fail)

    with pytest.raises(HTTPException) as error:
        auth.verify_supabase_access_token("token", settings)

    assert error.value.status_code == 503


def test_protected_profile_route_requires_authentication():
    response = TestClient(app).get("/api/v1/users/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/v1/users/me"),
        ("get", "/api/v1/organizations"),
        ("patch", "/api/v1/organizations/00000000-0000-0000-0000-000000000001"),
        ("get", "/api/v1/elections/00000000-0000-0000-0000-000000000001"),
        ("post", "/api/v1/elections/00000000-0000-0000-0000-000000000001/votes"),
    ],
)
def test_protected_http_routes_reject_missing_bearer_token(method, path):
    response = getattr(TestClient(app), method)(path)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
