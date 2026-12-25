import copy
import io
import logging
import threading
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone

import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation

from app.admin import repository_admin, security
from app.admin.sources import (
    config as source_config,
    detect as source_detect,
    jobs as source_jobs,
    ocr as source_ocr,
    pdf_extract,
    router as source_router,
    storage,
    url_guard,
    web_extract,
)
from app.admin.sources.schemas import SourceProblem
from app.admin.sources.suggest import suggest_metadata
from app.main import app
from test_source_quality import ORDERED_COLUMNS, _adversarial_cases, _score_pages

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

LONG_TEXT = (
    "BUSINESS PERMIT APPLICANT GUIDE. New business permit requirements and conditions for applicants. "
    "Prototype sample from the Licensing and Permits Division. "
    "Requirements include a completed application form and valid identification. "
    "Processing continues after the complete submission has been checked."
)

WEB_HTML = (
    "<html><head><title>Business Permit Applicant Guide</title></head>"
    "<body><main><h1>BUSINESS PERMIT APPLICANT GUIDE</h1>"
    "<p>New business permit requirements and conditions for applicants.</p>"
    "<p>Prototype sample from Licensing &amp; Permits Division.</p>"
    f"<p>{LONG_TEXT}</p>"
    "</main></body></html>"
)

SUGGESTION_BLOCKS = [
    {
        "type": "paragraph",
        "page": 1,
        "text": "BUSINESS PERMIT APPLICANT GUIDE Prototype sample from Licensing & Permits Division.",
    },
    {"type": "list_item", "page": 1, "text": "completed application form"},
    {"type": "list_item", "page": 1, "text": "business registration"},
    {"type": "list_item", "page": 1, "text": "barangay clearance"},
    {"type": "list_item", "page": 1, "text": "valid identification"},
    {
        "type": "table",
        "page": 1,
        "header": ["Field", "Extracted value"],
        "rows": [
            ["Sample base fee", "₱500 — example only"],
            ["Sample processing time", "3 working days after complete submission"],
            ["Sample validity", "17 Nov–31 Dec 2026"],
            ["Source", "https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/"],
            ["Conditions", "new sole proprietorship only; renewal requirements differ."],
        ],
    },
]


def make_pdf(text: str = SAMPLE_TEXT) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_textbox(pymupdf.Rect(40, 40, 550, 780), text, fontsize=9, fontname="helv")
    data = document.tobytes()
    document.close()
    return data


def make_docx() -> bytes:
    document = Document()
    document.add_paragraph(SAMPLE_TEXT)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def make_xlsx() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Field", "Extracted value"])
    sheet.append(["Sample base fee", "₱500 — example only"])
    sheet.append(["Requirements", LONG_TEXT])
    sheet.append(["Conditions", LONG_TEXT])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def make_pptx() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "BUSINESS PERMIT APPLICANT GUIDE"
    slide.placeholders[1].text = SAMPLE_TEXT
    output = io.BytesIO()
    presentation.save(output)
    return output.getvalue()


def make_image(color: str = "white") -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (120, 80), color).save(output, format="PNG")
    return output.getvalue()


def make_jpeg() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (120, 80), "white").save(output, format="JPEG")
    return output.getvalue()


def make_csv() -> bytes:
    return (
        "Field,Extracted value\n"
        f"Requirements,\"{SAMPLE_TEXT}\"\n"
        f"Conditions,\"{LONG_TEXT}\"\n"
    ).encode("utf-8")


def make_zip(entries: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return output.getvalue()


def make_macro_docx() -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(make_docx())) as source, zipfile.ZipFile(
        output, "w", zipfile.ZIP_DEFLATED
    ) as archive:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.decode("utf-8").replace(
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
                    "application/vnd.ms-word.document.macroEnabled.main+xml",
                ).encode("utf-8")
            archive.writestr(item, data)
    return output.getvalue()


