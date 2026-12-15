"""Authentication and RBAC router.

Endpoints:
    POST /auth/login          — username + password -> JWT
    GET  /auth/me             — returns current user's info
    POST /auth/register       — create a new user account
    POST /auth/logout         — blacklist current JWT (requires auth)
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Generator

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel

import psycopg2
from psycopg2.extras import RealDictCursor

from backend.src.cache import get_redis_client
from backend.src.database.connection import get_conn, release_conn

logger = logging.getLogger(__name__)

# Config
MIN_SECRET_KEY_BYTES = 32
MIN_PASSWORD_BYTES = 8
MAX_PASSWORD_BYTES = 72  # bcrypt ignores everything after 72 bytes
MIN_USERNAME_CHARS = 3
MAX_USERNAME_CHARS = 64

# Secrets that have shipped in examples/compose files. Several are longer
# than MIN_SECRET_KEY_BYTES, so the length check alone would accept them.
KNOWN_WEAK_JWT_SECRETS = frozenset(
    {
        "dev-only-secret-change-in-production",
        "your-secret-key-here-change-in-production",
        "change-me-change-me-change-me-change-me",
        "super-secret-key-change-in-production",
    }
)

# JWT_SECRET_KEY must be set in production via AWS Secrets Manager


def _load_secret_key() -> str:
    """Returns an HS256-compatible JWT secret key.

    JWT_SECRET_KEY must be set in production via AWS Secrets Manager.
    Raises RuntimeError at module import time if not configured or shorter
    than MIN_SECRET_KEY_BYTES — padding a short secret up would silently
    weaken entropy, so fail fast instead.
    """
    secret_key = os.environ.get("JWT_SECRET_KEY")
    if secret_key is None:
        raise RuntimeError(
            "JWT_SECRET_KEY environment variable is required. "
            "Set it in production via AWS Secrets Manager."
        )
    if secret_key in KNOWN_WEAK_JWT_SECRETS:
        raise RuntimeError(
            "JWT_SECRET_KEY is a known default/example value. Generate a "
            'unique secret, e.g. python -c "import secrets; '
            'print(secrets.token_hex(32))"'
        )
    secret_key_bytes = len(secret_key.encode("utf-8"))
    if secret_key_bytes < MIN_SECRET_KEY_BYTES:
        raise RuntimeError(
            f"JWT_SECRET_KEY must be at least {MIN_SECRET_KEY_BYTES} bytes "
            f"(got {secret_key_bytes}). Set a longer secret in production "
            "via AWS Secrets Manager."
        )
    return secret_key


def _resolve_cookie_secure(explicit: str | None, laad_env: str | None) -> bool:
    """Fail closed: production cookies are Secure unless explicitly disabled.

    An explicit COOKIE_SECURE value always wins (local HTTP testing sets
    false); otherwise production defaults to true and every other environment
    defaults to false.
    """
    if explicit is not None:
        return explicit.strip().lower() in ("true", "1", "yes")
    return (laad_env or "").strip().lower() == "production"


def validate_username(username: str) -> None:
    """Reject empty/oversized usernames before they reach bcrypt/Postgres."""
    if not isinstance(username, str) or not username.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="username is required",
        )
    length = len(username)
    if length < MIN_USERNAME_CHARS or length > MAX_USERNAME_CHARS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"username must be between {MIN_USERNAME_CHARS} and "
                f"{MAX_USERNAME_CHARS} characters"
            ),
        )


def validate_password(password: str, *, field_name: str = "password") -> None:
    """Enforce the bcrypt byte window so long input cannot be silently truncated."""
    if not isinstance(password, str) or not password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} is required",
        )
    length = len(password.encode("utf-8"))
    if length < MIN_PASSWORD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be at least {MIN_PASSWORD_BYTES} characters",
        )
    if length > MAX_PASSWORD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"{field_name} must be at most {MAX_PASSWORD_BYTES} bytes "
                "(bcrypt truncates longer input)"
            ),
        )


SECRET_KEY = _load_secret_key()
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 8

router = APIRouter(prefix="/auth", tags=["auth"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")
_optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)

AUTH_COOKIE_NAME = "access_token"
_RAW_COOKIE_SECURE = os.getenv("COOKIE_SECURE")
COOKIE_SECURE = _resolve_cookie_secure(_RAW_COOKIE_SECURE, os.getenv("LAAD_ENV"))

if (
    os.getenv("LAAD_ENV") == "production"
    and _RAW_COOKIE_SECURE is not None
    and not COOKIE_SECURE
):
    logger.warning(
        "COOKIE_SECURE=false with LAAD_ENV=production — auth cookies will be "
        "sent over plaintext HTTP; this should only be set for local HTTP tests"
    )

# Login rate limiting keys on the client IP. Behind a trusted reverse proxy
# (ALB/nginx) every request would otherwise share the proxy's IP and throttle
# the whole fleet. Trusting X-Forwarded-For is only safe when the proxy
# overwrites it, so this defaults on for production deployments and off
# elsewhere.
_TRUST_PROXY_ENV = os.getenv("TRUST_PROXY_HEADERS")
TRUST_PROXY_HEADERS = (
    _TRUST_PROXY_ENV.strip().lower() in ("true", "1", "yes")
    if _TRUST_PROXY_ENV is not None
    else os.getenv("LAAD_ENV") == "production"
)


def _client_ip(request: Request | None) -> str:
    """Resolve the rate-limit key without letting clients spoof it directly."""
    if request is None:
        return "unknown"
    if TRUST_PROXY_HEADERS:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            # Left-most entry is the original client; proxies append.
            client = forwarded_for.split(",")[0].strip()
            if client:
                return client
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


# Burn-hash for uniform login timing: when the username is unknown we still
# run a bcrypt comparison against this throwaway hash so response latency
# does not reveal whether the account exists. Derived from random bytes at
# import time — it is not a real password and never matches user input.
_DUMMY_HASH = bcrypt.hashpw(secrets.token_bytes(32), bcrypt.gensalt())


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        AUTH_COOKIE_NAME,
        token,
        max_age=ACCESS_TOKEN_EXPIRE_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )


# DB connection dependency
# Guarantees conn.close() is always called, even if the endpoint throws.
def get_db_connection() -> Generator:
    conn = get_conn()
    try:
        yield conn
    finally:
        release_conn(conn)


# Token utilities
def create_access_token(username: str, role: str) -> str:
    """Creates a signed JWT valid for ACCESS_TOKEN_EXPIRE_HOURS."""
    expire = datetime.now(timezone.utc) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    payload = {"sub": username, "role": role, "exp": expire}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def _get_token_hash(token: str) -> str:
    """Generate a SHA256 hash of the JWT for blacklist storage."""
    return hashlib.sha256(token.encode()).hexdigest()


def _is_token_blacklisted(token: str) -> bool:
    """Check if a token is in the Redis blacklist.

    Fail-open on Redis failure is a deliberate availability trade-off: during
    an outage, revoked tokens remain valid until Redis recovers. The short
    token TTL (ACCESS_TOKEN_EXPIRE_HOURS) bounds the exposure window.
    Failures are logged at ERROR (auth_blocklist_fail_open) so they are
    alertable rather than silent.
    """
    client = get_redis_client()
    if client is None:
        logger.error("auth_blocklist_fail_open reason=%s", "redis_unavailable")
        return False
    try:
        token_hash = _get_token_hash(token)
        return bool(client.get(f"blacklist:{token_hash}"))
    except Exception as exc:
        logger.error("auth_blocklist_fail_open reason=%s", exc)
        return False


def _blacklist_token(token: str, expires_at: datetime) -> bool:
    """Add a token to the Redis blacklist with TTL = remaining token expiry.

    Returns False when Redis is unavailable or the write fails, so callers
    can log the degraded revocation without turning logout into a 500.
    """
    client = get_redis_client()
    if client is None:
        logger.error("auth_logout_fail_open reason=redis_unavailable")
        return False
    token_hash = _get_token_hash(token)
    now = datetime.now(timezone.utc)
    ttl_seconds = max(int((expires_at - now).total_seconds()), 60)
    try:
        client.set(f"blacklist:{token_hash}", "1", ex=ttl_seconds)
    except Exception as exc:
        logger.error("auth_logout_fail_open reason=%s", exc)
        return False
    logger.info("Token blacklisted (TTL=%ss)", ttl_seconds)
    return True


# Login brute-force protection: same Redis sorted-set limiter used by the RAG
# router (distributed, with in-memory fallback), keyed per client IP.
# LOGIN_RATE_LIMIT=0 disables it (used by the test suite).
LOGIN_RATE_LIMIT_WINDOW = 60
LOGIN_RATE_LIMIT_MAX = int(os.getenv("LOGIN_RATE_LIMIT", "10"))
_login_attempts: dict[str, list[float]] = defaultdict(list)


def _check_login_rate_limit(client_key: str) -> None:
    """Reject a login when client_key exceeds LOGIN_RATE_LIMIT_MAX per window."""
    if LOGIN_RATE_LIMIT_MAX <= 0:
        return
    client = get_redis_client()
    if client is None:
        return _check_login_rate_limit_in_memory(client_key)

    now = time.time()
    key = f"ratelimit:login:{client_key}"
    try:
        pipe = client.pipeline()
        pipe.zremrangebyscore(key, 0, now - LOGIN_RATE_LIMIT_WINDOW)
        pipe.zadd(key, {f"{now}:{secrets.token_hex(4)}": now})
        pipe.zcard(key)
        pipe.expire(key, LOGIN_RATE_LIMIT_WINDOW + 10)
        request_count = pipe.execute()[2]
    except Exception as exc:
        # A Redis hiccup must not turn login into a 500; fail over to the
        # per-process limiter until Redis recovers.
        logger.error("auth_rate_limit_fallback_to_memory reason=%s", exc)
        return _check_login_rate_limit_in_memory(client_key)
    if request_count > LOGIN_RATE_LIMIT_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many login attempts ({LOGIN_RATE_LIMIT_MAX} per minute). Please wait and try again.",
        )


def _check_login_rate_limit_in_memory(client_key: str) -> None:
    """In-memory login rate-limit fallback when Redis is unavailable."""
    now = time.time()
    attempts = [
        t for t in _login_attempts[client_key] if t > now - LOGIN_RATE_LIMIT_WINDOW
    ]
    if len(attempts) >= LOGIN_RATE_LIMIT_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many login attempts ({LOGIN_RATE_LIMIT_MAX} per minute). Please wait and try again.",
        )
    attempts.append(now)
    _login_attempts[client_key] = attempts


def _int_env_or_default(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        logger.warning("Invalid %s, defaulting to %s", name, default)
        return default


# Expensive authenticated endpoints (analysis queries, analytics timelines)
# get the same sliding-window limiter shape as login/RAG, keyed per user
# (API-33). Default comfortably above dashboard polling (~48/min) while
# capping scripted loops; EXPENSIVE_RATE_LIMIT=0 disables (test suite).
EXPENSIVE_RATE_LIMIT_WINDOW = 60
EXPENSIVE_RATE_LIMIT_MAX = _int_env_or_default("EXPENSIVE_RATE_LIMIT", 120)
_expensive_attempts: dict[str, list[float]] = defaultdict(list)
_expensive_rate_limit_lock = threading.Lock()


def _check_expensive_rate_limit_in_memory(user_key: str) -> None:
    now = time.time()
    cutoff = now - EXPENSIVE_RATE_LIMIT_WINDOW
    with _expensive_rate_limit_lock:
        attempts = [t for t in _expensive_attempts[user_key] if t > cutoff]
        if len(attempts) >= EXPENSIVE_RATE_LIMIT_MAX:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded ({EXPENSIVE_RATE_LIMIT_MAX} requests per minute). Please wait before trying again.",
            )
        attempts.append(now)
        _expensive_attempts[user_key] = attempts


def _check_expensive_rate_limit(user_key: str) -> None:
    """Per-user sliding-window limit for expensive authenticated endpoints."""
    if EXPENSIVE_RATE_LIMIT_MAX <= 0:
        return
    client = get_redis_client()
    if client is None:
        return _check_expensive_rate_limit_in_memory(user_key)
    now = time.time()
    key = f"ratelimit:expensive:{user_key}"
    try:
        pipe = client.pipeline()
        pipe.zremrangebyscore(key, 0, now - EXPENSIVE_RATE_LIMIT_WINDOW)
        pipe.zadd(key, {f"{now}:{secrets.token_hex(4)}": now})
        pipe.zcard(key)
        pipe.expire(key, EXPENSIVE_RATE_LIMIT_WINDOW + 10)
        request_count = pipe.execute()[2]
    except Exception as exc:
        logger.error("expensive_rate_limit_fallback_to_memory reason=%s", exc)
        return _check_expensive_rate_limit_in_memory(user_key)
    if request_count > EXPENSIVE_RATE_LIMIT_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded ({EXPENSIVE_RATE_LIMIT_MAX} requests per minute). Please wait before trying again.",
        )


# Route dependency injectors
def _user_exists(username: str) -> bool:
    """True iff a users row exists for username (one indexed PK lookup)."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM users WHERE username = %s", (username,))
            return cur.fetchone() is not None
    finally:
        release_conn(conn)


