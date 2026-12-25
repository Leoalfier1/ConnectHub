import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.admin import repository_admin, security
from app.admin.repository import service
from app.admin.repository import router as repository_router
from app.main import app
from app.services import repository

PROFILE = {
    "user_id": "11111111-1111-1111-1111-111111111111",
    "full_name": "Ana Reyes",
    "role": "administrator",
    "is_active": True,
}
CSRF = {"X-Requested-With": "ConnectHub-Admin"}
SERVICE_ID = "33333333-3333-3333-3333-333333333333"
LIVE_ID = "44444444-4444-4444-4444-444444444444"
NEW_ID = "55555555-5555-5555-5555-555555555555"
NEW_VERSION_ID = "66666666-6666-6666-6666-666666666666"
OLD_DOCUMENT_ID = "77777777-7777-7777-7777-777777777777"
REQUEST_ID = "88888888-8888-8888-8888-888888888888"

LIVE_ROW = {
    "id": LIVE_ID,
    "major": 2,
    "minor": 2,
    "label": "v2.2",
    "status": "live",
    "published_at": "2026-11-01T09:00:00+08:00",
    "published_by_name": "Maria Santos",
    "passages_count": 6776,
    "sources_count": 111,
    "summary": "12 new / 4 retired passages; 3 sources",
    "is_demo": False,
}
CANDIDATE = {
    "id": NEW_ID,
    "title": "Business Permit Applicant Guide v2",
    "service_id": SERVICE_ID,
    "doc_category": "applicant_guide",
    "replaces_document_id": None,
    "wizard_step": 5,
    "validity_until": "2027-12-31",
    "effective_date": "2026-01-01",
    "source_url": None,
    "office_code": "L&P",
    "service_fields": {},
    "updated_at": "2026-11-17T09:42:00+08:00",
    "status": "approved",
    "published_at": None,
}
PUBLISHED = {
    "id": OLD_DOCUMENT_ID,
    "title": "Business Permit Applicant Guide",
    "service_id": "99999999-9999-9999-9999-999999999999",
    "doc_category": "applicant_guide",
    "replaces_document_id": None,
    "wizard_step": 5,
    "validity_until": "2027-12-31",
    "effective_date": "2026-01-01",
    "source_url": None,
    "office_code": "L&P",
    "service_fields": {},
    "updated_at": "2026-10-01T09:00:00+08:00",
    "status": "approved",
    "published_at": "2026-10-02T09:00:00+08:00",
}
VERSION_DETAIL = {
    "id": NEW_VERSION_ID,
    "label": "v2.3",
    "status": "live",
    "published_at": "2026-11-19T09:00:00+08:00",
    "published_by_name": "Ana Reyes",
    "new_passages": 64,
    "retired_passages": 0,
    "passages": 6840,
    "sources": 112,
    "summary": "64 new / 0 retired passages; 1 sources",
    "items": [
        {
            "document_id": NEW_ID,
            "title": CANDIDATE["title"],
            "display_title": "Business Permit Applicant Guide · v2",
            "action": "added",
            "passages": 64,
            "doc_category": "applicant_guide",
        }
    ],
}
RPC_RESULT = {
    "version_id": NEW_VERSION_ID,
    "label": "v2.3",
    "new_passages": 64,
    "retired_passages": 0,
    "sources": 112,
    "already_applied": False,
    "items": VERSION_DETAIL["items"],
}
HISTORY = [
    {
        "id": LIVE_ID,
        "label": "v2.2",
        "status": "live",
        "published_at": LIVE_ROW["published_at"],
        "passages_count": 6776,
        "sources_count": 111,
        "summary": LIVE_ROW["summary"],
        "is_demo": False,
    },
    {
        "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "label": "v2.1",
        "status": "superseded",
        "published_at": "2026-09-01T09:00:00+08:00",
        "passages_count": 6710,
        "sources_count": 109,
        "summary": "18 new / 2 retired passages; 2 sources",
        "is_demo": False,
    },
]
HEALTH = {
    "published_without_passages": 0,
    "unembedded": 0,
    "wrong_dimension": 0,
    "duplicate_published": 0,
    "expired_published": 0,
}
STATS = {
    "total_documents": 128,
    "services_with_documents": 12,
    "pending": 8,
    "approved": 112,
    "recently_updated": 14,
    "answered": 842,
    "limitations": 158,
    "unsupported": 3,
    "has_sample_data": True,
}
DOCUMENT_DETAIL = {
    "id": NEW_ID,
    "title": CANDIDATE["title"],
    "doc_type": "pdf",
    "service": {"id": SERVICE_ID, "name": "Business Permit", "short_name": "Business permit"},
    "office": {"code": "L&P", "name": "Licensing & Permits Division"},
    "source_type": "upload",
    "source_url": None,
    "status": "approved",
    "is_sample": False,
    "description": "",
    "effective_date": "2026-01-01",
    "validity_until": "2027-12-31",
    "created_at": "2026-01-01T08:00:00+00:00",
    "updated_at": CANDIDATE["updated_at"],
    "passages_count": 64,
    "history": [],
    "publication": None,
}


