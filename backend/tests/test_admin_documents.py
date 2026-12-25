import asyncio
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.admin import repository_admin, security
from app.main import app
from app.sarec import retrieval
from app.services import jobs, pipeline, repository

REAL_GET_DASHBOARD_STATS = repository_admin.get_dashboard_stats

PROFILE = {
    "user_id": "11111111-1111-1111-1111-111111111111",
    "full_name": "Ana Reyes",
    "role": "administrator",
    "is_active": True,
}
CSRF = {"X-Requested-With": "ConnectHub-Admin"}
DOC_ID = "22222222-2222-2222-2222-222222222222"
SERVICE_ID = "33333333-3333-3333-3333-333333333333"
OTHER_SERVICE_ID = "44444444-4444-4444-4444-444444444444"
UPDATED_AT = "2026-11-18T09:00:00+00:00"
DEMO_PASSAGE = (
    "Official requirements, office, fees, processing_time, conditions. "
    "Licensing office. PHP 500 free. 3 days. Bring original and photocopy."
)

STATS = {
    "total_documents": 128,
    "services_with_documents": 12,
    "pending": 8,
    "approved": 112,
    "approved_not_published": 7,
    "recently_updated": 14,
    "answered": 842,
    "limitations": 158,
    "unsupported": 3,
    "has_sample_data": True,
}
ACTIVITY = [
    {
        "id": "a1",
        "entity_type": "document",
        "entity_title": "Business Permit Applicant Guide v2",
        "action": "document_submitted",
        "admin_name": "Maria Santos",
        "created_at": "2026-11-17T09:42:00+08:00",
    },
    {
        "id": "a2",
        "entity_type": "repository",
        "entity_title": "Repository v2.3",
        "action": "repository_published",
        "admin_name": "Ana Reyes",
        "created_at": "2026-11-16T09:00:00+08:00",
    },
]
DOCUMENT_ROW = {
    "id": DOC_ID,
    "title": "Business Permit Applicant Guide v2",
    "doc_type": "pdf",
    "service_id": SERVICE_ID,
    "service_name": "Business Permit (New Application)",
    "service_short_name": "Business permit",
    "office": "Licensing & Permits Division",
    "office_code": "L&P",
    "source_type": "upload",
    "status": "approved",
    "is_sample": True,
    "updated_at": "2026-11-17T09:42:00+08:00",
}
LOOKUPS = {
    "statuses": ["draft", "pending", "approved", "archived"],
    "services": [
        {"id": SERVICE_ID, "name": "Business Permit (New Application)", "short_name": "Business permit"},
        {"id": OTHER_SERVICE_ID, "name": "PWD ID Renewal", "short_name": "PWD ID"},
    ],
    "offices": [
        {"code": "L&P", "name": "Licensing & Permits Division"},
        {"code": "CSWDO", "name": "City Social Welfare and Development Office"},
    ],
}