def get_current_user(
    token: str | None = Depends(_optional_oauth2_scheme),
    request: Request = None,  # type: ignore[assignment]
) -> dict:
    """Validates JWT and checks blacklist. Returns {'sub': username, 'role': role}.
    Inject with Depends(get_current_user) on any route requiring login.
    Accepts Authorization header first, httpOnly cookie as fallback.
    Token-first signature keeps direct unit-test calls (get_current_user(token))
    working; FastAPI injects both params by type/Depends regardless of order.
    """
    if not isinstance(token, str):
        token = None
    if token is None and request is not None:
        token = request.cookies.get(AUTH_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    try:
        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "role"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired, please log in again",
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )

    if _is_token_blacklisted(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked, please log in again",
        )

    # Deleted-user check (API-19): the JWT role/sub claims are a login-time
    # snapshot valid for ACCESS_TOKEN_EXPIRE_HOURS. One indexed lookup per
    # authenticated request (same pattern as require_admin) ensures a
    # deleted account's token stops working immediately, not just on
    # admin routes. Fail closed if the DB cannot answer.
    try:
        exists = _user_exists(payload["sub"])
    except Exception:
        logger.error("User existence check failed", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        )
    if not exists:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account no longer exists, please log in again",
        )

    return payload


def rate_limit_expensive(
    current_user: dict = Depends(get_current_user),
) -> None:
    """FastAPI dependency: per-user rate limit for heavy endpoints (API-33)."""
    _check_expensive_rate_limit(str(current_user.get("sub", "unknown")))


