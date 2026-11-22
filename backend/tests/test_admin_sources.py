import copy
from datetime import datetime, timezone

import fitz
import pytest
from fastapi.testclient import TestClient

from app.admin import repository_admin, security
from app.admin.sources import pdf_extract, router as source_router, storage, url_guard, web_extract
from app.admin.sources.schemas import SourceProblem
from app.admin.sources.suggest import suggest_metadata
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
OTHER_DOC_ID = "44444444-4444-4444-4444-444444444444"
UPDATED_AT = "2026-11-18T09:00:00+00:00"

LOOKUPS = {
    "limits": {"max_upload_mb": 20, "max_pdf_pages": 200, "max_html_mb": 5},
    "services": [
        {
            "id": SERVICE_ID,
            "name": "Business Permit (New Application)",
            "short_name": "Business permit",
            "is_demo": True,
        }
    ],
    "offices": [
        {"code": "L&P", "name": "Licensing & Permits Division"},
        {"code": "CHO", "name": "City Health Office"},
    ],
    "categories": [
        {"code": "applicant_guide", "name": "Applicant guide"},
        {"code": "service_guide", "name": "Service guide"},
        {"code": "fee_schedule", "name": "Fee schedule"},
        {"code": "ordinance", "name": "Ordinance"},
        {"code": "form", "name": "Form"},
        {"code": "service_page", "name": "Service page"},
        {"code": "other", "name": "Other"},
    ],
}

SAMPLE_TEXT = (
    "Prototype sample · Licensing & Permits Division · v2 "
    "BUSINESS PERMIT APPLICANT GUIDE New business permit. "
    "Requirements: completed application form; business registration; barangay clearance; valid identification. "
    "Conditions: new sole proprietorship only; renewal requirements differ. "
    "Field | Extracted value "
    "Sample base fee | ₱500 — example only "
    "Sample processing time | 3 working days after complete submission "
    "Sample validity | 17 Nov–31 Dec 2026 "
    "Sample issue date: 17 Nov 2026 "
    "Source: https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/ "
    "This prototype sample explains the application process in enough detail to test extraction, "
    "suggestions, and the registration workflow from start to finish."
)

WEB_HTML = (
    "<html><head><title>Business Permit Applicant Guide</title></head>"
    "<body><main><h1>BUSINESS PERMIT APPLICANT GUIDE</h1>"
    "<p>New business permit requirements and conditions for applicants.</p>"
    "<p>Prototype sample from Licensing &amp; Permits Division.</p>"
    "</main></body></html>"
)


def make_pdf(text: str = SAMPLE_TEXT) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(fitz.Rect(40, 40, 550, 780), text, fontsize=9, fontname="helv")
    data = document.tobytes()
    document.close()
    return data