def chunks_for(document_id: str, count: int) -> list[dict]:
    return [
        {
            "id": f"{document_id}-{index}",
            "document_id": document_id,
            "content": f"Evidence passage {index}",
            "section": "Requirements",
            "page_number": 1,
            "position": index,
            "content_sha256": f"sha-{index}",
        }
        for index in range(count)
    ]


@pytest.fixture(autouse=True)
def admin_environment(monkeypatch):
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "c" * 48)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ADMIN_SESSION_HOURS", "8")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("APP_ENV", "development")

    state = {
        "candidates": [dict(CANDIDATE)],
        "published": [dict(PUBLISHED)],
        "chunks": {NEW_ID: chunks_for(NEW_ID, 64), OLD_DOCUMENT_ID: chunks_for(OLD_DOCUMENT_ID, 48)},
        "runs": {
            NEW_ID: {
                "status": "completed",
                "is_stub": False,
                "embedding_model": "text-embedding-3-small",
                "embedding_dimensions": 1536,
                "chunk_count": 64,
                "fingerprint": "fp-v1",
                "completed_at": "2026-11-18T10:00:00+08:00",
            }
        },
        "live": dict(LIVE_ROW),
        "counts": {"sources": 111, "passages": 6776},
        "health": dict(HEALTH),
        "history": [dict(row) for row in HISTORY],
        "version_detail": dict(VERSION_DETAIL),
        "rpc_calls": [],
        "rpc_result": dict(RPC_RESULT),
        "rpc_error": None,
        "already_applied": False,
        "existing_request": None,
        "audit": [],
        "cache_clears": [],
        "real_clear": repository.clear_repository_caches,
        "activity": [],
        "document_detail": dict(DOCUMENT_DETAIL),
    }

    def fake_rpc(params):
        state["rpc_calls"].append(params)
        if state["rpc_error"] is not None:
            raise state["rpc_error"]
        result = dict(state["rpc_result"])
        result["already_applied"] = state["already_applied"]
        return result

    monkeypatch.setattr(
        repository_admin,
        "authenticate_admin",
        lambda email, password: (
            {"id": PROFILE["user_id"], "email": email}
            if email == "ana@example.gov.ph" and password == "correct-password"
            else None
        ),
    )
    monkeypatch.setattr(repository_admin, "get_admin_profile", lambda user_id: dict(PROFILE))
    monkeypatch.setattr(
        repository_admin, "get_auth_user_email", lambda user_id: "ana@example.gov.ph"
    )
    monkeypatch.setattr(repository_admin, "insert_audit_log", state["audit"].append)
    monkeypatch.setattr(repository_admin, "get_dashboard_stats", lambda days: dict(STATS))
    monkeypatch.setattr(
        repository_admin, "get_recent_activity", lambda limit: list(state["activity"][:limit])
    )
    monkeypatch.setattr(
        repository_admin,
        "get_live_repository_version",
        lambda: dict(state["live"]) if state["live"] else None,
    )
    monkeypatch.setattr(
        repository_admin, "get_repository_counts", lambda today: dict(state["counts"])
    )
    monkeypatch.setattr(
        repository_admin, "get_repository_health", lambda today: dict(state["health"])
    )
    monkeypatch.setattr(
        repository_admin,
        "get_repository_plan_documents",
        lambda: ([dict(item) for item in state["candidates"]], [dict(item) for item in state["published"]]),
    )
    monkeypatch.setattr(repository_admin, "get_source_extraction", lambda document_id: None)
    monkeypatch.setattr(repository_admin, "get_document_clean_text", lambda document_id: None)
    monkeypatch.setattr(
        repository_admin,
        "get_repository_chunks",
        lambda document_ids: ({key: list(value) for key, value in state["chunks"].items()}, set()),
    )
    monkeypatch.setattr(
        repository_admin, "get_repository_index_runs", lambda document_ids: dict(state["runs"])
    )
    monkeypatch.setattr(
        repository_admin,
        "get_repository_versions",
        lambda limit, offset: (
            [dict(row) for row in state["history"][offset : offset + limit]],
            len(state["history"]),
        ),
    )
    monkeypatch.setattr(
        repository_admin,
        "get_repository_version",
        lambda version_id: (
            dict(state["version_detail"])
            if version_id == NEW_VERSION_ID
            else None
        ),
    )
    monkeypatch.setattr(
        repository_admin,
        "get_repository_version_by_request_id",
        lambda request_id: (
            dict(state["version_detail"])
            if state["existing_request"] == request_id
            else None
        ),
    )
    monkeypatch.setattr(repository_admin, "call_admin_publish_repository", fake_rpc)
    monkeypatch.setattr(repository_admin, "repository_has_sample_data", lambda: True)
    monkeypatch.setattr(
        repository_admin,
        "get_admin_document_detail",
        lambda document_id: dict(state["document_detail"]) if document_id == NEW_ID else None,
    )
    monkeypatch.setattr(
        service,
        "evaluate_index_freshness",
        lambda document, chunks, **kwargs: {
            "fingerprint": "fp-v1",
            "index_fingerprint": "fp-v1",
            "fresh": True,
            "stale": False,
            "stale_components": [],
            "clean_text_stale": False,
        },
    )
    monkeypatch.setattr(
        repository_router,
        "write_audit",
        lambda admin, action, **kwargs: state["audit"].append({"action": action, **kwargs}),
    )
    monkeypatch.setattr(
        repository, "clear_repository_caches", lambda: state["cache_clears"].append(True)
    )

    security.reset_admin_security_state()
    yield state
    security.reset_admin_security_state()


