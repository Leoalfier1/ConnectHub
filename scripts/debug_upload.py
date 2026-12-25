"""Reproduce upload detection and API registration with local sample files."""

from __future__ import annotations

import os
import sys
import uuid
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SAMPLE_DIR = BACKEND / "sample_files"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.setdefault("LANGUAGE_DETECTOR", "heuristic")
os.environ.setdefault("LANGUAGE_MODEL_AUTO_DOWNLOAD", "false")
os.environ.setdefault("SAREC_WARMUP", "false")
os.environ.setdefault("EMBEDDING_BACKEND", "stub")
os.environ.setdefault("ADMIN_SESSION_SECRET", "debug-session-secret")
os.environ.setdefault("SUPABASE_ANON_KEY", "debug-anon-key")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ["GEMINI_API_KEY"] = ""
os.environ["GEMINI_MODEL"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.admin import repository_admin, security  # noqa: E402
from app.admin.sources import detect, jobs, router as source_router, storage  # noqa: E402
from app.admin.sources.schemas import SourceProblem  # noqa: E402
from app.main import app  # noqa: E402

CSRF = {"X-Requested-With": "ConnectHub-Admin"}
PROFILE = {
    "user_id": "11111111-1111-1111-1111-111111111111",
    "full_name": "Debug Admin",
    "role": "administrator",
    "is_active": True,
}
SAMPLES = (
    "Business_Permit_Guide_v2.pdf",
    "Business_Permit_Guide_v2.docx",
    "Business_Permit_Fees_v2.xlsx",
    "Business_Permit_Slides_v2.pptx",
    "Business_Permit_Guide_v2.txt",
    "Business_Permit_Scanned_Page_v2.png",
)
ALLOWLIST_KEYS = {
    "pdf",
    "docx",
    "xlsx",
    "pptx",
    "doc",
    "rtf",
    "odt",
    "csv",
    "txt",
    "md",
    "html",
    "jpg",
    "png",
    "webp",
    "tiff",
    "bmp",
}
EXTENSION_ALIASES = {
    "jpeg": {".jpg", ".jpeg"},
    "jpg": {".jpg", ".jpeg"},
    "tif": {".tif", ".tiff"},
    "tiff": {".tif", ".tiff"},
}


def extension_of(name: str) -> str:
    index = name.rfind(".")
    return name[index:].lower() if index >= 0 else ""


def patch_backend(stack: ExitStack) -> dict:
    documents: dict[str, dict] = {}
    extractions: dict[str, dict] = {}
    files: dict[str, bytes] = {}

    def insert_draft(record: dict) -> dict:
        stored = dict(record, created_at="2026-11-30T00:00:00+00:00", updated_at="2026-11-30T00:00:00+00:00")
        documents[record["id"]] = stored
        return dict(stored)

    def find_duplicate(column: str, value: object) -> dict | None:
        return None

    def update_draft(document_id: str, fields: dict) -> dict | None:
        if document_id not in documents:
            return None
        documents[document_id].update(fields)
        return dict(documents[document_id])

    def insert_extraction(record: dict) -> None:
        extractions[record["document_id"]] = dict(record)

    def update_extraction(document_id: str, fields: dict) -> dict | None:
        if document_id not in extractions:
            return None
        extractions[document_id].update(fields)
        return dict(extractions[document_id])

    stack.enter_context(patch.object(repository_admin, "get_source_lookups", lambda: {
        "limits": {"max_upload_mb": 20, "max_pdf_pages": 200, "max_html_mb": 5},
        "extensions": detect.allowed_extensions(),
        "services": [],
        "offices": [],
        "categories": [],
    }))
    stack.enter_context(patch.object(repository_admin, "insert_source_draft", insert_draft))
    stack.enter_context(patch.object(repository_admin, "get_source_document", lambda doc_id: documents.get(doc_id)))
    stack.enter_context(patch.object(repository_admin, "update_source_document", update_draft))
    stack.enter_context(patch.object(repository_admin, "find_source_duplicate", find_duplicate))
    stack.enter_context(patch.object(repository_admin, "insert_source_extraction", insert_extraction))
    stack.enter_context(patch.object(repository_admin, "update_source_extraction", update_extraction))
    stack.enter_context(patch.object(repository_admin, "get_source_extraction", lambda doc_id: extractions.get(doc_id)))
    stack.enter_context(patch.object(repository_admin, "delete_source_extraction", lambda doc_id: extractions.pop(doc_id, None)))
    stack.enter_context(patch.object(repository_admin, "delete_source_document", lambda doc_id: documents.pop(doc_id, None)))
    stack.enter_context(patch.object(repository_admin, "insert_audit_log", lambda *args, **kwargs: None))
    stack.enter_context(patch.object(source_router, "write_audit", lambda *args, **kwargs: None))
    stack.enter_context(patch.object(storage, "new_document_id", lambda: str(uuid.uuid4())))
    stack.enter_context(patch.object(storage, "upload_pdf", lambda doc_id, sha256, data: files.setdefault(storage.document_path(doc_id, sha256), data)))
    stack.enter_context(patch.object(
        storage, "upload_file",
        lambda doc_id, sha256, data, extension="pdf", mime_type="application/pdf": files.setdefault(
            storage.document_path(doc_id, sha256, extension), data
        ),
    ))
    stack.enter_context(patch.object(
        storage, "upload_bytes",
        lambda path, data, mime_type="application/octet-stream": files.setdefault(path, data),
    ))
    stack.enter_context(patch.object(storage, "download_file", lambda path: files[path]))
    stack.enter_context(patch.object(storage, "remove_file", lambda path: files.pop(path, None)))
    stack.enter_context(patch.object(storage, "remove_pages", lambda file_path, count: None))
    stack.enter_context(patch.object(jobs, "start", lambda *args, **kwargs: None))
    stack.enter_context(patch.object(jobs, "wait", lambda job, seconds: True))
    return {"documents": documents, "extractions": extractions, "files": files}


def report_detection() -> None:
    print("== Direct detect.detect_format() ==")
    for name in SAMPLES:
        path = SAMPLE_DIR / name
        data = path.read_bytes()
        try:
            detected = detect.detect_format(data)
        except SourceProblem as problem:
            print(f"{name}: rejected by detect.py code={problem.code} message={problem.message}")
            continue
        key = detected["format"]
        family = detected["doc_type"]
        allowed = key in ALLOWLIST_KEYS and detected["extension"] in detect.allowed_extensions()
        print(
            f"{name}: format={key} family={family} extension=.{detected['extension']} "
            f"method={detected['method']} allowlist_accepts={allowed}"
        )
    print()


def report_frontend_state(client: TestClient) -> None:
    print("== /api/admin/sources/lookups vs FileDropZone ==")
    response = client.get("/api/admin/sources/lookups")
    extensions = response.json().get("extensions") or []
    print(f"lookups status={response.status_code} extensions={extensions}")
    accept_patterns: set[str] = set()
    for value in extensions:
        key = str(value).lower().lstrip(".")
        if key:
            accept_patterns.update(EXTENSION_ALIASES.get(key, {f".{key}"}))
    print(f"normalized FileDropZone accept={sorted(accept_patterns)}")
    for name in SAMPLES:
        extension = extension_of(name)
        print(f"{name}: normalized accept includes {extension}: {extension in accept_patterns}")
    print()


def report_api(client: TestClient) -> None:
    print("== POST /api/admin/sources/upload ==")
    for name in SAMPLES:
        path = SAMPLE_DIR / name
        data = path.read_bytes()
        for field in ("file", "files"):
            response = client.post(
                "/api/admin/sources/upload",
                files={field: (name, data, "application/octet-stream")},
                headers=CSRF,
            )
            if response.status_code == 200:
                body = response.json()
                print(
                    f"{name} field={field}: status={response.status_code} code=none "
                    f"doc_type={body.get('doc_type')} source_format={body.get('source_format')}"
                )
            else:
                detail = response.json().get("detail") or {}
                if isinstance(detail, list):
                    detail = {"code": "validation_failed", "message": detail}
                print(
                    f"{name} field={field}: status={response.status_code} "
                    f"code={detail.get('code')} message={detail.get('message')}"
                )
    print()


def main() -> None:
    if not SAMPLE_DIR.is_dir():
        raise SystemExit(f"Sample directory not found: {SAMPLE_DIR}")
    security.reset_admin_security_state()
    app.dependency_overrides[security.require_admin] = lambda: dict(PROFILE)
    try:
        with ExitStack() as stack:
            patch_backend(stack)
            with TestClient(app) as client:
                report_detection()
                report_frontend_state(client)
                report_api(client)
    finally:
        app.dependency_overrides.pop(security.require_admin, None)
        security.reset_admin_security_state()


if __name__ == "__main__":
    main()