@pytest.fixture(autouse=True)
def admin_environment(monkeypatch):
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "b" * 48)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ADMIN_SESSION_HOURS", "8")
    monkeypatch.setenv("COOKIE_SECURE", "false")

    state = {
        "audit": [],
        "count_calls": [],
        "list_calls": [],
        "count_result": (2, 1),
        "record": {
            "id": DOC_ID,
            "title": "Business Permit Applicant Guide v2",
            "doc_type": "pdf",
            "service_id": SERVICE_ID,
            "office": "Licensing & Permits Division",
            "office_code": "L&P",
            "source_type": "upload",
            "source_url": None,
            "effective_date": "2026-01-01",
            "validity_until": "2026-12-31",
            "status": "approved",
            "description": "Original description",
            "created_at": "2026-01-01T08:00:00+00:00",
            "updated_at": UPDATED_AT,
        },
    }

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
    monkeypatch.setattr(repository_admin, "get_recent_activity", lambda limit: list(ACTIVITY[:limit]))
    monkeypatch.setattr(
        repository_admin,
        "count_admin_documents",
        lambda q, status, service, office: (
            state["count_calls"].append((q, status, service, office)) or state["count_result"]
        ),
    )
    monkeypatch.setattr(
        repository_admin,
        "list_admin_documents",
        lambda q, status, service, office, limit, offset: (
            state["list_calls"].append((q, status, service, office, limit, offset))
            or [dict(DOCUMENT_ROW)]
        ),
    )
    monkeypatch.setattr(repository_admin, "get_document_lookups", lambda: LOOKUPS)
    monkeypatch.setattr(
        repository_admin,
        "get_admin_document_record",
        lambda document_id: dict(state["record"]) if document_id == DOC_ID and state["record"] else None,
    )
    monkeypatch.setattr(
        repository_admin,
        "get_service_record",
        lambda service_id: next((dict(s) for s in LOOKUPS["services"] if s["id"] == service_id), None),
    )
    monkeypatch.setattr(
        repository_admin,
        "get_office_record",
        lambda code: next((dict(o) for o in LOOKUPS["offices"] if o["code"] == code), None),
    )
    monkeypatch.setattr(repository_admin, "count_document_passages", lambda document_id: 4)
    monkeypatch.setattr(repository_admin, "get_document_history", lambda document_id, limit: [])
    monkeypatch.setattr(
        repository_admin,
        "get_admin_document_detail",
        lambda document_id: (
            {
                "id": DOC_ID,
                "title": state["record"]["title"],
                "doc_type": state["record"]["doc_type"],
                "service": {"id": SERVICE_ID, "name": "Business Permit (New Application)", "short_name": "Business permit"},
                "office": {"code": "L&P", "name": "Licensing & Permits Division"},
                "source_type": "upload",
                "source_url": "",
                "status": state["record"]["status"],
                "is_sample": True,
                "description": state["record"]["description"],
                "effective_date": "2026-01-01",
                "validity_until": "2026-12-31",
                "created_at": "2026-01-01T08:00:00+00:00",
                "updated_at": state["record"]["updated_at"],
                "passages_count": 4,
                "history": [],
            }
            if document_id == DOC_ID and state["record"]
            else None
        ),
    )

    def fake_update(document_id, fields):
        if state["record"] is None:
            return None
        state["record"].update(fields)
        state["record"]["updated_at"] = "2026-11-18T10:00:00+00:00"
        return dict(state["record"])

    def fake_status(document_id, status):
        if state["record"] is None:
            return None
        state["record"]["status"] = status
        return dict(state["record"])

    monkeypatch.setattr(repository_admin, "update_admin_document", fake_update)
    monkeypatch.setattr(repository_admin, "set_admin_document_status", fake_status)

    security.reset_admin_security_state()
    jobs._jobs.clear()
    yield state
    security.reset_admin_security_state()
    jobs._jobs.clear()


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
    return response


def update_payload(**overrides):
    payload = {
        "title": "Business Permit Applicant Guide v2",
        "service_id": SERVICE_ID,
        "office_code": "L&P",
        "effective_date": "2026-01-01",
        "validity_until": "2026-12-31",
        "source_url": None,
        "description": "Original description",
        "expected_updated_at": UPDATED_AT,
    }
    payload.update(overrides)
    return payload


def test_dashboard_returns_stats_coverage_and_recent_activity(client):
    login(client)
    response = client.get("/api/admin/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["stats"] == {
        "total_documents": 128,
        "services_with_documents": 12,
        "pending": 8,
        "approved": 112,
        "approved_not_published": 7,
        "recently_updated": 14,
        "recent_days": 30,
    }
    assert body["coverage"] == {
        "answered": 842,
        "limitations": 158,
        "total": 1000,
        "grounded_percent": 84.2,
        "days": 30,
        "unsupported_excluded": 3,
    }
    assert body["has_sample_data"] is True
    assert body["recent_activity"][0]["action_label"] == "submitted"
    assert body["recent_activity"][1]["action_label"] == "published"
    assert response.headers["cache-control"] == "no-store"


def test_get_dashboard_stats_handles_jsonb_object(monkeypatch):
    class RpcCall:
        def execute(self):
            return type("RpcResponse", (), {"data": dict(STATS)})()

    class SupabaseStub:
        def rpc(self, name, params):
            assert name == "admin_dashboard_stats"
            assert params == {"p_days": 30}
            return RpcCall()

    monkeypatch.setattr(repository_admin, "supabase", SupabaseStub())
    assert REAL_GET_DASHBOARD_STATS(30) == STATS


def test_dashboard_stats_counts_approved_not_published_from_documents(monkeypatch):
    class RpcCall:
        def execute(self):
            return type("RpcResponse", (), {"data": dict(STATS, approved_not_published=None)})()

    class Query:
        def select(self, columns):
            assert columns == "id"
            return self

        def eq(self, column, value):
            assert (column, value) == ("status", "approved")
            return self

        def is_(self, column, value):
            assert (column, value) == ("published_at", None)
            return self

        def execute(self):
            return type("Response", (), {"data": [{"id": "1"}, {"id": "2"}]})()

    class SupabaseStub:
        def rpc(self, name, params):
            return RpcCall()

        def table(self, name):
            assert name == "documents"
            return Query()

    monkeypatch.setattr(repository_admin, "supabase", SupabaseStub())
    stats = REAL_GET_DASHBOARD_STATS(30)
    assert stats["approved_not_published"] == 2