@pytest.fixture
def state(admin_environment):
    return admin_environment


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def login(client):
    response = client.post(
        "/api/admin/auth/login",
        json={"email": "ana@example.gov.ph", "password": "correct-password"},
        headers=CSRF,
    )
    assert response.status_code == 200


def overview_token(client) -> str:
    response = client.get("/api/admin/repository")
    assert response.status_code == 200
    return response.json()["plan"]["plan_token"]


def publish_payload(token: str, request_id: str | None = None) -> dict:
    return {
        "plan_token": token,
        "client_request_id": request_id or str(uuid.uuid4()),
    }


def test_repository_endpoints_require_admin(client):
    assert client.get("/api/admin/repository").status_code == 401
    assert client.get("/api/admin/repository/history").status_code == 401
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload("token"),
    )
    assert response.status_code == 403
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload("token"),
        headers=CSRF,
    )
    assert response.status_code == 401


def test_overview_returns_live_health_drift_plan_history_and_no_store(client):
    login(client)
    response = client.get("/api/admin/repository")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["live"]["label"] == "v2.2"
    assert body["live"]["passages"] == 6776
    assert body["live"]["sources"] == 111
    assert body["health"]["status"] == "healthy"
    assert [check["key"] for check in body["health"]["checks"]] == [
        "passages_present",
        "vectors_present",
        "vector_dimension",
        "no_duplicates",
        "validity",
    ]
    assert body["drift"] == {"changed": False, "passages_delta": 0, "sources_delta": 0}
    assert body["plan"]["ready_count"] == 1
    assert body["plan"]["next"] == {"label": "v2.3", "passages": 6840, "sources": 112}
    assert [item["label"] for item in body["history"]] == ["v2.2", "v2.1"]
    assert body["history_total"] == 2
    assert body["has_sample_data"] is True