def require_admin(
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_db_connection),
) -> dict:
    """Raises 403 if the current user is not an admin.
    Inject with Depends(require_admin) on any admin-only route.

    The JWT role claim is a login-time snapshot (valid up to
    ACCESS_TOKEN_EXPIRE_HOURS), so it is only a fast path: before granting
    access we re-read the user's CURRENT role from the DB, which costs one
    indexed primary-key lookup per admin request. Non-admins are rejected
    by the JWT check before any DB round-trip.
    """
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    with conn.cursor() as cur:
        cur.execute(
            "SELECT role FROM users WHERE username = %s", (current_user["sub"],)
        )
        row = cur.fetchone()
    if not row or row[0] != "admin":
        # User deleted or demoted since login — the stale JWT no longer
        # grants admin access.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return current_user


class RegisterRequest(BaseModel):
    username: str
    password: str


# Endpoints
@router.post("/login")
def login(
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    conn=Depends(get_db_connection),
    request: Request = None,  # type: ignore[assignment]
):
    """Standard username/password login. Sets httpOnly cookie + returns a JWT
    (token in body kept for backwards compat with localStorage clients)."""
    _check_login_rate_limit(_client_ip(request))

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT password_hash, role FROM users WHERE username = %s",
            (form.username,),
        )
        row = cur.fetchone()

    if not row:
        # Uniform timing for unknown usernames: burn a bcrypt comparison
        # against the throwaway hash so latency matches the wrong-password
        # path and does not leak account existence.
        bcrypt.checkpw(form.password.encode(), _DUMMY_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    if not bcrypt.checkpw(form.password.encode(), row["password_hash"].encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token = create_access_token(username=form.username, role=row["role"])
    _set_auth_cookie(response, token)
    logger.info(f"Login: '{form.username}' (role={row['role']})")
    return {"access_token": token, "token_type": "bearer", "role": row["role"]}


@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    """Returns the current user's username and role.
    Sarah calls this on page load to determine which UI elements to show.
    """
    return {"username": current_user["sub"], "role": current_user["role"]}


@router.post("/register", status_code=201)
def register(
    request: RegisterRequest,
    conn=Depends(get_db_connection),
    token: str | None = Depends(_optional_oauth2_scheme),
    http_request: Request = None,  # type: ignore[assignment]
):
    """Create a new user account.

    Minimal fields required: `username`, `password`.
    Does not auto-login; returns HTTP 201 on success.

    Requires an admin session by default. Set ALLOW_OPEN_REGISTRATION=true
    (or "1") in the environment to restore open self-service signup. The
    initial admin account is seeded at startup by init_db()
    (seed_default_admin), so operators can always bootstrap.
    """
    if os.getenv("ALLOW_OPEN_REGISTRATION", "false").lower() not in ("true", "1"):
        current_user = get_current_user(token=token, request=http_request)
        require_admin(current_user, conn)
    validate_username(request.username)
    validate_password(request.password)

    # Hash the password and insert the user
    password_hash = bcrypt.hashpw(request.password.encode(), bcrypt.gensalt()).decode()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s) RETURNING id",
                (request.username, password_hash, "user"),
            )
            user_id = cur.fetchone()[0]
        conn.commit()
    except psycopg2.IntegrityError:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="username already exists"
        )
    logger.info(f"New user created: '{request.username}' (id={user_id})")
    return {
        "message": "Account created successfully",
        "username": request.username,
        "id": user_id,
    }


