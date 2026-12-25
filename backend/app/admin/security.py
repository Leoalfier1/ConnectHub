import hashlib
import logging
import os
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from app.admin import repository_admin

load_dotenv()
logger = logging.getLogger(__name__)

ADMIN_COOKIE_NAME = "connecthub_admin"
ADMIN_CSRF_HEADER = "X-Requested-With"
ADMIN_CSRF_VALUE = "ConnectHub-Admin"
ADMIN_ALLOWED_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
MUTATING_METHODS = {"POST", "PATCH", "DELETE"}

LOGIN_WINDOW_SECONDS = 60
LOGIN_MAX_REQUESTS = 10
FAILED_LOCK_SECONDS = 15 * 60
FAILED_MAX_ATTEMPTS = 5
PROFILE_CACHE_SECONDS = 30
TOKEN_LEEWAY_SECONDS = 10
SOURCE_UPLOAD_WINDOW_SECONDS = 60 * 60
SOURCE_UPLOAD_MAX_REQUESTS = 30
SOURCE_URL_WINDOW_SECONDS = 10 * 60
SOURCE_URL_MAX_REQUESTS = 30
SOURCE_CREATE_WINDOW_SECONDS = 60 * 60
SOURCE_CREATE_MAX_REQUESTS = 10
INDEX_WINDOW_SECONDS = 60 * 60
INDEX_MAX_REQUESTS = 20
PAGE_RENDER_WINDOW_SECONDS = 60 * 60
PAGE_RENDER_MAX_REQUESTS = 240
DECISION_WINDOW_SECONDS = 60 * 60
DECISION_MAX_REQUESTS = 60
REPOSITORY_OVERVIEW_WINDOW_SECONDS = 60 * 60
REPOSITORY_OVERVIEW_MAX_REQUESTS = 240
PUBLISH_WINDOW_SECONDS = 60 * 60
PUBLISH_MAX_REQUESTS = 10

INVALID_CREDENTIALS_MESSAGE = "Incorrect email or password."
NOT_AUTHENTICATED_MESSAGE = "Please sign in."
ADMIN_NOT_CONFIGURED_MESSAGE = "Administrator sign-in is not configured."
TOO_MANY_ATTEMPTS_MESSAGE = "Too many attempts. Please try again in 15 minutes."

_lock = threading.Lock()
_login_ip_requests: defaultdict[str, deque[float]] = defaultdict(deque)
_failed_logins: dict[str, tuple[int, float | None]] = {}
_jti_denylist: dict[str, float] = {}
_profile_cache: dict[str, tuple[float, dict]] = {}
_source_upload_requests: defaultdict[str, deque[float]] = defaultdict(deque)
_source_url_requests: defaultdict[str, deque[float]] = defaultdict(deque)
_source_create_requests: defaultdict[str, deque[float]] = defaultdict(deque)
_index_requests: defaultdict[str, deque[float]] = defaultdict(deque)
_page_render_requests: defaultdict[str, deque[float]] = defaultdict(deque)
_decision_requests: defaultdict[str, deque[float]] = defaultdict(deque)
_repository_overview_requests: defaultdict[str, deque[float]] = defaultdict(deque)
_publish_requests: defaultdict[str, deque[float]] = defaultdict(deque)


def admin_http_exception(
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
    fields: dict[str, str] | None = None,
) -> HTTPException:
    detail = {"code": code, "message": message}
    if fields:
        detail["fields"] = fields
    return HTTPException(status_code=status_code, detail=detail, headers=headers)


def invalid_credentials_exception() -> HTTPException:
    return admin_http_exception(401, "invalid_credentials", INVALID_CREDENTIALS_MESSAGE)


def not_authenticated_exception() -> HTTPException:
    return admin_http_exception(401, "not_authenticated", NOT_AUTHENTICATED_MESSAGE)


def reject_admin(reason: str) -> HTTPException:
    logger.warning("admin auth rejection reason=%s", reason)
    return not_authenticated_exception()


def too_many_attempts_exception() -> HTTPException:
    return admin_http_exception(429, "too_many_attempts", TOO_MANY_ATTEMPTS_MESSAGE)


def enforce_source_rate_limit(admin: dict, kind: str) -> None:
    if kind == "upload":
        buckets = _source_upload_requests
        window = SOURCE_UPLOAD_WINDOW_SECONDS
        maximum = SOURCE_UPLOAD_MAX_REQUESTS
    elif kind == "url":
        buckets = _source_url_requests
        window = SOURCE_URL_WINDOW_SECONDS
        maximum = SOURCE_URL_MAX_REQUESTS
    elif kind == "source_create":
        buckets = _source_create_requests
        window = SOURCE_CREATE_WINDOW_SECONDS
        maximum = SOURCE_CREATE_MAX_REQUESTS
    else:
        return
    key = str(admin.get("user_id") or "anonymous")
    now = time.monotonic()
    with _lock:
        bucket = buckets[key]
        while bucket and now - bucket[0] >= window:
            bucket.popleft()
        if len(bucket) >= maximum:
            raise admin_http_exception(
                429, "rate_limited", "Too many requests. Please try again later."
            )
        bucket.append(now)