def test_overview_reports_drift_when_live_counts_change(client, state):
    state["counts"] = {"sources": 112, "passages": 6840}
    login(client)
    body = client.get("/api/admin/repository").json()
    assert body["drift"] == {"changed": True, "passages_delta": 64, "sources_delta": 1}


def test_history_validation_and_version_detail(client):
    login(client)
    assert client.get("/api/admin/repository/history?limit=0").status_code == 422
    assert client.get("/api/admin/repository/history?limit=51").status_code == 422
    assert client.get("/api/admin/repository/history?offset=-1").status_code == 422
    history = client.get("/api/admin/repository/history?offset=1&limit=1").json()
    assert history["total"] == 2
    assert [item["label"] for item in history["items"]] == ["v2.1"]
    assert client.get("/api/admin/repository/versions/not-a-uuid").status_code == 422
    assert client.get(f"/api/admin/repository/versions/{uuid.uuid4()}").status_code == 404
    detail = client.get(f"/api/admin/repository/versions/{NEW_VERSION_ID}").json()
    assert detail["label"] == "v2.3"
    assert detail["items"][0]["display_title"] == "Business Permit Applicant Guide · v2"


def test_publish_requires_csrf_header(client):
    login(client)
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload("token"),
        headers={"X-Requested-With": "Wrong"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"


def test_publish_rejects_invalid_request_id(client):
    login(client)
    response = client.post(
        "/api/admin/repository/publish",
        json={"plan_token": "token", "client_request_id": "not-a-uuid"},
        headers=CSRF,
    )
    assert response.status_code == 422


def test_publish_once_writes_audit_and_clears_cache(client, state):
    login(client)
    token = overview_token(client)
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload(token, REQUEST_ID),
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["already_applied"] is False
    assert body["version"]["label"] == "v2.3"
    assert len(state["rpc_calls"]) == 1
    assert state["rpc_calls"][0]["p_request_id"] == REQUEST_ID
    assert state["rpc_calls"][0]["p_expected_live"] == LIVE_ID
    assert state["rpc_calls"][0]["p_items"] == [
        {"id": NEW_ID, "expected_updated_at": CANDIDATE["updated_at"]}
    ]
    assert state["rpc_calls"][0]["p_summary"] == "64 new / 0 retired passages; 112 sources"
    assert state["cache_clears"] == [True]
    audit_entries = [
        entry for entry in state["audit"] if entry["action"] != "login"
    ]
    actions = [entry["action"] for entry in audit_entries]
    assert actions == ["repository_published", "document_published"]
    assert audit_entries[0]["summary"] == "64 new / 0 retired passages; 112 sources"
    assert audit_entries[1]["entity_id"] == NEW_ID


def test_publish_retries_are_idempotent(client, state):
    login(client)
    token = overview_token(client)
    state["already_applied"] = True
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload(token, REQUEST_ID),
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["already_applied"] is True
    assert len(state["rpc_calls"]) == 1


def test_publish_retry_after_success_skips_plan_and_rpc(client, state):
    login(client)
    state["existing_request"] = REQUEST_ID
    state["candidates"] = []
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload("token", REQUEST_ID),
        headers=CSRF,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["already_applied"] is True
    assert body["version"]["label"] == "v2.3"
    assert state["rpc_calls"] == []
    assert state["cache_clears"] == []
    assert [entry["action"] for entry in state["audit"] if entry["action"] != "login"] == []


def test_publish_rejects_stale_token(client):
    login(client)
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload("stale-token"),
        headers=CSRF,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "plan_changed"


def test_publish_surfaces_blocked_plan_reason(client, state):
    state["runs"][NEW_ID]["integrity"] = {"ok": False, "checks": []}
    login(client)
    token = overview_token(client)
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload(token),
        headers=CSRF,
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "index_integrity"
    assert "integrity" in detail["message"].lower()
    assert state["rpc_calls"] == []
    assert state["cache_clears"] == []


def test_publish_rejects_empty_plan(client, state):
    state["candidates"] = []
    login(client)
    token = overview_token(client)
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload(token),
        headers=CSRF,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "nothing_to_publish"


@pytest.mark.parametrize(
    ("message", "code", "status"),
    [
        ("not_publishable", "not_publishable", 409),
        ("conflict_in_batch", "conflict_in_batch", 409),
        ("plan_changed", "plan_changed", 409),
        ("database exploded", "publish_failed", 500),
    ],
)
def test_publish_maps_rpc_errors(client, state, message, code, status):
    state["rpc_error"] = RuntimeError(message)
    login(client)
    token = overview_token(client)
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload(token),
        headers=CSRF,
    )
    assert response.status_code == status
    assert response.json()["detail"]["code"] == code
    assert state["cache_clears"] == []
    assert [
        entry["action"] for entry in state["audit"] if entry["action"] != "login"
    ] == []