def test_admin_middleware_errors_include_cors_headers(client):
    response = client.post(
        "/api/admin/auth/login",
        json={"email": "ana@example.gov.ph", "password": "correct-password"},
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert response.status_code == 403
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_documents_filters_search_and_pagination_use_expected_arguments(client, state):
    login(client)
    cases = [
        ({"status": "pending"}, ("", "pending", None, None)),
        ({"service": SERVICE_ID}, ("", None, SERVICE_ID, None)),
        ({"office": "L&P"}, ("", None, None, "L&P")),
        (
            {"status": "approved", "service": SERVICE_ID, "office": "L&P", "q": " 50%_'x,\" "},
            ("50%_'x,\"", "approved", SERVICE_ID, "L&P"),
        ),
    ]
    for params, expected in cases:
        response = client.get("/api/admin/documents", params=params)
        assert response.status_code == 200
        assert state["count_calls"][-1] == expected
        assert state["list_calls"][-1] == (*expected, 6, 0)

    state["count_result"] = (2, 1)
    beyond = client.get("/api/admin/documents", params={"page": 5})
    assert beyond.status_code == 200
    body = beyond.json()
    assert body["items"] == []
    assert body["total"] == 2
    assert body["total_pages"] == 1
    assert body["page"] == 5


def test_invalid_document_query_returns_structured_422(client):
    login(client)
    invalid_queries = [
        {"status": "unknown"},
        {"service": "not-a-uuid"},
        {"office": "ZZZ"},
        {"page": 0},
        {"page_size": 51},
        {"q": "a" * 101},
    ]
    for params in invalid_queries:
        response = client.get("/api/admin/documents", params=params)
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "invalid_query"


def test_document_detail_validates_uuid_and_missing_record(client):
    login(client)
    invalid = client.get("/api/admin/documents/not-a-uuid")
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["code"] == "invalid_query"

    missing = client.get("/api/admin/documents/55555555-5555-5555-5555-555555555555")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "not_found"

    detail = client.get(f"/api/admin/documents/{DOC_ID}")
    assert detail.status_code == 200
    assert detail.json()["passages_count"] == 4


def test_patch_validation_rules(client):
    login(client)
    cases = [
        update_payload(title="ab"),
        update_payload(validity_until="2025-01-01"),
        update_payload(source_url="ftp://example.com/file"),
        update_payload(source_url="https://example.com/file"),
        update_payload(status="archived"),
    ]
    for payload in cases:
        response = client.patch(f"/api/admin/documents/{DOC_ID}", json=payload, headers=CSRF)
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "invalid_query"


def test_patch_stale_update_returns_409(client):
    login(client)
    response = client.patch(
        f"/api/admin/documents/{DOC_ID}",
        json=update_payload(expected_updated_at="2026-11-18T08:00:00+00:00"),
        headers=CSRF,
    )
    assert response.status_code == 409
    assert response.json() == {
        "detail": {
            "code": "stale_document",
            "message": "This document was changed by someone else. Reload and try again.",
        }
    }


def test_patch_approved_document_returns_to_review_and_audits_field_names(client, state):
    login(client)
    response = client.patch(
        f"/api/admin/documents/{DOC_ID}",
        json=update_payload(title="Approved Guide Updated"),
        headers=CSRF,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["returned_to_review"] is True
    assert body["status"] == "pending"
    assert state["record"]["status"] == "pending"
    audit = state["audit"][-1]
    assert audit["action"] == "document_metadata_updated"
    assert "title" in audit["summary"]
    assert "status" in audit["summary"]
    assert "Approved Guide Updated" not in audit["summary"]


def test_patch_draft_document_keeps_status(client, state):
    state["record"]["status"] = "draft"
    login(client)
    response = client.patch(
        f"/api/admin/documents/{DOC_ID}",
        json=update_payload(description="New description"),
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["returned_to_review"] is False
    assert state["record"]["status"] == "draft"


def test_archive_and_restore_rules(client, state, monkeypatch):
    cleared: list[str | None] = []
    previews: list[str] = []
    monkeypatch.setattr(repository, "clear_service_evidence_cache", cleared.append)
    monkeypatch.setattr(repository, "clear_document_preview_cache", previews.append)
    login(client)
    already = client.post(
        f"/api/admin/documents/{DOC_ID}/archive",
        headers=CSRF,
    )
    assert already.status_code == 200
    assert state["record"]["status"] == "archived"
    assert state["audit"][-1]["action"] == "document_archived"
    assert cleared == [SERVICE_ID]
    assert previews == [DOC_ID]

    duplicate = client.post(f"/api/admin/documents/{DOC_ID}/archive", headers=CSRF)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "already_archived"

    restored = client.post(f"/api/admin/documents/{DOC_ID}/restore", headers=CSRF)
    assert restored.status_code == 200
    assert state["record"]["status"] == "draft"
    assert state["audit"][-1]["action"] == "document_restored"
    assert cleared == [SERVICE_ID, SERVICE_ID]

    invalid_restore = client.post(f"/api/admin/documents/{DOC_ID}/restore", headers=CSRF)
    assert invalid_restore.status_code == 409
    assert invalid_restore.json()["detail"]["code"] == "invalid_status"


def test_admin_routes_require_session(client):
    routes = [
        ("get", "/api/admin/me", None),
        ("get", "/api/admin/dashboard", None),
        ("get", "/api/admin/documents", None),
        ("get", "/api/admin/documents/lookups", None),
        ("get", f"/api/admin/documents/{DOC_ID}", None),
        ("post", "/api/admin/auth/logout", None),
        ("patch", f"/api/admin/documents/{DOC_ID}", update_payload()),
        ("post", f"/api/admin/documents/{DOC_ID}/archive", None),
        ("post", f"/api/admin/documents/{DOC_ID}/restore", None),
    ]
    for method, path, payload in routes:
        kwargs = {"headers": CSRF}
        if payload is not None:
            kwargs["json"] = payload
        response = getattr(client, method)(path, **kwargs)
        assert response.status_code == 401, path
        assert response.json() == {
            "detail": {"code": "not_authenticated", "message": "Please sign in."}
        }


def test_public_answers_unchanged_with_admin_demo_data_present(monkeypatch):
    business_id = SERVICE_ID
    pwd_id = OTHER_SERVICE_ID

    services = [
        {
            "id": business_id,
            "name": "Business Permit (New Application)",
            "name_i18n": {
                "ceb": "Business Permit (New Application)",
                "fil": "Business Permit (New Application)",
                "en": "Business Permit (New Application)",
            },
            "keywords": ["business permit", "business", "permit"],
            "exclude_keywords": [],
            "required_fields": ["requirements", "office", "fees", "processing_time", "conditions"],
            "portal_name": "Dapitan City eBOSS",
            "portal_url": "https://dapitancity.gov.ph",
            "portal_display_url": "dapitancity.gov.ph",
            "portal_description_i18n": {"en": "Portal."},
        },
        {
            "id": pwd_id,
            "name": "PWD ID Renewal",
            "name_i18n": {"ceb": "PWD ID Renewal", "fil": "PWD ID Renewal", "en": "PWD ID Renewal"},
            "keywords": ["pwd id", "pwd", "renewal"],
            "exclude_keywords": [],
            "required_fields": ["requirements", "office", "fees", "processing_time", "conditions"],
            "portal_name": "Dapitan City eBOSS",
            "portal_url": "https://dapitancity.gov.ph",
            "portal_display_url": "dapitancity.gov.ph",
            "portal_description_i18n": {"en": "Portal."},
        },
        {
            "id": "66666666-6666-6666-6666-666666666666",
            "name": "Business permit",
            "name_i18n": {},
            "keywords": [],
            "exclude_keywords": [],
            "required_fields": [],
        },
        {
            "id": "77777777-7777-7777-7777-777777777777",
            "name": "PWD ID",
            "name_i18n": {},
            "keywords": [],
            "exclude_keywords": [],
            "required_fields": [],
        },
    ]
    documents = {
        business_id: [
            {
                "id": DOC_ID,
                "service_id": business_id,
                "title": "Business Permit Applicant Guide",
                "doc_type": "pdf",
                "office": "Licensing & Permits Division",
                "status": "approved",
                "published_at": "2026-01-01T00:00:00+00:00",
                "is_sample": True,
                "effective_date": "2026-01-01",
                "validity_until": "2030-12-31",
                "description": "Sample guide.",
            }
        ],
        pwd_id: [
            {
                "id": "88888888-8888-8888-8888-888888888888",
                "service_id": pwd_id,
                "title": "PWD ID Renewal Guide",
                "doc_type": "pdf",
                "office": "City Social Welfare and Development Office",
                "status": "approved",
                "published_at": "2026-01-01T00:00:00+00:00",
                "is_sample": False,
                "effective_date": "2026-01-01",
                "validity_until": "2030-12-31",
                "description": "Renewal guide.",
            }
        ],
    }
    chunks = {
        DOC_ID: [{"id": "chunk-1", "document_id": DOC_ID, "section": "Requirements", "content": "Valid ID", "position": 1}],
        "88888888-8888-8888-8888-888888888888": [
            {"id": "chunk-2", "document_id": "88888888-8888-8888-8888-888888888888", "section": "Requirements", "content": "Valid ID", "position": 1}
        ],
    }
    fields = {
        DOC_ID: [
            {
                "field_key": key,
                "value": {"en": f"Official {key}", "ceb": f"Official {key}"},
                "evidence_chunk_id": "chunk-1",
            }
            for key in ["requirements", "office", "fees", "processing_time", "conditions"]
        ],
        "88888888-8888-8888-8888-888888888888": [
            {
                "field_key": "requirements",
                "value": {"en": "Valid ID", "ceb": "Valid ID"},
                "evidence_chunk_id": "chunk-2",
            }
        ],
    }

    monkeypatch.setattr(repository, "get_services", lambda: services)
    monkeypatch.setattr(
        repository,
        "get_service_by_id",
        lambda service_id: next((dict(s) for s in services if s["id"] == service_id), None),
    )
    monkeypatch.setattr(
        repository,
        "get_documents_for_service",
        lambda service_id: [dict(doc) for doc in documents.get(service_id, [])],
    )
    monkeypatch.setattr(
        repository,
        "get_chunks_for_document",
        lambda document_id: [dict(chunk) for chunk in chunks.get(document_id, [])],
    )
    monkeypatch.setattr(
        repository,
        "get_chunks_for_documents",
        lambda document_ids: {
            str(document_id): [dict(chunk) for chunk in chunks.get(str(document_id), [])]
            for document_id in document_ids
        },
    )

    monkeypatch.setattr(
        repository,
        "count_embedded_chunks_for_service",
        lambda service_id: sum(
            len(chunks.get(str(document["id"]), []))
            for document in documents.get(service_id, [])
        ),
    )

    monkeypatch.setattr(
        repository,
        "get_document_fields",
        lambda document_id: [dict(field) for field in fields.get(document_id, [])],
    )
    monkeypatch.setattr(
        repository,
        "get_document_fields_for_documents",
        lambda document_ids, service_id=None: {
            str(document_id): [dict(field) for field in fields.get(str(document_id), [])]
            for document_id in document_ids
        },
    )

    monkeypatch.setattr(
        repository,
        "get_document_by_id",
        lambda document_id: next(
            (dict(doc) for docs in documents.values() for doc in docs if doc["id"] == document_id),
            None,
        ),
    )

    class FakeEmbedder:
        def embed(self, query):
            return [1.0]

    def fake_search(service_id, query_vector, top_k):
        service_documents = documents.get(service_id) or []
        if not service_documents:
            return []
        document = service_documents[0]
        return [
            {
                "id": "chunk-1",
                "document_id": document["id"],
                "document_title": document["title"],
                "content": DEMO_PASSAGE,
                "section": "Requirements",
                "page_number": 1,
                "similarity": 0.99,
            }
        ]

    monkeypatch.setattr(retrieval, "get_query_embedder", lambda: FakeEmbedder())
    monkeypatch.setattr(retrieval.default_repository, "search_field_chunks", fake_search)
    monkeypatch.setattr(pipeline, "STEP_MIN_MS", 0)
    monkeypatch.setattr(pipeline, "STEP_HOLD_STEP", None)
    monkeypatch.setattr(pipeline, "STEP_HOLD_MS", 0.0)
    monkeypatch.setattr(pipeline, "log_query", lambda *args, **kwargs: None)

    def run(question):
        job = asyncio.run(jobs.create_job(question=question, ui_language="ceb", client_ip="test"))
        asyncio.run(pipeline.run_job(job.id))
        completed = asyncio.run(jobs.get_job(job.id))
        return completed.result or {}


    business = run("Unsa ang requirements sa business permit?")
    assert business["status"] == "sufficient"
    assert business["service"]["id"] == business_id
    assert business["sources"][0]["title"] == "Business Permit Applicant Guide"

    pwd = run("Pila ang bayad sa pag-renew sa PWD ID?")
    assert pwd["status"] == "insufficient"
    assert pwd["reason_code"] == "missing_fields"
    assert pwd["service"]["id"] == pwd_id

    documents[business_id][0]["status"] = "pending"
    edited = run("Unsa ang requirements sa business permit?")
    assert edited["status"] == "insufficient"
    assert edited["reason_code"] in {
        "no_approved_documents",
        "not_approved",
        "expired_source",
        "missing_fields",
    }
    documents[business_id][0]["status"] = "approved"
