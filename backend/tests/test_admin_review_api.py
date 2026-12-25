from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.admin import repository_admin, security
from app.admin.review import router as review_router
from app.main import app

PROFILE = {
    "user_id": "11111111-1111-1111-1111-111111111111",
    "full_name": "Ana Reyes",
    "role": "administrator",
    "is_active": True,
}
CSRF = {"X-Requested-With": "ConnectHub-Admin"}
DOC_ID = "22222222-2222-2222-2222-222222222222"
SERVICE_ID = "33333333-3333-3333-3333-333333333333"
UPDATED_AT = "2026-11-18T09:00:00+00:00"


@pytest.fixture(autouse=True)
def admin_environment(monkeypatch):
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "c" * 48)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ADMIN_SESSION_HOURS", "8")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    security.reset_admin_security_state()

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
    monkeypatch.setattr(repository_admin, "get_auth_user_email", lambda user_id: "ana@example.gov.ph")
    monkeypatch.setattr(repository_admin, "insert_audit_log", lambda entry: None)


@pytest.fixture
def client():
    return TestClient(app, base_url="http://testserver")


def login(client):
    response = client.post(
        "/api/admin/auth/login",
        json={"email": "ana@example.gov.ph", "password": "correct-password"},
        headers=CSRF,
    )
    assert response.status_code == 200
    return response


def review_document(**overrides):
    document = {
        "id": DOC_ID,
        "title": "Business Permit Applicant Guide v2",
        "doc_type": "pdf",
        "service_id": SERVICE_ID,
        "office": "Licensing & Permits Division",
        "office_code": "L&P",
        "doc_category": "application_guide",
        "document_date": "2026-01-01",
        "effective_date": "2026-01-01",
        "validity_until": "2030-12-31",
        "source_url": None,
        "source_type": "upload",
        "status": "pending",
        "is_sample": False,
        "page_count": 2,
        "file_path": "documents/business-permit.pdf",
        "created_by": "99999999-9999-9999-9999-999999999999",
        "created_at": "2026-01-01T08:00:00+00:00",
        "updated_at": UPDATED_AT,
        "wizard_step": 4,
        "service_fields": {
            "requirements": ["Valid ID"],
            "office": "Licensing & Permits Division",
            "fees": "PHP 500",
            "processing_time": "3 days",
            "conditions": "For new applications",
        },
    }
    document.update(overrides)
    return document


def chunk(chunk_id="chunk-1", position=0, content="Valid ID is required."):
    return {
        "id": chunk_id,
        "document_id": DOC_ID,
        "position": position,
        "section": "Requirements",
        "page_number": 1,
        "content": content,
        "char_count": len(content),
        "content_sha256": "a" * 64,
        "embedding": [0.0] * 1024,
    }


def test_review_routes_require_session(client):
    routes = [
        ("get", "/api/admin/review/queue", None),
        ("get", f"/api/admin/review/{DOC_ID}", None),
        ("get", f"/api/admin/review/{DOC_ID}/passages", None),
        ("get", f"/api/admin/review/{DOC_ID}/page/1", None),
        (
            "post",
            f"/api/admin/review/{DOC_ID}/decide",
            {"action": "approved", "note": None, "expected_updated_at": UPDATED_AT},
        ),
        ("get", f"/api/admin/documents/{DOC_ID}/index", None),
        ("post", f"/api/admin/documents/{DOC_ID}/index", None),
        ("post", f"/api/admin/documents/{DOC_ID}/index/cancel", None),
        ("get", f"/api/admin/documents/{DOC_ID}/submission", None),
        (
            "post",
            f"/api/admin/documents/{DOC_ID}/submit",
            {"note": None, "expected_updated_at": UPDATED_AT},
        ),
    ]
    for method, path, payload in routes:
        kwargs = {"headers": CSRF}
        if payload is not None:
            kwargs["json"] = payload
        response = getattr(client, method)(path, **kwargs)
        assert response.status_code == 401, path
        assert response.json()["detail"]["code"] == "not_authenticated"