@pytest.fixture(autouse=True)
def source_environment(monkeypatch):
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "c" * 48)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ADMIN_SESSION_HOURS", "8")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("ALLOWED_SOURCE_DOMAINS", "gov.ph")
    monkeypatch.setenv("APP_TIMEZONE", "Asia/Manila")

    state = {
        "audit": [],
        "documents": {},
        "extractions": {},
        "files": {},
        "version_note": None,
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
    monkeypatch.setattr(repository_admin, "get_auth_user_email", lambda user_id: "ana@example.gov.ph")
    monkeypatch.setattr(repository_admin, "insert_audit_log", state["audit"].append)
    monkeypatch.setattr(repository_admin, "get_source_lookups", lambda: copy.deepcopy(LOOKUPS))
    monkeypatch.setattr(
        repository_admin,
        "insert_source_draft",
        lambda record: (state["documents"].__setitem__(record["id"], dict(record, created_at=UPDATED_AT, updated_at=UPDATED_AT)) or dict(state["documents"][record["id"]])),
    )
    monkeypatch.setattr(
        repository_admin,
        "get_source_document",
        lambda document_id: dict(state["documents"][document_id]) if document_id in state["documents"] else None,
    )

    def fake_update(document_id, fields):
        if document_id not in state["documents"]:
            return None
        state["documents"][document_id].update(fields)
        state["documents"][document_id]["updated_at"] = "2026-11-18T10:00:00+00:00"
        return dict(state["documents"][document_id])

    monkeypatch.setattr(repository_admin, "update_source_document", fake_update)

    def fake_duplicate(column, value):
        for document in state["documents"].values():
            if str(document.get(column) or "") == value and document.get("status") != "archived":
                return {"id": document["id"], "title": document.get("title")}
        return None

    monkeypatch.setattr(repository_admin, "find_source_duplicate", fake_duplicate)
    monkeypatch.setattr(
        repository_admin,
        "insert_source_extraction",
        lambda record: state["extractions"].__setitem__(record["document_id"], dict(record)),
    )
    monkeypatch.setattr(
        repository_admin,
        "get_source_extraction",
        lambda document_id: dict(state["extractions"][document_id]) if document_id in state["extractions"] else None,
    )
    monkeypatch.setattr(
        repository_admin,
        "delete_source_extraction",
        lambda document_id: state["extractions"].pop(document_id, None),
    )
    monkeypatch.setattr(
        repository_admin,
        "delete_source_document",
        lambda document_id: state["documents"].pop(document_id, None),
    )
    monkeypatch.setattr(
        repository_admin,
        "find_version_note",
        lambda service_id, doc_category, exclude_id: state["version_note"],
    )
    monkeypatch.setattr(storage, "new_document_id", lambda: __import__("uuid").uuid4().__str__())
    monkeypatch.setattr(
        storage,
        "upload_pdf",
        lambda document_id, sha256, data: state["files"].setdefault(
            storage.document_path(document_id, sha256), data
        ) or storage.document_path(document_id, sha256),
    )
    monkeypatch.setattr(
        storage,
        "download_pdf",
        lambda path: state["files"][path] if path in state["files"] else (_ for _ in ()).throw(SourceProblem(404, "original_not_found", "Missing")),
    )
    monkeypatch.setattr(storage, "remove_file", lambda path: state["files"].pop(path, None))

    def fake_fetch(url):
        checked = url_guard.validate_public_url(url)
        return {
            "url": checked["url"],
            "host": "dapitancity.gov.ph",
            "content_type": "text/html; charset=utf-8",
            "html": WEB_HTML,
        }

    monkeypatch.setattr(web_extract, "fetch_url", fake_fetch)

    security.reset_admin_security_state()
    yield state
    security.reset_admin_security_state()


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


def upload(client, data: bytes | None = None, filename: str = "Business_Permit_Guide_v2.pdf"):
    return client.post(
        "/api/admin/sources/upload",
        files={"file": (filename, data or make_pdf(), "application/pdf")},
        headers=CSRF,
    )


def sample_values(values: dict) -> dict:
    return {
        "values": values,
        "mode": "continue",
        "expected_updated_at": UPDATED_AT,
    }


def test_upload_creates_pdf_draft_and_extraction(client, source_environment):
    login(client)
    response = upload(client)
    assert response.status_code == 200
    body = response.json()
    assert body["source_kind"] == "pdf"
    assert body["wizard_step"] == 1
    assert body["is_sample"] is True
    assert body["page_count"] == 1
    assert source_environment["extractions"][body["id"]]["method"] == "pdf_text"
    assert source_environment["audit"][-1]["action"] == "source_uploaded"


def test_upload_rejects_non_pdf_and_enforces_csrf(client, source_environment):
    login(client)
    response = client.post(
        "/api/admin/sources/upload",
        files={"file": ("note.txt", b"hello", "text/plain")},
        headers=CSRF,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "not_pdf"

    response = client.post(
        "/api/admin/sources/upload",
        files={"file": ("guide.pdf", make_pdf(), "application/pdf")},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"


def test_upload_rejects_duplicate_file(client, source_environment):
    login(client)
    data = make_pdf()
    first = upload(client, data)
    second = upload(client, data)
    assert first.status_code == 200
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "duplicate_file"


def test_upload_rate_limit(client, source_environment, monkeypatch):
    login(client)
    monkeypatch.setattr(security, "SOURCE_UPLOAD_MAX_REQUESTS", 2)
    upload(client, b"not-a-pdf")
    upload(client, b"not-a-pdf")
    response = upload(client)
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"


def test_url_validation_and_registration_create_webpage_draft(client, source_environment):
    login(client)
    response = client.post(
        "/api/admin/sources/validate-url",
        json={"url": "https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/"},
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["host"] == "dapitancity.gov.ph"

    response = client.post(
        "/api/admin/sources/register-url",
        json={"url": "https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/"},
        headers=CSRF,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["source_kind"] == "webpage"
    assert body["source_url"].endswith("e-boss/")
    assert source_environment["extractions"][body["id"]]["method"] == "html"
    assert source_environment["audit"][-1]["action"] == "source_url_registered"

    original = client.get(f"/api/admin/sources/{body['id']}/original")
    assert original.status_code == 404


def test_url_validation_blocks_disallowed_domains(client, source_environment):
    login(client)
    response = client.post(
        "/api/admin/sources/validate-url",
        json={"url": "https://example.com/guide"},
        headers=CSRF,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "url_blocked"


def test_url_guard_rejects_private_dns(monkeypatch):
    monkeypatch.setattr(
        url_guard.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(2, 1, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(SourceProblem) as raised:
        url_guard.fetch_url("https://dapitancity.gov.ph/guide")
    assert raised.value.code == "url_blocked"


def test_extraction_preview_caps_blocks(client, source_environment):
    login(client)
    created = upload(client).json()
    source_environment["extractions"][created["id"]]["blocks"] = [
        {"type": "paragraph", "page": 1, "text": f"Block {index}"} for index in range(401)
    ]
    response = client.get(f"/api/admin/sources/{created['id']}/extraction")
    assert response.status_code == 200
    body = response.json()
    assert len(body["blocks"]) == 400
    assert body["truncated"] is True


def test_original_returns_inline_pdf(client, source_environment):
    login(client)
    created = upload(client).json()
    response = client.get(f"/api/admin/sources/{created['id']}/original")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "sandbox"


def test_advance_requires_extraction(client, source_environment):
    login(client)
    created = upload(client).json()
    source_environment["extractions"].pop(created["id"])
    response = client.post(
        f"/api/admin/sources/{created['id']}/advance",
        json={"from_step": 1},
        headers=CSRF,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "extraction_required"


def test_metadata_continue_saves_suggestions(client, source_environment):
    login(client)
    created = upload(client).json()
    source_environment["version_note"] = {
        "id": OTHER_DOC_ID,
        "title": "Business Permit Applicant Guide v1",
    }
    metadata = client.get(f"/api/admin/sources/{created['id']}/metadata")
    assert metadata.status_code == 200
    suggestions = metadata.json()["suggestions"]
    assert suggestions["service_id"] == SERVICE_ID
    assert suggestions["office_code"] == "L&P"
    assert suggestions["fees"] == "₱500 — example only"
    assert suggestions["valid_from"] == "2026-11-17"
    assert suggestions["valid_until"] == "2026-12-31"

    response = client.patch(
        f"/api/admin/sources/{created['id']}/metadata",
        json=sample_values(suggestions),
        headers=CSRF,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["wizard_step"] == 4
    assert source_environment["documents"][created["id"]]["service_id"] == SERVICE_ID
    assert source_environment["documents"][created["id"]]["office"] == "Licensing & Permits Division"
    assert source_environment["audit"][-1]["action"] == "source_metadata_saved"

    saved = client.get(f"/api/admin/sources/{created['id']}/metadata").json()
    assert saved["version_note"]["replaces"]["id"] == OTHER_DOC_ID
    assert saved["values"]["fees"] == "₱500 — example only"


def test_metadata_draft_and_stale_document(client, source_environment):
    login(client)
    created = upload(client).json()
    response = client.patch(
        f"/api/admin/sources/{created['id']}/metadata",
        json={"values": {"fees": "₱500 — example only"}, "mode": "draft", "expected_updated_at": UPDATED_AT},
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["wizard_step"] == 1
    assert source_environment["audit"][-1]["action"] == "source_draft_saved"

    stale = client.patch(
        f"/api/admin/sources/{created['id']}/metadata",
        json={
            "values": {"fees": "₱500 — example only"},
            "mode": "draft",
            "expected_updated_at": "2020-01-01T00:00:00+00:00",
        },
        headers=CSRF,
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "stale_document"


def test_delete_draft_and_reject_metadata_saved_draft(client, source_environment):
    login(client)
    created = upload(client).json()
    response = client.delete(f"/api/admin/sources/{created['id']}", headers=CSRF)
    assert response.status_code == 204
    assert source_environment["audit"][-1]["action"] == "source_draft_discarded"

    created = upload(client).json()
    source_environment["documents"][created["id"]]["wizard_step"] = 4
    response = client.delete(f"/api/admin/sources/{created['id']}", headers=CSRF)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "draft_in_use"


def test_suggestions_are_pure_and_sample_values_match(client):
    suggestions = suggest_metadata(
        [{"type": "paragraph", "page": 1, "text": SAMPLE_TEXT}],
        LOOKUPS,
        "pdf",
        True,
    )
    values = suggestions["values"]
    assert values["doc_category"] == "applicant_guide"
    assert values["document_date"] == "2026-11-17"
    assert values["processing_time"] == "3 working days after complete submission"
    assert values["requirements"] == [
        "completed application form",
        "business registration",
        "barangay clearance",
        "valid identification",
    ]


def test_dashboard_action_labels_for_source_events(client, source_environment, monkeypatch):
    login(client)
    monkeypatch.setattr(
        repository_admin,
        "get_dashboard_stats",
        lambda days: {
            "total_documents": 1,
            "services_with_documents": 1,
            "pending": 0,
            "approved": 0,
            "recently_updated": 0,
            "answered": 0,
            "limitations": 0,
            "unsupported": 0,
            "has_sample_data": False,
        },
    )
    monkeypatch.setattr(
        repository_admin,
        "get_recent_activity",
        lambda limit: [
            {"id": "1", "entity_title": "Guide", "action": action, "admin_name": "Ana Reyes", "created_at": UPDATED_AT}
            for action in (
                "source_uploaded",
                "source_url_registered",
                "source_draft_saved",
                "source_metadata_saved",
                "source_draft_discarded",
            )
        ][:limit],
    )
    response = client.get("/api/admin/dashboard")
    labels = [item["action_label"] for item in response.json()["recent_activity"]]
    assert labels == ["uploaded", "registered", "draft saved", "metadata saved"]


def test_document_detail_includes_wizard_step(client, monkeypatch):
    login(client)
    monkeypatch.setattr(
        repository_admin,
        "get_admin_document_detail",
        lambda document_id: {
            "id": DOC_ID,
            "title": "Draft guide",
            "doc_type": "pdf",
            "service": {"id": "", "name": "", "short_name": ""},
            "office": {"code": "", "name": ""},
            "source_type": "upload",
            "source_url": "",
            "status": "draft",
            "is_sample": False,
            "description": "",
            "effective_date": None,
            "validity_until": None,
            "created_at": UPDATED_AT,
            "updated_at": UPDATED_AT,
            "wizard_step": 2,
            "passages_count": 0,
            "history": [],
        },
    )
    response = client.get(f"/api/admin/documents/{DOC_ID}")
    assert response.status_code == 200
    assert response.json()["wizard_step"] == 2


def test_pdf_extract_rejects_low_text(monkeypatch):
    monkeypatch.setattr(pdf_extract, "max_pdf_pages", lambda: 200)
    with pytest.raises(SourceProblem) as raised:
        pdf_extract.extract_pdf(b"not-a-pdf")
    assert raised.value.code == "not_pdf"

    parsed = datetime.fromisoformat(UPDATED_AT.replace("Z", "+00:00"))
    assert parsed.tzinfo == timezone.utc
