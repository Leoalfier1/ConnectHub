import logging
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.admin import repository_admin, security
from app.main import app

PROFILE = {
    "user_id": "11111111-1111-1111-1111-111111111111",
    "full_name": "Ana Reyes",
    "role": "administrator",
    "is_active": True,
}
CSRF = {"X-Requested-With": "ConnectHub-Admin"}


@pytest.fixture(autouse=True)
def admin_environment(monkeypatch):
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "a" * 48)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ADMIN_SESSION_HOURS", "8")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setattr(repository_admin, "insert_audit_log", lambda record: None)
    monkeypatch.setattr(
        repository_admin,
        "get_admin_profile",
        lambda user_id: dict(PROFILE) if user_id == PROFILE["user_id"] else None,
    )
    monkeypatch.setattr(
        repository_admin,
        "get_auth_user_email",
        lambda user_id: "ana@example.gov.ph",
    )
    monkeypatch.setattr(
        repository_admin,
        "authenticate_admin",
        lambda email, password: (
            {"id": PROFILE["user_id"], "email": email}
            if email == "ana@example.gov.ph" and password == "correct-password"
            else None
        ),
    )
    security.reset_admin_security_state()
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def login(client, email="ana@example.gov.ph", password="correct-password", headers=None):
    return client.post(
        "/api/admin/auth/login",
        json={"email": email, "password": password},
        headers=CSRF if headers is None else headers,
    )


def test_login_success_sets_httponly_cookie_without_token(client):
    response = login(client)

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "id": PROFILE["user_id"],
        "full_name": "Ana Reyes",
        "email": "ana@example.gov.ph",
        "role": "administrator",
    }
    assert "token" not in body
    assert "access_token" not in body

    set_cookie = response.headers["set-cookie"]
    assert "connecthub_admin=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/admin" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Secure" not in set_cookie
    assert response.headers["cache-control"] == "no-store"


def test_wrong_password_unknown_email_and_non_admin_are_identical(client, monkeypatch):
    wrong_password = login(client, email="wrong@example.gov.ph", password="bad-password")
    unknown_email = login(client, email="unknown@example.gov.ph", password="bad-password")

    monkeypatch.setattr(
        repository_admin,
        "authenticate_admin",
        lambda email, password: {"id": PROFILE["user_id"], "email": email},
    )
    monkeypatch.setattr(repository_admin, "get_admin_profile", lambda user_id: None)
    non_admin = login(client, email="nonadmin@example.gov.ph", password="bad-password")

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert non_admin.status_code == 401
    assert wrong_password.json() == {"detail": {"code": "invalid_credentials", "message": "Incorrect email or password."}}
    assert wrong_password.json() == unknown_email.json() == non_admin.json()


def test_five_failures_lock_email_and_success_resets_counter(client, monkeypatch):
    email = "lock@example.gov.ph"
    for _ in range(4):
        assert login(client, email=email, password="bad-password").status_code == 401

    fifth = login(client, email=email, password="bad-password")
    assert fifth.status_code == 429
    assert fifth.json()["detail"]["code"] == "too_many_attempts"
    assert fifth.json()["detail"]["message"] == "Too many attempts. Please try again in 15 minutes."

    blocked = login(client, email=email, password="correct-password")
    assert blocked.status_code == 429

    security.reset_admin_security_state()
    reset_email = "reset@example.gov.ph"
    for _ in range(4):
        assert login(client, email=reset_email, password="bad-password").status_code == 401

    monkeypatch.setattr(
        repository_admin,
        "authenticate_admin",
        lambda current_email, password: (
            {"id": PROFILE["user_id"], "email": current_email}
            if password == "correct-password"
            else None
        ),
    )
    assert login(client, email=reset_email, password="correct-password").status_code == 200
    assert login(client, email=reset_email, password="bad-password").status_code == 401


def test_ten_login_requests_per_ip_are_limited(client):
    for index in range(10):
        response = login(client, email=f"ip-{index}@example.gov.ph", password="bad-password")
        assert response.status_code == 401

    over_limit = login(client, email="over@example.gov.ph", password="bad-password")
    assert over_limit.status_code == 429
    assert over_limit.json()["detail"]["code"] == "too_many_attempts"


def test_admin_routes_require_session(client):
    responses = [
        client.get("/api/admin/me"),
        client.post("/api/admin/auth/logout", headers=CSRF),
    ]

    for response in responses:
        assert response.status_code == 401
        assert response.json() == {"detail": {"code": "not_authenticated", "message": "Please sign in."}}


def test_rejection_logs_reason_code_only(client, caplog):
    with caplog.at_level(logging.WARNING, logger="app.admin.security"):
        response = client.get("/api/admin/me")

    assert response.status_code == 401
    assert any(record.getMessage() == "admin auth rejection reason=no_cookie" for record in caplog.records)


def test_tampered_expired_and_logged_out_tokens_are_rejected(client):
    response = login(client)
    token = client.cookies.get("connecthub_admin")

    tampered_client = TestClient(app)
    tampered_client.cookies.set("connecthub_admin", token + "tampered")
    assert tampered_client.get("/api/admin/me").status_code == 401

    now = datetime.now(timezone.utc)
    expired = jwt.encode(
        {
            "sub": PROFILE["user_id"],
            "jti": "expired-jti",
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(hours=1)).timestamp()),
        },
        "a" * 48,
        algorithm="HS256",
    )
    expired_client = TestClient(app)
    expired_client.cookies.set("connecthub_admin", expired)
    assert expired_client.get("/api/admin/me").status_code == 401

    assert response.status_code == 200
    assert client.post("/api/admin/auth/logout", headers=CSRF).status_code == 204
    client.cookies.set("connecthub_admin", token)
    assert client.get("/api/admin/me").status_code == 401


def test_csrf_header_and_origin_are_required(client):
    without_header = client.post(
        "/api/admin/auth/login",
        json={"email": "ana@example.gov.ph", "password": "correct-password"},
    )
    assert without_header.status_code == 403
    assert without_header.json()["detail"]["code"] == "csrf_failed"

    disallowed_origin = login(
        client,
        headers={**CSRF, "Origin": "https://example.com"},
    )
    assert disallowed_origin.status_code == 403
    assert disallowed_origin.json()["detail"]["code"] == "csrf_failed"

    allowed_origin = login(
        client,
        headers={**CSRF, "Origin": "http://127.0.0.1:5173"},
    )
    assert allowed_origin.status_code == 200

    assert client.post("/api/admin/auth/logout").status_code == 403


def test_missing_admin_configuration_fails_closed(client, monkeypatch):
    monkeypatch.delenv("ADMIN_SESSION_SECRET", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)

    response = login(client)
    assert response.status_code == 503
    assert response.json() == {
        "detail": {
            "code": "admin_not_configured",
            "message": "Administrator sign-in is not configured.",
        }
    }


def test_audit_records_are_salted_and_never_break_requests(client, monkeypatch):
    records = []
    monkeypatch.setattr(repository_admin, "insert_audit_log", records.append)

    assert login(client).status_code == 200
    assert login(client, email="failed@example.gov.ph", password="bad-password").status_code == 401
    assert client.post("/api/admin/auth/logout", headers=CSRF).status_code == 204

    actions = [record["action"] for record in records]
    assert actions == ["login", "login_failed", "logout"]
    for record in records:
        assert record["ip_hash"]
        assert len(record["ip_hash"]) == 64
        assert "failed@example.gov.ph" not in str(record)
        assert "correct-password" not in str(record)

    def broken_insert(record):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(repository_admin, "insert_audit_log", broken_insert)
    assert login(client).status_code == 200