def test_publish_rate_limit(client):
    login(client)
    token = overview_token(client)
    for _ in range(10):
        response = client.post(
            "/api/admin/repository/publish",
            json=publish_payload(token),
            headers=CSRF,
        )
        assert response.status_code == 200
    response = client.post(
        "/api/admin/repository/publish",
        json=publish_payload(token),
        headers=CSRF,
    )
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"


def test_dashboard_excludes_publication_activity(client, state):
    state["activity"] = [
        {
            "id": "p1",
            "entity_type": "document",
            "entity_title": "Approved Guide",
            "action": "document_published",
            "admin_name": "Ana Reyes",
            "created_at": "2026-11-19T09:00:00+08:00",
        },
        {
            "id": "p2",
            "entity_type": "document",
            "entity_title": "Old Guide",
            "action": "document_retired",
            "admin_name": "Ana Reyes",
            "created_at": "2026-11-19T08:00:00+08:00",
        },
        {
            "id": "p3",
            "entity_type": "repository",
            "entity_title": "Repository v2.3",
            "action": "repository_published",
            "admin_name": "Ana Reyes",
            "created_at": "2026-11-19T07:00:00+08:00",
        },
    ]
    login(client)
    body = client.get("/api/admin/dashboard").json()
    assert [entry["action"] for entry in body["recent_activity"]] == ["repository_published"]
    assert body["recent_activity"][0]["action_label"] == "published"


def test_document_detail_includes_publication_state(client, state):
    state["document_detail"]["publication"] = {
        "published_at": "2026-11-19T09:00:00+08:00",
        "version_label": "v2.3",
    }
    login(client)
    response = client.get(f"/api/admin/documents/{NEW_ID}")
    assert response.status_code == 200
    assert response.json()["publication"] == {
        "published_at": "2026-11-19T09:00:00+08:00",
        "version_label": "v2.3",
    }


def test_public_pipeline_uses_only_published_non_expired_documents(monkeypatch, state):
    expired = dict(PUBLISHED)
    expired["id"] = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    expired["validity_until"] = "2020-01-01"
    unpublished = dict(CANDIDATE)
    documents = [dict(PUBLISHED), unpublished, expired]
    monkeypatch.setattr(repository, "get_documents_for_service", lambda service_id: documents)
    approved = repository.get_approved_documents_for_service(SERVICE_ID)
    assert [document["id"] for document in approved] == [PUBLISHED["id"]]

    unpublished["published_at"] = "2026-11-19T09:00:00+08:00"
    approved = repository.get_approved_documents_for_service(SERVICE_ID)
    assert [document["id"] for document in approved] == [
        PUBLISHED["id"],
        CANDIDATE["id"],
    ]


def test_clear_repository_caches_helper(state):
    repository._service_keywords_cache = (time.monotonic(), ("stale",))
    state["real_clear"]()
    assert repository._service_keywords_cache is None