def enforce_admin_rate_limit(admin: dict, kind: str) -> None:
    if kind == "publish":
        buckets = _publish_requests
        window = PUBLISH_WINDOW_SECONDS
        maximum = PUBLISH_MAX_REQUESTS
    elif kind == "repository_overview":
        buckets = _repository_overview_requests
        window = REPOSITORY_OVERVIEW_WINDOW_SECONDS
        maximum = REPOSITORY_OVERVIEW_MAX_REQUESTS
    elif kind == "index":
        buckets = _index_requests
        window = INDEX_WINDOW_SECONDS
        maximum = INDEX_MAX_REQUESTS
    elif kind == "page":
        buckets = _page_render_requests
        window = PAGE_RENDER_WINDOW_SECONDS
        maximum = PAGE_RENDER_MAX_REQUESTS
    elif kind == "decision":
        buckets = _decision_requests
        window = DECISION_WINDOW_SECONDS
        maximum = DECISION_MAX_REQUESTS
    else:
        return
    key = str(admin.get("user_id") or "anonymous")
    now = time.monotonic()
    with _lock:
        bucket = buckets[key]
        while bucket and now - bucket[0] >= window:
            bucket.popleft()
        if len(bucket) >= maximum:
            raise admin_http_exception(
                429, "rate_limited", "Too many requests. Please try again later."
            )
        bucket.append(now)


def admin_config_error() -> str | None:
    secret = os.getenv("ADMIN_SESSION_SECRET", "")
    anon_key = os.getenv("SUPABASE_ANON_KEY", "")
    if len(secret) < 32 or not anon_key:
        return ADMIN_NOT_CONFIGURED_MESSAGE
    return None


def _session_secret() -> str:
    return os.getenv("ADMIN_SESSION_SECRET", "")


def _session_hours() -> int:
    raw = os.getenv("ADMIN_SESSION_HOURS", "8")
    try:
        hours = int(raw) if raw else 8
    except ValueError:
        hours = 8
    return max(1, hours)


def _cookie_secure() -> bool:
    return os.getenv("COOKIE_SECURE", "false").strip().lower() in {"1", "true", "yes"}


def _salted_hash(value: str) -> str:
    salt = os.getenv("ADMIN_SESSION_SECRET", "") or "connecthub-admin"
    return hashlib.sha256(f"{salt}:{value}".encode("utf-8")).hexdigest()


def hash_ip(ip: str) -> str:
    return _salted_hash(f"ip:{ip or 'unknown'}")


def hash_email(email: str) -> str:
    return _salted_hash(f"email:{email.strip().lower()}")


def reset_admin_security_state() -> None:
    with _lock:
        _login_ip_requests.clear()
        _failed_logins.clear()
        _jti_denylist.clear()
        _profile_cache.clear()
        _source_upload_requests.clear()
        _source_url_requests.clear()
        _source_create_requests.clear()
        _index_requests.clear()
        _page_render_requests.clear()
        _decision_requests.clear()
        _repository_overview_requests.clear()
        _publish_requests.clear()