@router.post("/logout")
def logout(
    response: Response,
    token: str | None = Depends(_optional_oauth2_scheme),
    request: Request = None,  # type: ignore[assignment]
):
    """Revoke the current JWT by adding it to the Redis blacklist.

    The token is stored with TTL = remaining token expiry time.
    If Redis is unavailable, the endpoint returns success but logs a warning.
    """
    if not isinstance(token, str):
        token = None
    if token is None and request is not None:
        token = request.cookies.get(AUTH_COOKIE_NAME)
    response.delete_cookie(AUTH_COOKIE_NAME, path="/")
    if not token:
        return {"message": "Successfully logged out"}

    try:
        payload = jwt.decode(
            token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_exp": False}
        )
    except jwt.PyJWTError:
        # A malformed or foreign token cannot be blacklisted, but the cookie
        # is already cleared — logout stays idempotent instead of returning 500.
        logger.warning("Logout with an invalid token; cookie cleared")
        return {"message": "Successfully logged out"}

    # Tokens minted before the exp requirement may lack exp; revoke them for
    # at most one full token lifetime so they cannot outlive the blacklist.
    expires_at = datetime.now(timezone.utc) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    exp = payload.get("exp")
    if isinstance(exp, (int, float)):
        try:
            expires_at = datetime.fromtimestamp(exp, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            pass

    if _blacklist_token(token, expires_at):
        logger.info("Logout: '%s' — token blacklisted", payload.get("sub", "unknown"))
    else:
        logger.warning(
            "Logout: '%s' — cookie cleared but blacklist unavailable",
            payload.get("sub", "unknown"),
        )
    return {"message": "Successfully logged out"}