UPLOAD_FORMAT_CASES = [
    ("pdf", "pdf", "pdf", make_pdf),
    ("docx", "docx", "docx", make_docx),
    ("xlsx", "spreadsheet", "xlsx", make_xlsx),
    ("pptx", "presentation", "pptx", make_pptx),
    ("txt", "text", "txt", lambda: (LONG_TEXT * 3).encode("utf-8")),
    ("html", "webpage", "html", lambda: WEB_HTML.encode("utf-8")),
    ("csv", "spreadsheet", "csv", make_csv),
    ("png", "image", "png", make_image),
    ("jpg", "image", "jpg", make_jpeg),
]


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
        "revisions": {},
        "files": {},
        "version_note": None,
        "services": copy.deepcopy(LOOKUPS["services"]),
        "offices": copy.deepcopy(LOOKUPS["offices"]),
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

    def fake_lookups():
        lookups = copy.deepcopy(LOOKUPS)
        lookups["services"] = copy.deepcopy(state["services"])
        lookups["offices"] = copy.deepcopy(state["offices"])
        return lookups

    monkeypatch.setattr(repository_admin, "get_source_lookups", fake_lookups)

    def fake_insert_service(record):
        created = dict(record, id=str(uuid.uuid4()))
        state["services"].append(copy.deepcopy(created))
        return created

    def fake_insert_office(record):
        created = dict(record)
        state["offices"].append(copy.deepcopy(created))
        return created

    monkeypatch.setattr(repository_admin, "insert_service_record", fake_insert_service)
    monkeypatch.setattr(repository_admin, "insert_office_record", fake_insert_office)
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
    monkeypatch.setattr(
        repository_admin,
        "get_source_page_paths",
        lambda document_id: list(state["documents"].get(document_id, {}).get("page_paths") or []),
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
    def fake_update_extraction(document_id, fields):
        if document_id not in state["extractions"]:
            return None
        state["extractions"][document_id].update(fields)
        return dict(state["extractions"][document_id])

    monkeypatch.setattr(repository_admin, "update_source_extraction", fake_update_extraction)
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

    def fake_save_revision(
        document_id,
        blocks,
        changed_by,
        changed_by_name,
        summary,
        quality_report,
        quality_score,
        issues,
        expected_revision,
    ):
        current = state["extractions"].get(document_id)
        if current is None:
            raise ValueError("extraction_not_found")
        if str(state["documents"].get(document_id, {}).get("status") or "") != "draft":
            raise ValueError("revision_requires_draft")
        previous_revision = int(current.get("revision") or 1)
        if previous_revision != int(expected_revision):
            raise ValueError("revision_conflict")
        revision = previous_revision + 1
        record = {
            "id": str(uuid.uuid4()),
            "document_id": document_id,
            "revision": previous_revision,
            "blocks": copy.deepcopy(current.get("blocks") or []),
            "changed_by": changed_by,
            "changed_by_name": changed_by_name,
            "summary": summary,
            "quality": copy.deepcopy(current.get("quality") or {}),
            "quality_score": current.get("quality_score"),
            "issues": copy.deepcopy(current.get("issues") or []),
            "created_at": "2026-11-18T10:01:00+00:00",
        }
        state["revisions"].setdefault(document_id, []).append(record)
        current.update(
            {
                "blocks": copy.deepcopy(blocks),
                "revision": revision,
                "edited": True,
                "quality": copy.deepcopy(quality_report),
                "quality_score": quality_score,
                "issues": copy.deepcopy(issues),
                "needs_confirmation": bool(quality_report.get("needs_confirmation")),
            }
        )
        return {
            "document_id": document_id,
            "revision": revision,
            "previous_revision": previous_revision,
            "block_count": len(blocks),
            "edited": True,
            "confirmed": False,
        }

    monkeypatch.setattr(repository_admin, "save_extraction_revision", fake_save_revision)
    monkeypatch.setattr(
        repository_admin,
        "list_extraction_revisions",
        lambda document_id, limit=100: [
            {key: value for key, value in item.items() if key != "blocks"}
            for item in reversed(state["revisions"].get(document_id, [])[:limit])
        ],
    )
    monkeypatch.setattr(
        repository_admin,
        "get_extraction_revision",
        lambda document_id, revision: next(
            (
                copy.deepcopy(item)
                for item in state["revisions"].get(document_id, [])
                if int(item.get("revision") or 0) == int(revision)
            ),
            None,
        ),
    )

    def fake_confirm_extraction(document_id, admin_id, admin_name, confirmed_at, quality=None):
        return fake_update_extraction(
            document_id,
            {
                "status": "done",
                "error_code": None,
                "confirmed_by": admin_id,
                "confirmed_at": confirmed_at,
                "ocr_verified_by": admin_id,
                "ocr_verified_at": confirmed_at,
                "quality": quality or {},
                "needs_confirmation": False,
            },
        )

    monkeypatch.setattr(repository_admin, "confirm_extraction", fake_confirm_extraction)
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
    monkeypatch.setattr(
        storage,
        "upload_file",
        lambda document_id, sha256, data, extension="pdf", mime_type="application/pdf": state["files"].setdefault(
            storage.document_path(document_id, sha256, extension), data
        ) or storage.document_path(document_id, sha256, extension),
    )
    monkeypatch.setattr(
        storage,
        "upload_bytes",
        lambda path, data, mime_type="application/octet-stream": state["files"].setdefault(path, data) or path,
    )
    monkeypatch.setattr(
        storage,
        "download_file",
        lambda path: state["files"][path] if path in state["files"] else (_ for _ in ()).throw(SourceProblem(404, "original_not_found", "Missing")),
    )
    monkeypatch.setattr(storage, "remove_file", lambda path: state["files"].pop(path, None))
    monkeypatch.setattr(storage, "remove_pages", lambda file_path, count: None)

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


def sample_values(values: dict, **extra) -> dict:
    return {
        "values": values,
        "mode": "continue",
        "expected_updated_at": UPDATED_AT,
        **extra,
    }


def complete_values() -> dict:
    return {
        "service_id": SERVICE_ID,
        "doc_category": "applicant_guide",
        "office_code": "L&P",
        "document_date": "2026-11-17",
        "fees": "₱500 — example only",
        "processing_time": "3 working days",
        "valid_from": "2026-11-17",
        "valid_until": "2026-12-31",
        "source_url": "https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/",
        "requirements": ["valid identification"],
        "conditions": "New sole proprietorship only; renewal follows a different process.",
    }


def create_draft(client):
    created = upload(client)
    assert created.status_code == 200
    return created.json()["id"]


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


def test_upload_rejects_unsafe_file_and_enforces_csrf(client, source_environment):
    login(client)
    response = client.post(
        "/api/admin/sources/upload",
        files={"file": ("guide.exe", b"MZ executable", "application/octet-stream")},
        headers=CSRF,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "executable_file"

    response = client.post(
        "/api/admin/sources/upload",
        files={"file": ("guide.pdf", make_pdf(), "application/pdf")},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"


@pytest.mark.parametrize("correct_extension", [True, False], ids=["right-extension", "wrong-extension"])
@pytest.mark.parametrize(
    "source_format,doc_type,expected_format,data_factory",
    UPLOAD_FORMAT_CASES,
    ids=[case[0] for case in UPLOAD_FORMAT_CASES],
)
def test_upload_accepts_detected_formats_regardless_of_filename(
    client,
    source_environment,
    monkeypatch,
    correct_extension,
    source_format,
    doc_type,
    expected_format,
    data_factory,
):
    monkeypatch.setattr(repository_admin, "find_source_duplicate", lambda column, value: None)
    login(client)
    filename = f"guide.{source_format if correct_extension else 'bin'}"
    response = client.post(
        "/api/admin/sources/upload",
        files={"file": (filename, data_factory(), "application/octet-stream")},
        headers=CSRF,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["doc_type"] == doc_type
    assert body["source_format"] == expected_format


@pytest.mark.parametrize(
    "filename,data,code,message,log_line",
    [
        (
            "guide.pdf",
            b"MZ executable",
            "executable_file",
            "Detected: .exe (not accepted)",
            "source_rejected code=executable_file format=exe reason=executable",
        ),
        (
            "guide.zip",
            make_zip({"readme.txt": b"hello"}),
            "archive_file",
            "Compressed archives are not accepted.",
            "source_rejected code=archive_file format=zip reason=archive",
        ),
        (
            "guide.docm",
            make_macro_docx(),
            "macro_enabled_file",
            "Macro-enabled files are not accepted.",
            "source_rejected code=macro_enabled_file format=zip reason=macro",
        ),
        (
            "guide.pdf",
            b"",
            "empty_file",
            "The selected file is empty.",
            "source_rejected code=empty_file format=none reason=empty_file",
        ),
    ],
    ids=["exe-as-pdf", "zip", "macro-docm", "empty"],
)
def test_upload_refusals_include_detected_type_and_log(
    client,
    source_environment,
    caplog,
    filename,
    data,
    code,
    message,
    log_line,
):
    login(client)
    with caplog.at_level(logging.INFO, logger="app.admin.sources.schemas"):
        response = client.post(
            "/api/admin/sources/upload",
            files={"file": (filename, data, "application/octet-stream")},
            headers=CSRF,
        )
    assert response.status_code == 422
    body = response.json()["detail"]
    assert body["code"] == code
    assert message in body["message"]
    records = [record.getMessage() for record in caplog.records if "source_rejected" in record.getMessage()]
    assert records == [log_line]
    assert filename not in caplog.text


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
    source_environment["extractions"][created["id"]]["blocks"] = copy.deepcopy(SUGGESTION_BLOCKS)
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


def test_metadata_response_exposes_structured_suggestions(client, source_environment):
    login(client)
    created = upload(client).json()
    source_environment["extractions"][created["id"]]["blocks"] = copy.deepcopy(SUGGESTION_BLOCKS)
    metadata = client.get(f"/api/admin/sources/{created['id']}/metadata").json()
    assert metadata["clean_text_available"] is True
    assert metadata["extraction_revision"] >= 1
    assert metadata["field_suggestions"]["service"]["value"] == SERVICE_ID
    assert metadata["field_suggestions"]["fees"]["display"] != "N/A"
    assert metadata["field_suggestions"]["fees"]["value"]
    assert "confirmed_absent" in metadata["field_suggestions"]["fees"]


def test_metadata_confirm_absent_stores_null_not_text(client, source_environment):
    login(client)
    created = upload(client).json()
    values = complete_values()
    values["processing_time"] = "N/A"
    response = client.patch(
        f"/api/admin/sources/{created['id']}/metadata",
        json=sample_values(values, confirm_absent={"processing_time": True}),
        headers=CSRF,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["field_status"]["processing_time"] == "admin_confirmed_absent"
    entry = body["field_suggestions"]["processing_time"]
    assert entry["value"] is None
    assert entry["display"] == "N/A"
    assert entry["confirmed_absent"] is True
    document = source_environment["documents"][created["id"]]
    assert document["field_status"]["processing_time"] == "admin_confirmed_absent"
    assert "processing_time" not in document["service_fields"]
    assert document["service_fields"]["fees"] == "₱500 — example only"


def test_metadata_continue_saves_complete_values(client, source_environment):
    login(client)
    created = upload(client).json()
    response = client.patch(
        f"/api/admin/sources/{created['id']}/metadata",
        json=sample_values(complete_values()),
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["wizard_step"] == 4
    assert source_environment["documents"][created["id"]]["service_id"] == SERVICE_ID


def test_metadata_confirm_absent_service_uses_field_status(client, source_environment):
    login(client)
    created = upload(client).json()
    values = complete_values()
    values.pop("service_id")
    response = client.patch(
        f"/api/admin/sources/{created['id']}/metadata",
        json=sample_values(values, confirm_absent={"service": True}),
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["field_status"]["service"] == "admin_confirmed_absent"
    assert "service_id" not in source_environment["documents"][created["id"]]["service_fields"]


def test_metadata_rejects_placeholder_values(client, source_environment):
    login(client)
    created = upload(client).json()
    values = complete_values()
    values["fees"] = "N/A"
    response = client.patch(
        f"/api/admin/sources/{created['id']}/metadata",
        json=sample_values(values),
        headers=CSRF,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "validation_failed"
    assert "fees" in response.json()["detail"]["fields"]


def test_metadata_refresh_endpoint_rebuilds_suggestions(client, source_environment, monkeypatch):
    login(client)
    created = upload(client).json()
    source_environment["extractions"][created["id"]]["blocks"] = copy.deepcopy(SUGGESTION_BLOCKS)
    monkeypatch.setattr(
        repository_admin,
        "upsert_document_clean_text",
        lambda row: source_environment.setdefault("clean_text", {}).update({row["document_id"]: row}),
    )
    monkeypatch.setattr(
        repository_admin,
        "replace_document_field_suggestions",
        lambda document_id, revision, rows: source_environment.setdefault("suggestions", {}).update({document_id: rows}),
    )
    monkeypatch.setattr(
        repository_admin,
        "list_document_field_suggestions",
        lambda document_id: source_environment.get("suggestions", {}).get(document_id, []),
    )
    monkeypatch.setattr(
        repository_admin,
        "get_document_clean_text",
        lambda document_id: source_environment.get("clean_text", {}).get(document_id),
    )
    response = client.post(
        f"/api/admin/sources/{created['id']}/metadata/suggest/refresh",
        headers=CSRF,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["field_suggestions"]["fees"]["value"]
    assert body["clean_text"]["text"]
    assert source_environment["suggestions"][created["id"]]
    assert source_environment["clean_text"][created["id"]]["text_sha256"]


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


def test_suggestions_are_pure_and_fixture_values_match(client):
    suggestions = suggest_metadata(copy.deepcopy(SUGGESTION_BLOCKS), LOOKUPS, "pdf")
    values = suggestions["values"]
    assert values["service_id"] == SERVICE_ID
    assert values["office_code"] == "L&P"
    assert values["doc_category"] == "applicant_guide"
    assert values["document_date"] == "2026-11-17"
    assert values["valid_from"] == "2026-11-17"
    assert values["valid_until"] == "2026-12-31"
    assert values["fees"] == "₱500 — example only"
    assert values["processing_time"] == "3 working days after complete submission"
    assert values["source_url"] == "https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/"
    assert values["conditions"] == "new sole proprietorship only; renewal requirements differ."
    assert values["requirements"] == [
        "completed application form",
        "business registration",
        "barangay clearance",
        "valid identification",
    ]


def test_suggestions_follow_different_extracted_content():
    lookups = copy.deepcopy(LOOKUPS)
    sanitary_id = "55555555-5555-5555-5555-555555555555"
    lookups["services"].append(
        {
            "id": sanitary_id,
            "name": "Sanitary Permit",
            "short_name": "Sanitary permit",
            "is_demo": False,
        }
    )
    blocks = [
        {
            "type": "paragraph",
            "page": 1,
            "text": "SANITARY PERMIT APPLICANT GUIDE City Health Office.",
        },
        {"type": "list_item", "page": 1, "text": "Valid identification"},
        {
            "type": "table",
            "page": 1,
            "header": ["Field", "Extracted value"],
            "rows": [
                ["Sample base fee", "₱150 — example only"],
                ["Sample validity", "01 Jan–31 Dec 2027"],
                ["Conditions", "Health clearance required."],
            ],
        },
    ]

    values = suggest_metadata(blocks, lookups, "pdf")["values"]

    assert values["service_id"] == sanitary_id
    assert values["service_id"] != SERVICE_ID
    assert values["office_code"] == "CHO"
    assert values["fees"] == "₱150 — example only"
    assert values["valid_from"] == "2027-01-01"
    assert values["valid_until"] == "2027-12-31"
    assert values["conditions"] == "Health clearance required."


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


def test_typed_service_and_office_names_link_existing_records(client, source_environment):
    login(client)
    document_id = create_draft(client)
    values = complete_values()
    values.pop("service_id")
    values.pop("office_code")
    values["service_name_text"] = "  BUSINESS   permit "
    values["office_name_text"] = "  l&p  "

    response = client.patch(
        f"/api/admin/sources/{document_id}/metadata",
        json=sample_values(values),
        headers=CSRF,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["service_created"] is False
    assert body["office_created"] is False
    document = source_environment["documents"][document_id]
    assert document["service_id"] == SERVICE_ID
    assert document["office_code"] == "L&P"
    assert not [entry for entry in source_environment["audit"] if entry["action"] in {"service_created", "office_created"}]


def test_typed_new_service_uses_defaults_and_audit_name(client, source_environment):
    login(client)
    document_id = create_draft(client)
    values = complete_values()
    values.pop("service_id")
    values["service_name_text"] = "Zamboanga Permit Assistance"

    response = client.patch(
        f"/api/admin/sources/{document_id}/metadata",
        json=sample_values(values),
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["service_created"] is True
    created = source_environment["services"][-1]
    assert created["short_name"] == "Zamboanga Permit Assistance"[:24]
    assert created["name_i18n"] == {"en": "Zamboanga Permit Assistance"}
    assert created["keywords"] == ["zamboanga permit assistance"]
    assert created["exclude_keywords"] == []
    assert created["required_fields"] == [
        "requirements",
        "office",
        "fees",
        "processing_time",
        "conditions",
    ]
    assert created["is_demo"] is False
    assert source_environment["documents"][document_id]["service_id"] == created["id"]
    audit = [entry for entry in source_environment["audit"] if entry["action"] == "service_created"]
    assert len(audit) == 1
    assert audit[0]["entity_title"] == "Zamboanga Permit Assistance"
    assert audit[0]["summary"] == "Service created"


def test_near_duplicate_service_requires_confirmation(client, source_environment):
    login(client)
    document_id = create_draft(client)
    values = complete_values()
    values.pop("service_id")
    values["service_name_text"] = "Bussiness permit"

    response = client.patch(
        f"/api/admin/sources/{document_id}/metadata",
        json=sample_values(values),
        headers=CSRF,
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "possible_duplicate"
    assert "Similar to existing:" in detail["fields"]["service"]
    assert len(source_environment["services"]) == 1

    confirmed = client.patch(
        f"/api/admin/sources/{document_id}/metadata",
        json=sample_values(values, confirm_new_service=True),
        headers=CSRF,
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["service_created"] is True
    assert len(source_environment["services"]) == 2


def test_near_duplicate_office_returns_office_field(client, source_environment):
    login(client)
    document_id = create_draft(client)
    values = complete_values()
    values.pop("office_code")
    values["office_name_text"] = "City Health Ofice"

    response = client.patch(
        f"/api/admin/sources/{document_id}/metadata",
        json=sample_values(values),
        headers=CSRF,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "possible_duplicate"
    assert "Similar to existing:" in response.json()["detail"]["fields"]["office"]
    assert len(source_environment["offices"]) == 2


def test_draft_mode_stores_typed_names_without_creating_records(client, source_environment):
    login(client)
    document_id = create_draft(client)
    response = client.patch(
        f"/api/admin/sources/{document_id}/metadata",
        json={
            "values": {
                "service_name_text": "Brand New Service",
                "office_name_text": "Brand New Office",
            },
            "mode": "draft",
            "expected_updated_at": UPDATED_AT,
        },
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["wizard_step"] == 1
    service_fields = source_environment["documents"][document_id]["service_fields"]
    assert service_fields["service_name_text"] == "Brand New Service"
    assert service_fields["office_name_text"] == "Brand New Office"
    assert len(source_environment["services"]) == 1
    assert len(source_environment["offices"]) == 2


def test_typed_lookup_text_validation(client, source_environment):
    login(client)
    document_id = create_draft(client)
    cases = [
        ("service_name_text", "Bad\nName", "service"),
        ("service_name_text", "x" * 121, "service"),
        ("office_name_text", "Bad\x00Name", "office"),
    ]
    for key, value, field in cases:
        values = complete_values()
        values.pop("service_id" if key == "service_name_text" else "office_code")
        values[key] = value
        response = client.patch(
            f"/api/admin/sources/{document_id}/metadata",
            json=sample_values(values),
            headers=CSRF,
        )
        assert response.status_code == 422
        assert field in response.json()["detail"]["fields"]

    both = complete_values()
    both["service_name_text"] = "Another Service"
    response = client.patch(
        f"/api/admin/sources/{document_id}/metadata",
        json=sample_values(both),
        headers=CSRF,
    )
    assert response.status_code == 422
    assert "service" in response.json()["detail"]["fields"]


def test_source_record_creation_rate_limit(client, source_environment, monkeypatch):
    login(client)
    monkeypatch.setattr(security, "SOURCE_CREATE_MAX_REQUESTS", 1)

    first_id = create_draft(client)
    first_values = complete_values()
    first_values.pop("service_id")
    first_values["service_name_text"] = "First Custom Service"
    first = client.patch(
        f"/api/admin/sources/{first_id}/metadata",
        json=sample_values(first_values),
        headers=CSRF,
    )
    assert first.status_code == 200

    second_id = create_draft(client)
    second_values = complete_values()
    second_values.pop("office_code")
    second_values["office_name_text"] = "Second Custom Office"
    second = client.patch(
        f"/api/admin/sources/{second_id}/metadata",
        json=sample_values(second_values),
        headers=CSRF,
    )
    assert second.status_code == 429
    assert second.json()["detail"]["code"] == "rate_limited"
    assert len(source_environment["offices"]) == 2


def test_generated_office_codes_are_unique(client, source_environment):
    login(client)
    for office_name, expected_code in (
        ("Dapitan City Hall", "DCH"),
        ("Dapitan Community Hospital", "DCH2"),
    ):
        document_id = create_draft(client)
        values = complete_values()
        values.pop("office_code")
        values["office_name_text"] = office_name
        response = client.patch(
            f"/api/admin/sources/{document_id}/metadata",
            json=sample_values(values),
            headers=CSRF,
        )
        assert response.status_code == 200
        assert response.json()["office_created"] is True
        assert source_environment["documents"][document_id]["office_code"] == expected_code


def test_service_creation_race_reuses_inserted_record(client, source_environment, monkeypatch):
    login(client)
    document_id = create_draft(client)
    racing_id = "55555555-5555-5555-5555-555555555555"

    def racing_insert(record):
        created = dict(record, id=racing_id)
        source_environment["services"].append(created)
        raise RuntimeError("duplicate key")

    monkeypatch.setattr(repository_admin, "insert_service_record", racing_insert)
    values = complete_values()
    values.pop("service_id")
    values["service_name_text"] = "Racing Service"

    response = client.patch(
        f"/api/admin/sources/{document_id}/metadata",
        json=sample_values(values),
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["service_created"] is False
    assert source_environment["documents"][document_id]["service_id"] == racing_id
    assert not [entry for entry in source_environment["audit"] if entry["action"] == "service_created"]


def test_pdf_extract_rejects_low_text(monkeypatch):
    monkeypatch.setattr(pdf_extract, "max_pdf_pages", lambda: 200)
    with pytest.raises(SourceProblem) as raised:
        pdf_extract.extract_pdf(b"not-a-pdf")
    assert raised.value.code == "not_pdf"

    parsed = datetime.fromisoformat(UPDATED_AT.replace("Z", "+00:00"))
    assert parsed.tzinfo == timezone.utc


@pytest.mark.parametrize(
    "filename, data, doc_type, source_format, method",
    [
        ("guide.docx", make_docx(), "docx", "docx", "docx"),
        ("fees.xlsx", make_xlsx(), "spreadsheet", "xlsx", "spreadsheet"),
        ("guide.pptx", make_pptx(), "presentation", "pptx", "presentation"),
        ("guide.csv", f"Field,Extracted value\nSample base fee,₱500\nRequirements,{LONG_TEXT}\n".encode(), "spreadsheet", "csv", "spreadsheet"),
        ("guide.txt", LONG_TEXT.encode(), "text", "txt", "text"),
        ("guide.md", f"# BUSINESS PERMIT APPLICANT GUIDE\n\n{LONG_TEXT}".encode(), "text", "md", "text"),
        ("guide.html", WEB_HTML.encode(), "webpage", "html", "html"),
        ("guide.rtf", f"{{\\rtf1\\ansi {LONG_TEXT}}}".encode(), "text", "rtf", "text"),
    ],
)
def test_upload_supports_non_pdf_formats(client, source_environment, filename, data, doc_type, source_format, method):
    login(client)
    response = client.post(
        "/api/admin/sources/upload",
        files={"file": (filename, data, "application/octet-stream")},
        headers=CSRF,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["doc_type"] == doc_type
    assert body["source_format"] == source_format
    extraction = source_environment["extractions"][body["id"]]
    assert extraction["status"] == "done"
    assert extraction["method"] == method
    assert extraction["blocks"]


def test_detect_legacy_office_containers():
    old_word = source_detect.detect_format(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"WORDDOCUMENT" + b"\x00" * 64)
    old_excel = source_detect.detect_format(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"WORKBOOK" + b"\x00" * 64)
    assert old_word["format"] == "doc"
    assert old_excel["format"] == "xls"


def test_upload_rejects_archive_and_macro_files(client, source_environment):
    login(client)
    archive = client.post(
        "/api/admin/sources/upload",
        files={"file": ("bundle.zip", make_zip({"note.txt": b"hello"}), "application/zip")},
        headers=CSRF,
    )
    assert archive.status_code == 422
    assert archive.json()["detail"]["code"] == "archive_file"

    macro = client.post(
        "/api/admin/sources/upload",
        files={"file": ("guide.zip", make_zip({"vbaProject.bin": b"macro"}), "application/zip")},
        headers=CSRF,
    )
    assert macro.status_code == 422
    assert macro.json()["detail"]["code"] == "macro_enabled_file"


def test_upload_rejects_password_protected_office_file(client, source_environment):
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    settings = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:documentProtection w:edit="readOnly" w:enforcement="1"/>'
        "</w:settings>"
    )
    data = make_zip({"[Content_Types].xml": content_types.encode(), "word/settings.xml": settings.encode()})
    login(client)
    response = client.post(
        "/api/admin/sources/upload",
        files={"file": ("guide.docx", data, "application/octet-stream")},
        headers=CSRF,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "password_protected"


def test_detect_rejects_zip_bomb(client, source_environment, monkeypatch):
    monkeypatch.setattr(source_detect, "max_decompressed_mb", lambda: 1)
    data = make_zip({"large.txt": b"0" * (2 * 1024 * 1024)})
    with pytest.raises(SourceProblem) as raised:
        source_detect.detect_format(data)
    assert raised.value.code == "zip_bomb"


def test_detect_rejects_too_many_zip_entries(client, source_environment, monkeypatch):
    monkeypatch.setattr(source_detect, "max_zip_entries", lambda: 1)
    data = make_zip({"one.txt": b"one", "two.txt": b"two"})
    with pytest.raises(SourceProblem) as raised:
        source_detect.detect_format(data)
    assert raised.value.code == "zip_bomb"


def test_upload_rejects_mixed_and_too_many_files(client, source_environment, monkeypatch):
    login(client)
    mixed = client.post(
        "/api/admin/sources/upload",
        files=[
            ("file", ("guide.pdf", make_pdf(), "application/pdf")),
            ("files", ("page.png", make_image(), "image/png")),
        ],
        headers=CSRF,
    )
    assert mixed.status_code == 422
    assert mixed.json()["detail"]["code"] == "mixed_file_types"

    monkeypatch.setattr(source_config, "max_files_per_upload", lambda: 1)
    too_many = client.post(
        "/api/admin/sources/upload",
        files=[
            ("files", ("page-1.png", make_image("white"), "image/png")),
            ("files", ("page-2.png", make_image("black"), "image/png")),
        ],
        headers=CSRF,
    )
    assert too_many.status_code == 422
    assert too_many.json()["detail"]["code"] == "too_many_files"


def test_upload_reports_ocr_install_hint_for_multiple_images(client, source_environment, monkeypatch):
    monkeypatch.setattr(source_ocr, "available", lambda: False)
    login(client)
    response = client.post(
        "/api/admin/sources/upload",
        files=[
            ("files", ("page-1.png", make_image("white"), "image/png")),
            ("files", ("page-2.png", make_image("black"), "image/png")),
        ],
        headers=CSRF,
    )
    assert response.status_code == 422
    body = response.json()
    assert body["detail"]["code"] == "ocr_unavailable"
    assert body["detail"]["message"] == (
        "OCR is not installed on the server. Install Tesseract OCR, add the eng, fil and ceb language packs, "
        "then set TESSERACT_CMD if it is not on PATH."
    )


def test_multi_image_upload_completes_ocr_and_can_be_verified(client, source_environment, monkeypatch):
    fake_ocr = {
        "blocks": [
            {"type": "paragraph", "page": 1, "text": SAMPLE_TEXT},
            {"type": "paragraph", "page": 2, "text": "Second scanned page of the applicant guide."},
        ],
        "page_count": 2,
        "warnings": [],
        "ocr_confidence": 88.5,
        "ocr_engine": "tesseract",
        "low_confidence_pages": [2],
    }
    monkeypatch.setattr(source_ocr, "available", lambda: True)
    monkeypatch.setattr(source_ocr, "recognize_pages", lambda pages, *args, **kwargs: fake_ocr)
    login(client)
    response = client.post(
        "/api/admin/sources/upload",
        files=[
            ("files", ("page-1.png", make_image("white"), "image/png")),
            ("files", ("page-2.png", make_image("black"), "image/png")),
        ],
        headers=CSRF,
    )
    assert response.status_code == 200, response.text
    created = response.json()
    assert created["page_count"] == 2
    assert created["extraction_status"]["status"] == "processing"

    job = source_jobs.get(created["id"])
    assert source_jobs.wait(job, 5) is True
    status = client.get(f"/api/admin/sources/{created['id']}/extraction-status")
    assert status.json()["extraction_status"]["status"] == "done"

    extraction = client.get(f"/api/admin/sources/{created['id']}/extraction")
    body = extraction.json()
    assert body["page_count"] == 2
    assert body["ocr"]["used"] is True
    assert body["ocr"]["confidence"] == 88.5
    assert body["ocr"]["low_confidence_pages"] == [2]

    page = client.get(f"/api/admin/sources/{created['id']}/page/2.png")
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("image/png")

    verification = client.post(
        f"/api/admin/sources/{created['id']}/ocr-verify",
        json={"confirmed": True},
        headers=CSRF,
    )
    assert verification.status_code == 200
    assert verification.json()["ocr"]["verified"] is True
    assert source_environment["audit"][-1]["action"] == "source_ocr_verified"


def test_multi_image_retry_reuses_all_stored_pages_in_order(client, source_environment, monkeypatch):
    recognized: list[list[bytes]] = []

    def recognize_pages(pages, *args, **kwargs):
        page_data = list(pages)
        recognized.append(page_data)
        return {
            "blocks": [
                {"type": "paragraph", "page": index, "text": SAMPLE_TEXT}
                for index in range(1, len(page_data) + 1)
            ],
            "page_count": len(page_data),
            "warnings": [],
            "ocr_confidence": 91.0,
            "ocr_engine": "tesseract",
            "low_confidence_pages": [],
        }

    monkeypatch.setattr(source_ocr, "available", lambda: True)
    monkeypatch.setattr(source_ocr, "recognize_pages", recognize_pages)
    login(client)
    response = client.post(
        "/api/admin/sources/upload",
        files=[
            ("files", ("page-1.png", make_image("white"), "image/png")),
            ("files", ("page-2.png", make_image("black"), "image/png")),
            ("files", ("page-3.png", make_image("red"), "image/png")),
        ],
        headers=CSRF,
    )
    assert response.status_code == 200, response.text
    document_id = response.json()["id"]
    document = source_environment["documents"][document_id]
    paths = document["page_paths"]
    assert len(paths) == 3
    assert paths[0] == document["file_path"]
    assert all(path in source_environment["files"] for path in paths)
    assert source_jobs.wait(source_jobs.get(document_id), 5) is True
    assert len(recognized[-1]) == 3

    source_environment["extractions"][document_id].update(
        {"status": "failed", "error_code": "extraction_failed"}
    )
    retried = client.post(
        f"/api/admin/sources/{document_id}/extraction/retry",
        headers=CSRF,
    )
    assert retried.status_code == 200, retried.text
    assert source_jobs.wait(source_jobs.get(document_id), 5) is True
    assert len(recognized[-1]) == 3
    assert source_environment["extractions"][document_id]["page_count"] == 3


def test_ocr_verify_rejects_non_ocr_source(client, source_environment):
    login(client)
    created = upload(client).json()
    response = client.post(
        f"/api/admin/sources/{created['id']}/ocr-verify",
        json={"confirmed": True},
        headers=CSRF,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "not_ocr"


def test_extraction_retry_and_stale_status(client, source_environment):
    login(client)
    created = upload(client).json()
    source_environment["extractions"][created["id"]].update(
        {"status": "failed", "error_code": "extraction_failed"}
    )
    response = client.post(
        f"/api/admin/sources/{created['id']}/extraction/retry",
        headers=CSRF,
    )
    assert response.status_code == 200
    assert response.json()["extraction_status"]["status"] == "done"
    assert source_environment["audit"][-1]["action"] == "source_extraction_retried"

    stale = upload(client, make_pdf(LONG_TEXT)).json()
    source_environment["extractions"][stale["id"]].update(
        {"status": "processing", "error_code": None, "extracted_at": "2020-01-01T00:00:00+00:00"}
    )
    source_jobs.cancel(stale["id"])
    status = client.get(f"/api/admin/sources/{stale['id']}/extraction-status")
    assert status.status_code == 200
    state = status.json()["extraction_status"]
    assert state["status"] == "failed"
    assert state["error_code"] == "extraction_interrupted"


def test_long_extraction_writes_heartbeat(client, source_environment, monkeypatch):
    clock = {"value": datetime(2026, 11, 30, 0, 0, 0, tzinfo=timezone.utc)}

    def app_now():
        return clock["value"].isoformat()

    monkeypatch.setattr(source_jobs, "app_now", app_now)
    monkeypatch.setattr(source_router, "app_now", app_now)
    monkeypatch.setattr(source_jobs, "HEARTBEAT_SECONDS", 0.01)
    release = threading.Event()

    def slow_extract(data, detection, filename, pages=None):
        release.wait(2)
        return {
            "blocks": [{"type": "paragraph", "page": 1, "text": SAMPLE_TEXT}],
            "page_count": 1,
            "char_count": len(SAMPLE_TEXT),
        }

    monkeypatch.setattr(source_jobs, "extract_source", slow_extract)
    login(client)
    response = client.post(
        "/api/admin/sources/upload",
        files={"file": ("scan.png", make_image(), "image/png")},
        headers=CSRF,
    )
    assert response.status_code == 200, response.text
    document_id = response.json()["id"]
    job = source_jobs.get(document_id)
    assert job is not None
    initial = source_environment["extractions"][document_id]["extracted_at"]

    clock["value"] += timedelta(seconds=30)
    deadline = time.monotonic() + 2
    while (
        source_environment["extractions"][document_id]["extracted_at"] == initial
        and time.monotonic() < deadline
    ):
        time.sleep(0.01)
    assert source_environment["extractions"][document_id]["extracted_at"] == app_now()

    release.set()
    assert source_jobs.wait(job, 5) is True
    assert source_environment["extractions"][document_id]["status"] == "done"


def test_stale_job_can_be_retried_with_fake_clock(client, source_environment, monkeypatch):
    clock = {"value": datetime(2026, 11, 30, 0, 0, 0, tzinfo=timezone.utc)}

    def app_now():
        return clock["value"].isoformat()

    monkeypatch.setattr(source_jobs, "app_now", app_now)
    monkeypatch.setattr(source_router, "app_now", app_now)
    login(client)
    created = upload(client).json()
    document_id = created["id"]
    source_jobs.cancel(document_id)
    source_environment["extractions"][document_id].update(
        {"status": "processing", "error_code": None, "extracted_at": app_now()}
    )

    clock["value"] += timedelta(seconds=119)
    pending = client.get(f"/api/admin/sources/{document_id}/extraction-status")
    assert pending.json()["extraction_status"]["status"] == "processing"

    clock["value"] += timedelta(seconds=2)
    stale = client.get(f"/api/admin/sources/{document_id}/extraction-status")
    state = stale.json()["extraction_status"]
    assert state["status"] == "failed"
    assert state["error_code"] == "extraction_interrupted"

    retried = client.post(f"/api/admin/sources/{document_id}/extraction/retry", headers=CSRF)
    assert retried.status_code == 200, retried.text
    assert source_jobs.wait(source_jobs.get(document_id), 5) is True
    assert source_environment["extractions"][document_id]["status"] == "done"


def _part_c_block(block_id: str, text: str, *, page: int = 1, bbox=None) -> dict:
    bbox = bbox or [5, 5, 80, 30]
    return {
        "id": block_id,
        "type": "paragraph",
        "text": text,
        "page": page,
        "bbox": bbox,
        "source": {"page": page, "bbox": bbox, "source": "text"},
        "confidence": 0.99,
    }


def _part_c_document(client, source_environment, *, blocks=None):
    document_id = create_draft(client)
    job = source_jobs.get(document_id)
    if job is not None:
        assert source_jobs.wait(job, 5) is True
    extraction = source_environment["extractions"][document_id]
    extraction.update(
        {
            "status": "done",
            "error_code": None,
            "blocks": blocks or [],
            "revision": 1,
            "edited": False,
            "quality": {},
            "quality_score": 100.0,
            "issues": [],
            "extractor_version": "schema-v2-quality-v1",
            "schema_version": 2,
        }
    )
    return document_id


def test_extraction_paging_and_block_source_crop(client, source_environment):
    login(client)
    blocks = [_part_c_block(f"block-{index}", f"Block {index}") for index in range(250)]
    document_id = _part_c_document(client, source_environment, blocks=blocks)

    paged = client.get(f"/api/admin/sources/{document_id}/extraction?page=2&per_page=200")
    assert paged.status_code == 200
    body = paged.json()
    assert len(body["blocks"]) == 50
    assert body["total_blocks"] == 250
    assert body["total_pages"] == 2
    assert body["page"] == 2
    assert body["schema_version"] == 2

    cropped = client.get(f"/api/admin/sources/{document_id}/extraction/blocks/{blocks[0]['id']}/source")
    assert cropped.status_code == 200
    assert cropped.headers["content-type"].startswith("image/png")
    assert Image.open(io.BytesIO(cropped.content)).width > 0

    missing = client.get(f"/api/admin/sources/{document_id}/extraction/blocks/no-such-block/source")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "block_not_found"


def test_extraction_edit_revision_revert_confirm_and_advance(client, source_environment):
    login(client)
    first = _part_c_block("first", "Original text")
    second = _part_c_block("second", "Second text")
    document_id = _part_c_document(client, source_environment, blocks=[first, second])

    edited = client.patch(
        f"/api/admin/sources/{document_id}/extraction/blocks",
        headers=CSRF,
        json={
            "expected_revision": 1,
            "operations": [
                {"op": "edit_text", "block_id": "first", "text": "Corrected text"}
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    edited_body = edited.json()
    assert edited_body["extraction"]["revision"] == 2
    assert edited_body["extraction"]["blocks"][0]["text"] == "Corrected text"
    assert edited_body["operation_counts"] == {"edit_text": 1}
    assert any(
        item["action"] == "source_extraction_edited" and "edit_text=1" in item["summary"]
        for item in source_environment["audit"]
    )

    stale = client.patch(
        f"/api/admin/sources/{document_id}/extraction/blocks",
        headers=CSRF,
        json={
            "expected_revision": 1,
            "operations": [
                {"op": "edit_text", "block_id": "second", "text": "Changed twice"}
            ],
        },
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "revision_conflict"

    revisions = client.get(f"/api/admin/sources/{document_id}/extraction/revisions")
    assert revisions.status_code == 200
    assert [item["revision"] for item in revisions.json()["revisions"]] == [1]

    reverted = client.post(
        f"/api/admin/sources/{document_id}/extraction/revert",
        headers=CSRF,
        json={"revision": 1},
    )
    assert reverted.status_code == 200, reverted.text
    assert reverted.json()["extraction"]["revision"] == 3
    assert reverted.json()["extraction"]["blocks"][0]["text"] == "Original text"

    confirmed = client.post(
        f"/api/admin/sources/{document_id}/extraction/confirm",
        headers=CSRF,
        json={"confirmed": True, "acknowledged_issue_codes": []},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["confirmed"]["by"] == "Ana Reyes"
    assert confirmed.json()["extraction"]["confirmed_by"] == PROFILE["user_id"]

    advanced = client.post(
        f"/api/admin/sources/{document_id}/advance",
        headers=CSRF,
        json={"from_step": 2},
    )
    assert advanced.status_code == 200, advanced.text
    assert advanced.json()["wizard_step"] == 3


def test_extraction_edit_rejects_invalid_operations(client, source_environment):
    login(client)
    document_id = _part_c_document(
        client,
        source_environment,
        blocks=[_part_c_block("only", "Text")],
    )
    response = client.patch(
        f"/api/admin/sources/{document_id}/extraction/blocks",
        headers=CSRF,
        json={
            "expected_revision": 1,
            "operations": [{"op": "not_an_operation", "block_id": "only"}],
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "extraction_edit_invalid"


def test_extraction_confirmation_blocks_advance_with_issues(client, source_environment):
    login(client)
    document_id = _part_c_document(
        client,
        source_environment,
        blocks=[_part_c_block("only", "Text")],
    )
    source_environment["extractions"][document_id].update(
        {
            "status": "needs_confirmation",
            "needs_confirmation": True,
            "quality": {"needs_confirmation": True},
            "issues": [{"code": "missing_amount", "severity": "high", "message": "Amount missing"}],
        }
    )

    blocked = client.post(
        f"/api/admin/sources/{document_id}/advance",
        headers=CSRF,
        json={"from_step": 2},
    )
    assert blocked.status_code == 422
    assert blocked.json()["detail"]["code"] == "extraction_has_blocking_issues"

    unacknowledged = client.post(
        f"/api/admin/sources/{document_id}/extraction/confirm",
        headers=CSRF,
        json={"confirmed": True, "acknowledged_issue_codes": []},
    )
    assert unacknowledged.status_code == 422
    assert unacknowledged.json()["detail"]["code"] == "extraction_has_blocking_issues"

    acknowledged = client.post(
        f"/api/admin/sources/{document_id}/extraction/confirm",
        headers=CSRF,
        json={"confirmed": True, "acknowledged_issue_codes": ["missing_amount"]},
    )
    assert acknowledged.status_code == 200, acknowledged.text

    advanced = client.post(
        f"/api/admin/sources/{document_id}/advance",
        headers=CSRF,
        json={"from_step": 2},
    )
    assert advanced.status_code == 200, advanced.text


@pytest.mark.parametrize("case,pages,expected_code", _adversarial_cases())
def test_adversarial_quality_blocks_continue_until_acknowledged(
    client, source_environment, case, pages, expected_code
):
    login(client)
    result = _score_pages(pages, {1: ORDERED_COLUMNS} if case == "wrong column order" else None)
    blocking = sorted({
        str(issue["code"])
        for issue in result["issues"]
        if issue["severity"] == "high" and issue["code"]
    })
    assert expected_code in blocking
    document_id = _part_c_document(client, source_environment, blocks=result["blocks"])
    extraction = source_environment["extractions"][document_id]
    extraction.update(
        {
            "status": "needs_confirmation",
            "needs_confirmation": True,
            "quality": result["quality"],
            "quality_score": result["quality_score"],
            "issues": result["issues"],
        }
    )

    blocked = client.post(
        f"/api/admin/sources/{document_id}/advance",
        headers=CSRF,
        json={"from_step": 2},
    )
    assert blocked.status_code == 422
    assert blocked.json()["detail"]["code"] == "extraction_has_blocking_issues"

    confirmed = client.post(
        f"/api/admin/sources/{document_id}/extraction/confirm",
        headers=CSRF,
        json={"confirmed": True, "acknowledged_issue_codes": blocking},
    )
    assert confirmed.status_code == 200, confirmed.text

    advanced = client.post(
        f"/api/admin/sources/{document_id}/advance",
        headers=CSRF,
        json={"from_step": 2},
    )
    assert advanced.status_code == 200, advanced.text


def test_extraction_review_endpoints_require_admin_session(client, source_environment):
    document_id = _part_c_document_without_login(client, source_environment)
    assert client.get(f"/api/admin/sources/{document_id}/extraction").status_code == 401
    assert client.get(f"/api/admin/sources/{document_id}/extraction/revisions").status_code == 401

    login(client)
    missing_csrf = client.patch(
        f"/api/admin/sources/{document_id}/extraction/blocks",
        json={"expected_revision": 1, "operations": [{"op": "delete", "block_id": "only"}]},
    )
    assert missing_csrf.status_code in {400, 403}


def _part_c_document_without_login(client, source_environment):
    document_id = str(uuid.uuid4())
    source_environment["documents"][document_id] = {
        "id": document_id,
        "title": "Private draft",
        "status": "draft",
        "wizard_step": 1,
        "source_format": "pdf",
        "file_path": "private.pdf",
        "created_at": UPDATED_AT,
        "updated_at": UPDATED_AT,
    }
    source_environment["extractions"][document_id] = {
        "document_id": document_id,
        "status": "done",
        "method": "pdf_text",
        "page_count": 1,
        "char_count": 4,
        "blocks": [_part_c_block("only", "Text")],
        "revision": 1,
        "quality": {},
        "issues": [],
    }
    return document_id