def enforce_login_ip_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    key = hash_ip(client_ip)
    now = time.monotonic()
    with _lock:
        bucket = _login_ip_requests[key]
        while bucket and now - bucket[0] >= LOGIN_WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= LOGIN_MAX_REQUESTS:
            retry_after = max(1, int(LOGIN_WINDOW_SECONDS - (now - bucket[0])))
            raise admin_http_exception(
                429,
                "too_many_attempts",
                "Too many sign-in attempts. Please try again shortly.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)


def is_email_locked(email: str) -> bool:
    key = hash_email(email)
    now = time.monotonic()
    with _lock:
        entry = _failed_logins.get(key)
        if entry is None:
            return False
        _, locked_until = entry
        if locked_until is None:
            return False
        if now >= locked_until:
            _failed_logins.pop(key, None)
            return False
        return True


def register_failed_login(email: str) -> bool:
    key = hash_email(email)
    now = time.monotonic()
    with _lock:
        count, locked_until = _failed_logins.get(key, (0, None))
        if locked_until is not None and now >= locked_until:
            count = 0
        count += 1
        if count >= FAILED_MAX_ATTEMPTS:
            _failed_logins[key] = (count, now + FAILED_LOCK_SECONDS)
            return True
        _failed_logins[key] = (count, None)
        return False


def clear_failed_login(email: str) -> None:
    with _lock:
        _failed_logins.pop(hash_email(email), None)


def deny_jti(jti: str, expires_at: float) -> None:
    now = time.time()
    with _lock:
        expired = [key for key, value in _jti_denylist.items() if value <= now]
        for key in expired:
            _jti_denylist.pop(key, None)
        _jti_denylist[jti] = float(expires_at)


def is_jti_denied(jti: str, expires_at: float) -> bool:
    now = time.time()
    with _lock:
        if _jti_denylist.get(jti, 0) <= now:
            _jti_denylist.pop(jti, None)
            return False
        return True


def get_cached_admin_profile(user_id: str) -> dict | None:
    now = time.monotonic()
    with _lock:
        entry = _profile_cache.get(user_id)
        if entry is None:
            return None
        cached_at, profile = entry
        if now - cached_at >= PROFILE_CACHE_SECONDS:
            _profile_cache.pop(user_id, None)
            return None
        return dict(profile)


def set_admin_profile_cache(user_id: str, profile: dict) -> None:
    with _lock:
        _profile_cache[user_id] = (time.monotonic(), dict(profile))


def clear_admin_profile_cache(user_id: str | None = None) -> None:
    with _lock:
        if user_id is None:
            _profile_cache.clear()
        else:
            _profile_cache.pop(user_id, None)


def issue_admin_token(user_id: str) -> tuple[str, dict]:
    secret = _session_secret()
    if len(secret) < 32:
        raise RuntimeError("Admin session secret is not configured.")
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=_session_hours())
    claims = {
        "sub": user_id,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(claims, secret, algorithm="HS256")
    return token, claims


def decode_admin_token_result(token: str) -> tuple[dict | None, str | None]:
    secret = _session_secret()
    if len(secret) < 32:
        return None, "bad_signature"
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            leeway=TOKEN_LEEWAY_SECONDS,
            options={"require": ["sub", "jti", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError:
        return None, "expired"
    except jwt.InvalidSignatureError:
        return None, "bad_signature"
    except jwt.PyJWTError:
        return None, "bad_signature"
    if not isinstance(claims.get("sub"), str) or not isinstance(claims.get("jti"), str):
        return None, "bad_signature"
    if not isinstance(claims.get("iat"), int) or not isinstance(claims.get("exp"), (int, float)):
        return None, "bad_signature"
    return claims, None


def decode_admin_token(token: str) -> dict | None:
    claims, _ = decode_admin_token_result(token)
    return claims


def set_admin_cookie(response: JSONResponse, token: str, max_age: int) -> None:
    response.set_cookie(
        ADMIN_COOKIE_NAME,
        token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        path="/api/admin",
        secure=_cookie_secure(),
    )


def clear_admin_cookie(response: JSONResponse) -> None:
    response.delete_cookie(
        ADMIN_COOKIE_NAME,
        path="/api/admin",
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
    )


def csrf_failure(request: Request) -> JSONResponse | None:
    header = request.headers.get(ADMIN_CSRF_HEADER, "").strip()
    if header != ADMIN_CSRF_VALUE:
        return JSONResponse(
            status_code=403,
            content={"detail": {"code": "csrf_failed", "message": "Request rejected."}},
        )
    origin = request.headers.get("origin")
    if origin is not None and origin not in ADMIN_ALLOWED_ORIGINS:
        return JSONResponse(
            status_code=403,
            content={"detail": {"code": "csrf_failed", "message": "Request rejected."}},
        )
    return None


def require_admin(request: Request) -> dict:
    config_error = admin_config_error()
    if config_error is not None:
        raise admin_http_exception(503, "admin_not_configured", config_error)

    token = request.cookies.get(ADMIN_COOKIE_NAME)
    if not token:
        raise reject_admin("no_cookie")

    claims, decode_reason = decode_admin_token_result(token)
    if claims is None:
        raise reject_admin(decode_reason or "bad_signature")

    jti = claims["jti"]
    if is_jti_denied(jti, float(claims["exp"])):
        raise reject_admin("denylisted")

    user_id = claims["sub"]
    profile = get_cached_admin_profile(user_id)
    if profile is None:
        profile = repository_admin.get_admin_profile(user_id)
        if profile is None:
            raise reject_admin("profile_missing")
        set_admin_profile_cache(user_id, profile)

    if not profile.get("is_active"):
        raise reject_admin("profile_inactive")

    request.state.admin_profile = profile
    request.state.admin_session = claims
    return profile