def test_review_queue_lists_pending_submissions(client, monkeypatch):
    submitted_at = datetime.now(timezone.utc).isoformat()
    monkeypatch.setattr(
        repository_admin,
        "list_pending_review_documents",
        lambda: [
            {
                "id": DOC_ID,
                "title": "Business Permit Applicant Guide v2",
                "office": "Licensing & Permits Division",
                "office_code": "L&P",
                "doc_category": "application_guide",
                "is_sample": False,
                "updated_at": submitted_at,
                "service_name": "Business Permit (New Application)",
            }
        ],
    )
    monkeypatch.setattr(
        repository_admin,
        "get_submissions_for_documents",
        lambda ids: [
            {
                "document_id": DOC_ID,
                "created_at": submitted_at,
                "submission_no": 4,
            }
        ],
    )
    login(client)
    response = client.get("/api/admin/review/queue")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["id"] == DOC_ID
    assert payload["items"][0]["submission_no"] == 4
    assert payload["items"][0]["waiting_days"] == 0


def test_review_detail_and_passages(client, monkeypatch):
    monkeypatch.setattr(repository_admin, "get_review_document", lambda document_id: review_document())
    monkeypatch.setattr(
        repository_admin,
        "get_document_chunks",
        lambda document_id: [chunk(), chunk("chunk-2", 1, "Bring a valid government ID.")],
    )
    monkeypatch.setattr(repository_admin, "get_latest_index_run", lambda document_id: None)
    monkeypatch.setattr(repository_admin, "get_admin_document_fields", lambda document_id: [])
    monkeypatch.setattr(repository_admin, "get_document_reviews", lambda document_id: [])
    monkeypatch.setattr(repository_admin, "get_service_record", lambda service_id: {"name": "Business Permit"})
    monkeypatch.setattr(
        repository_admin,
        "get_source_extraction",
        lambda document_id: {
            "revision": 3,
            "edited": True,
            "confirmed_by": PROFILE["user_id"],
            "confirmed_at": "2026-11-18T10:00:00+00:00",
            "quality": {"confirmed_by_name": "Ana Reyes"},
            "quality_score": 88,
            "issues": [],
            "extractor_version": "schema-v2-quality-v1",
        },
    )
    monkeypatch.setattr(
        repository_admin,
        "list_extraction_revisions",
        lambda document_id: [{"revision": 3, "changed_by_name": "Ben Cruz"}],
    )
    monkeypatch.setattr(
        review_router.repository_service,
        "approval_blockers",
        lambda document, chunks, index_run: [
            {"code": "conflict_in_batch", "message": "Another source is waiting."}
        ],
    )

    login(client)
    detail = client.get(f"/api/admin/review/{DOC_ID}")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["document"]["id"] == DOC_ID
    assert len(payload["fields"]) == 5
    assert payload["passages_total"] == 2
    assert payload["approval_blockers"][0]["code"] == "conflict_in_batch"
    assert payload["approval_blockers"][0]["message"] == "Another source is waiting."
    assert payload["self_approval"]["same_actor"] is False
    assert payload["document"]["extraction"]["revision"] == 3
    assert payload["document"]["extraction"]["edited_by"] == "Ben Cruz"
    assert payload["document"]["extraction"]["confirmed_by_name"] == "Ana Reyes"

    passages = client.get(f"/api/admin/review/{DOC_ID}/passages", params={"q": "government"})
    assert passages.status_code == 200
    passage_payload = passages.json()
    assert passage_payload["total"] == 1
    assert passage_payload["items"][0]["id"] == "chunk-2"


def test_review_page_image_is_private_and_uncached(client, monkeypatch):
    monkeypatch.setattr(repository_admin, "get_review_document", lambda document_id: review_document())
    monkeypatch.setattr(review_router, "render_page", lambda file_path, page_number: b"\x89PNG-test")

    login(client)
    response = client.get(f"/api/admin/review/{DOC_ID}/page/1")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_decision_requires_note_for_changes(client, monkeypatch):
    monkeypatch.setattr(repository_admin, "get_review_document", lambda document_id: review_document())
    monkeypatch.setattr(repository_admin, "get_document_chunks", lambda document_id: [chunk()])
    monkeypatch.setattr(repository_admin, "get_latest_index_run", lambda document_id: None)

    login(client)
    response = client.post(
        f"/api/admin/review/{DOC_ID}/decide",
        json={"action": "changes_requested", "note": "no", "expected_updated_at": UPDATED_AT},
        headers=CSRF,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "note_required"


def test_review_detail_rejects_non_pending(client, monkeypatch):
    monkeypatch.setattr(repository_admin, "get_review_document", lambda document_id: review_document(status="approved"))
    login(client)
    response = client.get(f"/api/admin/review/{DOC_ID}")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "not_pending"
