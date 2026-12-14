"""Unit tests for auth policy helpers (no DB required)."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.responses import Response

from backend.src.auth import auth_router


class FakeRequest:
    def __init__(self, host: str | None = "10.0.0.1", headers: dict | None = None):
        self.client = SimpleNamespace(host=host) if host else None
        self.headers = Headers(headers or {})


def _assert_400(callable_, match: str) -> None:
    with pytest.raises(HTTPException) as exc_info:
        callable_()
    assert exc_info.value.status_code == 400
    assert match in exc_info.value.detail


# ── Secret key ───────────────────────────────────────────────────────────


def test_known_default_secret_rejected(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "dev-only-secret-change-in-production")
    with pytest.raises(RuntimeError, match="known default"):
        auth_router._load_secret_key()


def test_generated_secret_accepted(monkeypatch):
    secret = "a1b2c3d4" * 8
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    assert auth_router._load_secret_key() == secret


# ── Cookie Secure default ───────────────────────────────────────────────


@pytest.mark.parametrize(
    ("explicit", "env", "expected"),
    [
        (None, "production", True),
        (None, "development", False),
        (None, None, False),
        ("false", "production", False),
        ("true", "development", True),
        ("1", "development", True),
        ("yes", "development", True),
        ("0", "production", False),
    ],
)
def test_resolve_cookie_secure(explicit, env, expected):
    assert auth_router._resolve_cookie_secure(explicit, env) is expected


# ── Credential bounds ───────────────────────────────────────────────────


def test_password_at_minimum_is_accepted():
    auth_router.validate_password("a" * auth_router.MIN_PASSWORD_BYTES)


def test_password_below_minimum_is_rejected():
    _assert_400(
        lambda: auth_router.validate_password(
            "a" * (auth_router.MIN_PASSWORD_BYTES - 1)
        ),
        "at least",
    )


def test_password_above_bcrypt_limit_is_rejected():
    _assert_400(
        lambda: auth_router.validate_password(
            "a" * (auth_router.MAX_PASSWORD_BYTES + 1)
        ),
        "at most",
    )


def test_multibyte_password_is_measured_in_bytes():
    # 30 x 'é' = 60 bytes: under the byte limit even though it is 30 chars.
    auth_router.validate_password("é" * 30)


def test_empty_password_is_rejected():
    _assert_400(lambda: auth_router.validate_password(""), "required")


@pytest.mark.parametrize("username", ["", "  ", "ab", "x" * 65])
def test_invalid_username_rejected(username):
    with pytest.raises(HTTPException) as exc_info:
        auth_router.validate_username(username)
    assert exc_info.value.status_code == 400


def test_valid_username_accepted():
    auth_router.validate_username("admin")


# ── Client IP resolution ────────────────────────────────────────────────


def test_client_ip_uses_socket_address_by_default(monkeypatch):
    monkeypatch.setattr(auth_router, "TRUST_PROXY_HEADERS", False)
    request = FakeRequest(host="192.0.2.10", headers={"x-forwarded-for": "203.0.113.9"})
    assert auth_router._client_ip(request) == "192.0.2.10"


def test_client_ip_uses_first_forwarded_entry_when_trusted(monkeypatch):
    monkeypatch.setattr(auth_router, "TRUST_PROXY_HEADERS", True)
    request = FakeRequest(
        host="192.0.2.10",
        headers={"x-forwarded-for": "203.0.113.9, 192.0.2.10"},
    )
    assert auth_router._client_ip(request) == "203.0.113.9"


def test_client_ip_ignores_blank_forwarded_header(monkeypatch):
    monkeypatch.setattr(auth_router, "TRUST_PROXY_HEADERS", True)
    request = FakeRequest(host="192.0.2.10", headers={"x-forwarded-for": " , "})
    assert auth_router._client_ip(request) == "192.0.2.10"


def test_client_ip_without_socket_address(monkeypatch):
    monkeypatch.setattr(auth_router, "TRUST_PROXY_HEADERS", False)
    assert auth_router._client_ip(FakeRequest(host=None)) == "unknown"
    assert auth_router._client_ip(None) == "unknown"


# ── Login rate limiting ─────────────────────────────────────────────────


def test_rate_limit_falls_back_when_redis_raises(monkeypatch):
    monkeypatch.setattr(auth_router, "LOGIN_RATE_LIMIT_MAX", 10)

    class BrokenClient:
        def pipeline(self):
            raise ConnectionError("redis down")

    monkeypatch.setattr(auth_router, "get_redis_client", lambda: BrokenClient())
    calls = []
    monkeypatch.setattr(
        auth_router,
        "_check_login_rate_limit_in_memory",
        lambda key: calls.append(key),
    )

    auth_router._check_login_rate_limit("203.0.113.9")

    assert calls == ["203.0.113.9"]


# ── Logout robustness ───────────────────────────────────────────────────


def test_logout_without_exp_still_succeeds(monkeypatch):
    token = auth_router.jwt.encode(
        {"sub": "someone", "role": "user"},
        auth_router.SECRET_KEY,
        algorithm=auth_router.ALGORITHM,
    )
    blacklisted: dict[str, str] = {}

    def fake_blacklist(tok: str, expires_at: datetime) -> bool:
        blacklisted["token"] = tok
        blacklisted["expires_at"] = expires_at.isoformat()
        return True

    monkeypatch.setattr(auth_router, "_blacklist_token", fake_blacklist)

    result = auth_router.logout(Response(), token=token, request=None)

    assert result == {"message": "Successfully logged out"}
    assert blacklisted["token"] == token


def test_logout_with_invalid_token_clears_cookie():
    response = Response()
    result = auth_router.logout(response, token="not-a-jwt", request=None)
    assert result == {"message": "Successfully logged out"}
    set_cookie = response.headers["set-cookie"].lower()
    assert "access_token=" in set_cookie
    assert "max-age=0" in set_cookie


def test_logout_survives_redis_failure(monkeypatch):
    token = auth_router.create_access_token("someone", "user")

    class BrokenClient:
        def set(self, *args, **kwargs):
            raise ConnectionError("redis down")

    monkeypatch.setattr(auth_router, "get_redis_client", lambda: BrokenClient())

    result = auth_router.logout(Response(), token=token, request=None)

    assert result == {"message": "Successfully logged out"}


def test_blacklist_token_reports_failure(monkeypatch):
    class BrokenClient:
        def set(self, *args, **kwargs):
            raise ConnectionError("redis down")

    monkeypatch.setattr(auth_router, "get_redis_client", lambda: BrokenClient())
    assert auth_router._blacklist_token("token", datetime.now(timezone.utc)) is False


# ── Required JWT claims ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "claims",
    [
        {"sub": "admin", "role": "admin"},  # no exp
        {"role": "admin", "exp": 9999999999},  # no sub
        {"sub": "admin", "exp": 9999999999},  # no role
    ],
)
def test_get_current_user_requires_core_claims(claims):
    token = auth_router.jwt.encode(
        claims, auth_router.SECRET_KEY, algorithm=auth_router.ALGORITHM
    )
    with pytest.raises(HTTPException) as exc_info:
        auth_router.get_current_user(token=token)
    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "Invalid token"


@patch("backend.src.auth.auth_router._user_exists", return_value=True)
def test_get_current_user_accepts_complete_token(mock_exists):
    token = auth_router.create_access_token("admin", "admin")
    payload = auth_router.get_current_user(token=token)
    assert payload["sub"] == "admin"
    assert payload["role"] == "admin"


@patch("backend.src.auth.auth_router._user_exists", return_value=False)
@patch("backend.src.auth.auth_router.get_redis_client", return_value=None)
def test_get_current_user_rejects_deleted_user(mock_client, mock_exists):
    """API-19: a valid JWT for a deleted account must be rejected."""
    token = auth_router.create_access_token("ghost", "user")
    with pytest.raises(HTTPException) as exc_info:
        auth_router.get_current_user(token=token)
    assert exc_info.value.status_code == 401
    assert "no longer exists" in exc_info.value.detail


@patch(
    "backend.src.auth.auth_router._user_exists",
    side_effect=RuntimeError("db down"),
)
@patch("backend.src.auth.auth_router.get_redis_client", return_value=None)
def test_get_current_user_fails_closed_when_db_unavailable(mock_client, mock_exists):
    """API-19: if the existence check cannot run, fail closed (503)."""
    token = auth_router.create_access_token("admin", "admin")
    with pytest.raises(HTTPException) as exc_info:
        auth_router.get_current_user(token=token)
    assert exc_info.value.status_code == 503
