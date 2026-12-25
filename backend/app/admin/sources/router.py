import asyncio
import hashlib
import logging
import re
import threading
from difflib import SequenceMatcher
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from PIL import Image

logger = logging.getLogger(__name__)

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.security import (
    admin_http_exception,
    enforce_admin_rate_limit,
    enforce_source_rate_limit,
    require_admin,
)
from app.admin.review import pagerender
from app.admin.review.fingerprint import evaluate_index_freshness
from app.admin.sources import config as source_config
from app.admin.sources import detect, edits, jobs, metadata as source_metadata, ocr, quality, storage, web_extract
from app.admin.sources.config import app_now, max_upload_bytes
from app.admin.sources.field_extract import FIELD_TO_METADATA, METADATA_TO_FIELD, is_placeholder
from app.admin.sources.extract import IMAGE_FORMATS
from app.admin.sources.schemas import (
    AdvanceRequest,
    ExtractionConfirmRequest,
    ExtractionEditRequest,
    ExtractionRevertRequest,
    MetadataRequest,
    OcrVerifyRequest,
    SourceProblem,
    UrlRequest,
)
from app.admin.sources.suggest import suggest_metadata
from app.admin.sources.url_guard import normalize_url, validate_public_url

router = APIRouter(prefix="/api/admin/sources", tags=["admin-sources"])

_EDIT_LOCK = threading.Lock()
_EDIT_LOCKS: dict[str, threading.Lock] = {}


def _edit_lock(document_id: str) -> threading.Lock:
    with _EDIT_LOCK:
        return _EDIT_LOCKS.setdefault(document_id, threading.Lock())


CATEGORIES = {
    "applicant_guide",
    "service_guide",
    "fee_schedule",
    "ordinance",
    "form",
    "service_page",
    "other",
}
METADATA_KEYS = {
    "service_id",
    "service_name_text",
    "office_name_text",
    "doc_category",
    "office_code",
    "document_date",
    "fees",
    "processing_time",
    "valid_from",
    "valid_until",
    "source_url",
    "requirements",
    "conditions",
    "replaces_document_id",
}


def _problem_exception(problem: SourceProblem) -> HTTPException:
    detail = {"code": problem.code, "message": problem.message}
    if problem.fields:
        detail["fields"] = problem.fields
    return HTTPException(status_code=problem.status_code, detail=detail)


def _clean(value: object) -> str:
    raw = str(value or "")
    raw = raw.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw).strip()


def _normalized_lookup_text(value: object) -> str:
    return re.sub(r"\s+", " ", _clean(value)).casefold()


def _safe_filename(value: str) -> str:
    name = str(value or "source.pdf").replace("\\", "/").split("/")[-1]
    name = _clean(name).replace('"', "")
    return (name or "source.pdf")[:200]


def _safe_upload_filename(value: str) -> str:
    name = str(value or "source").replace("\\", "/").split("/")[-1]
    name = _clean(name).replace('"', "")
    return (name or "source")[:200]


def _parse_uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise SourceProblem(400, "invalid_id", "Document ID must be a valid UUID.")


def _parse_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_date(value: object) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError:
        return None


def _require_draft(document_id: str) -> dict:
    document_id = _parse_uuid(document_id)
    document = repository_admin.get_source_document(document_id)
    if document is None:
        raise SourceProblem(404, "not_found", "Draft not found.")
    if document.get("wizard_step") is None or str(document.get("status") or "") != "draft":
        raise SourceProblem(409, "not_a_draft", "This document is no longer a registration draft.")
    return document


def _source_summary(document: dict) -> dict:
    step = int(document.get("wizard_step") or 1)
    source_type = str(document.get("source_type") or "")
    doc_type = str(document.get("doc_type") or "pdf")
    is_webpage = source_type in {"city_site", "webpage"} or doc_type == "webpage"
    result = {
        "id": str(document["id"]),
        "title": _clean(document.get("title")),
        "source_kind": "webpage" if is_webpage else doc_type,
        "original_filename": str(document.get("original_filename") or "") or None,
        "file_size_bytes": document.get("file_size_bytes"),
        "page_count": document.get("page_count"),
        "source_url": str(document.get("source_url") or "") or None,
        "is_sample": bool(document.get("is_sample")),
        "wizard_step": step,
        "max_step": min(5, step),
        "created_at": document.get("created_at"),
        "updated_at": document.get("updated_at"),
        "doc_type": doc_type,
    }
    if document.get("source_format") or document.get("mime_type"):
        result["source_format"] = str(document.get("source_format") or "")
        result["mime_type"] = str(document.get("mime_type") or "")
    return result


def _insert_extraction(document_id: str, result: dict, method: str) -> None:
    record = {
        "document_id": document_id,
        "method": method,
        "page_count": int(result.get("page_count") or 1),
        "char_count": int(result.get("char_count") or 0),
        "blocks": result.get("blocks") or [],
        "warnings": result.get("warnings") or [],
        "truncated": bool(result.get("truncated")),
        "status": result.get("status") or "done",
        "extractor_version": result.get("extractor_version"),
        "quality": result.get("quality") or {},
        "quality_score": result.get("quality_score"),
        "issues": result.get("issues") or [],
        "edited": False,
        "revision": 1,
    }
    repository_admin.insert_source_extraction(record)


def _insert_pending_extraction(document_id: str, detection: dict) -> None:
    repository_admin.insert_source_extraction(
        {
            "document_id": document_id,
            "method": detection["method"],
            "status": "processing",
            "error_code": None,
            "page_count": int(detection.get("page_count") or 1),
            "char_count": 0,
            "blocks": None,
            "warnings": list(detection.get("warnings") or []),
            "truncated": False,
            "ocr_used": detection["format"] in IMAGE_FORMATS,
            "ocr_confidence": None,
            "ocr_engine": None,
            "low_confidence_pages": [],
            "extractor_version": None,
            "quality": {},
            "quality_score": None,
            "issues": [],
            "confirmed_by": None,
            "confirmed_at": None,
            "edited": False,
            "revision": 1,
            "extracted_at": app_now(),
        }
    )


def _check_content_length(request: Request, maximum: int, files: int = 1) -> None:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > maximum * (files + 1):
        raise _problem_exception(
            SourceProblem(
                413,
                "file_too_large",
                f"Files must be {maximum // (1024 * 1024)} MB or smaller.",
            )
        )


async def _read_upload(upload: UploadFile, maximum: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > maximum:
                raise _problem_exception(
                    SourceProblem(
                        413,
                        "file_too_large",
                        f"Files must be {maximum // (1024 * 1024)} MB or smaller.",
                    )
                )
            chunks.append(chunk)
    finally:
        await upload.close()
    return b"".join(chunks)


def _parse_timestamp(value: object) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _page_paths(document: dict, file_path: str) -> list[str]:
    stored = document.get("page_paths")
    if not isinstance(stored, list) or not stored:
        try:
            stored = repository_admin.get_source_page_paths(str(document["id"]))
        except Exception:
            stored = None
    if isinstance(stored, list):
        paths = [str(path) for path in stored if path]
        if paths:
            return paths
    return [file_path]


def _mark_stale_extraction(document_id: str, extraction: dict) -> None:
    if str(extraction.get("status") or "done") != "processing":
        return
    extracted_at = _parse_timestamp(extraction.get("extracted_at"))
    now = _parse_timestamp(app_now()) or datetime.now(timezone.utc)
    if extracted_at is not None and now - extracted_at > timedelta(seconds=120):
        try:
            repository_admin.update_source_extraction(
                document_id,
                {
                    "status": "failed",
                    "error_code": "extraction_interrupted",
                    "extracted_at": app_now(),
                },
            )
            extraction["status"] = "failed"
            extraction["error_code"] = "extraction_interrupted"
        except Exception:
            pass


def _extraction_status(document_id: str, extraction: dict | None) -> dict:
    row = extraction or {}
    _mark_stale_extraction(document_id, row)
    status = jobs.status(document_id, row)
    result = {
        "status": status["status"],
        "phase": status["phase"],
        "done": int(status["done"]),
        "total": int(status["total"]),
        "error_code": status.get("error_code"),
        "message_code": status.get("message_code"),
        "needs_confirmation": bool(status.get("needs_confirmation")),
    }
    if status["status"] == "failed":
        result["message"] = ERROR_MESSAGES.get(
            str(status.get("error_code") or ""),
            "The file could not be read. Try another file.",
        )
    return result


def _extraction_view(document: dict, extraction: dict, *, page: int | None = None, per_page: int = 200) -> dict:
    all_blocks = extraction.get("blocks") or []
    total_blocks = len(all_blocks)
    if page is None:
        blocks = all_blocks[:400]
        truncated = bool(extraction.get("truncated")) or total_blocks > 400
        total_pages = max(1, (total_blocks + 399) // 400)
        current_page = 1
        page_size = 400
    else:
        per_page = max(1, min(500, int(per_page or 200)))
        current_page = max(1, int(page or 1))
        total_pages = max(1, (total_blocks + per_page - 1) // per_page)
        start = (current_page - 1) * per_page
        blocks = all_blocks[start:start + per_page]
        truncated = start + per_page < total_blocks
        page_size = per_page
    quality_report = extraction.get("quality") or {}
    result = {
        "document_id": str(document["id"]),
        "title": _clean(document.get("title")),
        "method": str(extraction.get("method") or "pdf_text"),
        "schema_version": int(extraction.get("schema_version") or quality_report.get("schema_version") or 2),
        "page_count": int(extraction.get("page_count") or 1),
        "char_count": int(extraction.get("char_count") or 0),
        "blocks": blocks,
        "warnings": extraction.get("warnings") or [],
        "truncated": truncated,
        "extracted_at": extraction.get("extracted_at"),
        "extractor_version": extraction.get("extractor_version"),
        "quality": quality_report,
        "quality_score": extraction.get("quality_score"),
        "issues": extraction.get("issues") or [],
        "revision": int(extraction.get("revision") or 1),
        "edited": bool(extraction.get("edited")),
        "confirmed_by": extraction.get("confirmed_by"),
        "confirmed_at": extraction.get("confirmed_at"),
        "needs_confirmation": bool(extraction.get("needs_confirmation") or quality_report.get("needs_confirmation")),
        "page_furniture": quality_report.get("page_furniture") or extraction.get("page_furniture") or [],
        "page": current_page,
        "per_page": page_size,
        "total_pages": total_pages,
        "total_blocks": total_blocks,
    }
    if document.get("source_format"):
        result["source_format"] = str(document["source_format"])
    if "ocr_used" in extraction or document.get("source_format"):
        result["ocr"] = {
            "used": bool(extraction.get("ocr_used")),
            "confidence": extraction.get("ocr_confidence"),
            "engine": extraction.get("ocr_engine"),
            "verified": bool(extraction.get("ocr_verified_at")),
            "low_confidence_pages": extraction.get("low_confidence_pages") or [],
        }
    return result


def _admin_name(admin: dict) -> str:
    return _clean(admin.get("full_name") or admin.get("email") or "Administrator")[:200]


def _recompute_quality(extraction: dict, blocks: list[dict]) -> dict:
    report = extraction.get("quality") or {}
    known_values = [
        str(item.get("value") or "")
        for item in (report.get("value_check") or {}).get("found") or []
        if item.get("value")
    ]
    extracted_text = quality.all_text(blocks)
    source_text = " ".join(known_values) if known_values else extracted_text
    result = quality.finalize_result(
        {"blocks": blocks},
        source_format=str(extraction.get("source_format") or extraction.get("method") or ""),
        source_text=source_text,
        secondary_text="",
        ocr=bool(extraction.get("ocr_used")),
        extractor=str(extraction.get("extractor_version") or ""),
    )
    return {
        "quality": result["quality"],
        "quality_score": result["quality_score"],
        "issues": result["issues"],
        "status": result["status"],
    }


def _blocking_issue_codes(extraction: dict) -> list[str]:
    return sorted({
        str(issue.get("code") or "")
        for issue in extraction.get("issues") or []
        if str(issue.get("severity") or "") == "high" and issue.get("code")
    })


def _new_source_record(
    document_id: str,
    detection: dict,
    filename: str,
    data: bytes,
    title: str,
    admin: dict,
) -> dict:
    return {
        "id": document_id,
        "title": title[:200],
        "doc_type": detection["doc_type"],
        "source_format": detection["format"],
        "mime_type": detection["mime_type"],
        "source_type": "upload",
        "file_path": None,
        "source_url": None,
        "original_filename": filename,
        "file_size_bytes": len(data),
        "file_sha256": hashlib.sha256(data).hexdigest(),
        "page_count": int(detection.get("page_count") or 1),
        "is_sample": True,
        "status": "draft",
        "wizard_step": 1,
        "service_fields": {},
        "created_by": str(admin.get("user_id") or "") or None,
    }


ERROR_MESSAGES = {
    "ocr_unavailable": "OCR is not installed on the server. Install Tesseract OCR, add the eng, fil and ceb language packs, then set TESSERACT_CMD if it is not on PATH.",
    "libreoffice_missing": "Legacy Word files need LibreOffice on the server. Save the file as .docx and upload again.",
    "extraction_interrupted": "Extraction was interrupted after a server restart. Please retry.",
    "extraction_timeout": "Reading this file took too long. Try a smaller file or fewer pages.",
    "ocr_not_verified": "Confirm that the OCR text matches the pages before continuing.",
}


def _cleanup_failed_draft(document_id: str, file_path: str | None) -> None:
    try:
        repository_admin.delete_source_extraction(document_id)
    except Exception:
        pass
    storage.remove_file(file_path)
    try:
        repository_admin.delete_source_document(document_id)
    except Exception:
        pass


def _version_for_filename(filename: str) -> str:
    match = re.search(r"v\d+(?:\.\d+)?", filename, flags=re.I)
    return _clean(match.group(0)) if match else ""


@router.get("/lookups")
def source_lookups(admin: dict = Depends(require_admin)) -> dict:
    return repository_admin.get_source_lookups()


@router.post("/upload")
async def upload_source(
    request: Request,
    file: UploadFile | None = File(None),
    files: list[UploadFile] | None = File(None),
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "upload")
    maximum = max_upload_bytes()
    if file is not None and files:
        raise _problem_exception(
            SourceProblem(422, "mixed_file_types", "Upload one file type at a time. Multi-file upload is for scanned images only.")
        )
    if file is None and not files:
        raise _problem_exception(
            SourceProblem(422, "invalid_upload", "Choose at least one file to upload.")
        )
    multiple = file is None
    uploads = list(files or []) if multiple else [file]
    if multiple and len(uploads) > source_config.max_files_per_upload():
        raise _problem_exception(
            SourceProblem(422, "too_many_files", f"Upload at most {source_config.max_files_per_upload()} images at a time.")
        )
    _check_content_length(request, maximum, len(uploads))

    prepared: list[tuple[bytes, dict, str]] = []
    try:
        for upload in uploads:
            data = await _read_upload(upload, maximum)
            detection = detect.detect_format(data)
            prepared.append((data, detection, _safe_upload_filename(upload.filename or "source")))
    except SourceProblem as problem:
        raise _problem_exception(problem)

    detection = prepared[0][1]
    filename = prepared[0][2]
    if multiple:
        for item in prepared[1:]:
            if item[1]["format"] not in IMAGE_FORMATS or item[1]["format"] != detection["format"]:
                raise _problem_exception(
                    SourceProblem(422, "mixed_file_types", "Multi-file upload is only for scanned images of the same format.")
                )
        if not ocr.available():
            raise _problem_exception(
                SourceProblem(
                    422,
                    "ocr_unavailable",
                    ERROR_MESSAGES["ocr_unavailable"],
                )
            )

    all_data = b"".join(item[0] for item in prepared)
    sha256 = hashlib.sha256(all_data).hexdigest()
    duplicate = repository_admin.find_source_duplicate("file_sha256", sha256)
    if duplicate:
        raise _problem_exception(
            SourceProblem(
                409,
                "duplicate_file",
                f"This file is already registered as “{_clean(duplicate.get('title'))}”.",
            )
        )

    title = Path(filename).stem
    if multiple:
        title = f"Scanned pages — {title}"
        title = f"{title} ({len(prepared)} pages)"
    version = _version_for_filename(filename)
    if version and version.casefold() not in title.casefold():
        title = f"{title} {version}"
    title = title[:200]

    document_id = storage.new_document_id()
    data = all_data if multiple else prepared[0][0]
    record = _new_source_record(document_id, detection, filename, data, title, admin)
    if multiple:
        record["page_count"] = len(prepared)
    extension = detection["extension"]
    file_path = storage.document_path(document_id, sha256, extension)
    record["file_path"] = file_path
    if detection["format"] in IMAGE_FORMATS:
        record["page_paths"] = [
            storage.page_path(file_path, index) for index in range(1, len(prepared) + 1)
        ]
    try:
        if multiple:
            storage.upload_file(document_id, sha256, prepared[0][0], extension, detection["mime_type"])
            for index, (page_data, _, _) in enumerate(prepared[1:], start=2):
                storage.upload_bytes(
                    storage.page_path(file_path, index),
                    page_data,
                    prepared[index - 1][1]["mime_type"],
                )
        elif detection["format"] == "pdf":
            storage.upload_pdf(document_id, sha256, prepared[0][0])
        else:
            storage.upload_file(
                document_id,
                sha256,
                prepared[0][0],
                extension,
                detection["mime_type"],
            )
        try:
            document = repository_admin.insert_source_draft(record)
        except Exception:
            _cleanup_failed_draft(document_id, file_path)
            raise SourceProblem(
                409,
                "duplicate_file",
                "This file is already registered as a non-archived document.",
            )
        if document is None:
            _cleanup_failed_draft(document_id, file_path)
            raise SourceProblem(500, "registration_failed", "The source could not be registered.")

        try:
            _insert_pending_extraction(document_id, detection)
        except Exception:
            _cleanup_failed_draft(document_id, file_path)
            raise SourceProblem(500, "registration_failed", "The source could not be registered.")
    except SourceProblem as problem:
        raise _problem_exception(problem)

    job = jobs.start(
        document_id,
        b"" if multiple else prepared[0][0],
        detection,
        filename,
        [item[0] for item in prepared] if multiple else None,
    )
    if detection["format"] not in IMAGE_FORMATS:
        # FIX 2b: jobs.wait blocks; run it off the event loop.
        await asyncio.to_thread(jobs.wait, job, 5)
    extraction = repository_admin.get_source_extraction(document_id) or {}
    write_audit(
        admin,
        "source_uploaded",
        "document",
        document_id,
        title,
        f"Uploaded {filename}",
        request,
    )
    result = _source_summary(document)
    result["extraction_status"] = _extraction_status(document_id, extraction)
    return result


@router.post("/validate-url")
def validate_url(
    payload: UrlRequest,
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "url")
    try:
        inspected = web_extract.inspect_url(payload.url)
        duplicate = repository_admin.find_source_duplicate(
            "source_url", normalize_url(inspected["final_url"])
        )
        return {
            "ok": True,
            "final_url": inspected["final_url"],
            "host": inspected["host"],
            "page_title": inspected["page_title"],
            "content_type": inspected["content_type"],
            "duplicate_of": (
                {"id": str(duplicate["id"]), "title": _clean(duplicate.get("title"))}
                if duplicate
                else None
            ),
        }
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.post("/register-url")
def register_url(
    payload: UrlRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "url")
    try:
        inspected = web_extract.register_url(payload.url)
        final_url = normalize_url(inspected["final_url"])
        duplicate = repository_admin.find_source_duplicate("source_url", final_url)
        if duplicate:
            raise SourceProblem(
                409,
                "duplicate_url",
                f"This page is already registered as “{_clean(duplicate.get('title'))}”.",
            )
        title = _clean(inspected.get("page_title")) or inspected["host"]
        text = " ".join(
            str(block.get("text") or "")
            for block in inspected["blocks"]
            if block.get("text")
        ).casefold()
        document_id = storage.new_document_id()
        document = repository_admin.insert_source_draft(
            {
                "id": document_id,
                "title": title[:200],
                "doc_type": "webpage",
                "source_type": "city_site",
                "file_path": None,
                "source_url": final_url,
                "original_filename": None,
                "file_size_bytes": None,
                "file_sha256": None,
                "page_count": 1,
                "is_sample": "prototype sample" in text,
                "status": "draft",
                "wizard_step": 1,
                "service_fields": {},
                "created_by": str(admin.get("user_id") or "") or None,
            }
        )
        if document is None:
            raise SourceProblem(500, "registration_failed", "The source could not be registered.")
        try:
            _insert_extraction(document_id, inspected, "html")
        except Exception:
            repository_admin.delete_source_document(document_id)
            raise SourceProblem(500, "registration_failed", "The source could not be registered.")
    except SourceProblem as problem:
        raise _problem_exception(problem)

    write_audit(
        admin,
        "source_url_registered",
        "document",
        document_id,
        title[:200],
        f"Registered webpage from {inspected['host']}",
        request,
    )
    return _source_summary(document)


@router.get("/{document_id}")
def get_source(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        return _source_summary(_require_draft(document_id))
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.get("/{document_id}/extraction-status")
def extraction_status(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"])) or {}
        return {
            "document": _source_summary(document),
            "extraction_status": _extraction_status(str(document["id"]), extraction),
        }
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.post("/{document_id}/extraction/retry")
def retry_extraction(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "upload")
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"])) or {}
        if str(extraction.get("status") or "done") not in {"failed", "interrupted"}:
            raise SourceProblem(409, "retry_not_allowed", "This extraction does not need a retry.")
        file_path = str(document.get("file_path") or "")
        if not file_path:
            raise SourceProblem(422, "retry_unavailable", "Webpage sources cannot be retried.")
        data = storage.download_file(file_path)
        detected = detect.detect_format(data)
        pages = None
        if detected["format"] in IMAGE_FORMATS:
            if not ocr.available():
                raise SourceProblem(422, "ocr_unavailable", ERROR_MESSAGES["ocr_unavailable"])
            pages = [storage.download_file(path) for path in _page_paths(document, file_path)]
            data = pages[0]
            detected["page_count"] = len(pages)
        repository_admin.update_source_extraction(
            str(document["id"]),
            {
                "status": "processing",
                "error_code": None,
                "method": detected["method"],
                "page_count": int(detected.get("page_count") or 1),
                "extracted_at": app_now(),
            },
        )
        job = jobs.start(
            str(document["id"]),
            data,
            detected,
            str(document.get("original_filename") or "source"),
            pages,
        )
        if detected["format"] not in IMAGE_FORMATS:
            jobs.wait(job, 5)
        updated = repository_admin.get_source_extraction(str(document["id"])) or {}
        write_audit(
            admin,
            "source_extraction_retried",
            "document",
            str(document["id"]),
            _clean(document.get("title")),
            "Extraction retried",
            request,
        )
        return {
            "document": _source_summary(document),
            "extraction_status": _extraction_status(str(document["id"]), updated),
        }
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.get("/{document_id}/page/{page_number}.png")
def get_page(
    document_id: str,
    page_number: int,
    admin: dict = Depends(require_admin),
):
    from fastapi.responses import Response

    enforce_admin_rate_limit(admin, "page")
    try:
        document = _require_draft(document_id)
        file_path = str(document.get("file_path") or "")
        if not file_path:
            raise SourceProblem(404, "page_not_found", "That page is not available.")
        total = int(document.get("page_count") or 1)
        if page_number < 1 or page_number > total:
            raise SourceProblem(404, "page_not_found", "That page is not available.")
        source_format = str(document.get("source_format") or document.get("doc_type") or "")
        headers = {
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        }
        if source_format in IMAGE_FORMATS:
            image = storage.download_file(storage.page_path(file_path, page_number))
            mime_type = str(document.get("mime_type") or "image/png")
        elif source_format == "pdf":
            image = pagerender.render_page(file_path, page_number)
            mime_type = "image/png"
        else:
            raise SourceProblem(404, "unsupported_page", "Page previews are only available for PDFs and scanned images.")
        return Response(content=image, media_type=mime_type, headers=headers)
    except SourceProblem as problem:
        raise _problem_exception(problem)
    except Exception:
        raise _problem_exception(SourceProblem(404, "page_not_found", "That page is not available."))


@router.post("/{document_id}/ocr-verify")
def verify_ocr(
    document_id: str,
    payload: OcrVerifyRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        enforce_source_rate_limit(admin, "upload")
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"])) or {}
        if not extraction.get("ocr_used"):
            raise SourceProblem(422, "not_ocr", "This source was not extracted with OCR.")
        result = _confirm_extraction(
            document_id,
            admin,
            request,
            payload.acknowledged_issue_codes,
            "source_ocr_verified",
        )
        confirmed_at = str(result["confirmed"]["at"])
        result["ocr"] = {
            "verified": True,
            "verified_at": confirmed_at,
            "verified_by": str(admin.get("user_id") or ""),
        }
        return result
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.delete("/{document_id}", status_code=204)
def delete_source(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> None:
    document_id = _parse_uuid(document_id)
    document = repository_admin.get_source_document(document_id)
    if document is None:
        return None
    if document.get("wizard_step") is None or str(document.get("status") or "") != "draft":
        raise _problem_exception(
            SourceProblem(409, "not_a_draft", "This document is no longer a registration draft.")
        )
    if int(document.get("wizard_step") or 1) >= 4:
        raise _problem_exception(
            SourceProblem(409, "draft_in_use", "Metadata has already been saved for this draft.")
        )
    title = _clean(document.get("title"))
    file_path = str(document.get("file_path") or "") or None
    extraction = repository_admin.get_source_extraction(document_id) or {}
    jobs.cancel(document_id)
    repository_admin.delete_source_extraction(document_id)
    storage.remove_pages(file_path, int(extraction.get("page_count") or document.get("page_count") or 1))
    storage.remove_file(file_path)
    repository_admin.delete_source_document(document_id)
    write_audit(admin, "source_draft_discarded", "document", document_id, title, "Draft discarded", request)
    return None


@router.get("/{document_id}/extraction")
def get_extraction(
    document_id: str,
    page: int | None = None,
    per_page: int | None = None,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"]))
        if extraction is None:
            raise SourceProblem(404, "extraction_not_found", "No extraction is available for this draft.")
        return _extraction_view(document, extraction, page=page, per_page=per_page)
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.get("/{document_id}/extraction/blocks/{block_id}/source")
def get_block_source(
    document_id: str,
    block_id: str,
    admin: dict = Depends(require_admin),
):
    from fastapi.responses import Response

    enforce_admin_rate_limit(admin, "page")
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"])) or {}
        block = next(
            (item for item in extraction.get("blocks") or [] if str(item.get("id") or "") == block_id),
            None,
        )
        if block is None:
            raise SourceProblem(404, "block_not_found", "That extraction block was not found.")
        source = block.get("source") or {}
        bbox = source.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise SourceProblem(422, "source_region_unavailable", "This block has no source region.")
        page = max(1, int(block.get("page") or 1))
        file_path = str(document.get("file_path") or "")
        if not file_path:
            raise SourceProblem(422, "source_region_unavailable", "This source has no original file.")
        source_format = str(document.get("source_format") or document.get("doc_type") or "")
        if source_format in IMAGE_FORMATS:
            image_data = storage.download_file(storage.page_path(file_path, page))
        elif source_format == "pdf":
            image_data = pagerender.render_page(file_path, page)
        else:
            raise SourceProblem(422, "source_region_unavailable", "Source regions are only available for PDFs and images.")
        with Image.open(BytesIO(image_data)) as image:
            width, height = image.size
            left, top, right, bottom = (float(value) for value in bbox)
            if right <= left or bottom <= top:
                raise SourceProblem(422, "source_region_unavailable", "This block has no source region.")
            scale_x = width / max(right, 1)
            scale_y = height / max(bottom, 1)
            scale = min(scale_x, scale_y, 10.0) if scale_x > 1.5 or scale_y > 1.5 else 1.0
            box = (
                max(0, min(width - 1, int(left * scale))),
                max(0, min(height - 1, int(top * scale))),
                max(1, min(width, int(right * scale))),
                max(1, min(height, int(bottom * scale))),
            )
            output = BytesIO()
            image.crop(box).convert("RGB").save(output, format="PNG")
        return Response(
            content=output.getvalue(),
            media_type="image/png",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
    except SourceProblem as problem:
        raise _problem_exception(problem)
    except Exception:
        raise _problem_exception(SourceProblem(404, "source_region_unavailable", "The source region could not be rendered."))


@router.patch("/{document_id}/extraction/blocks")
def edit_extraction_blocks(
    document_id: str,
    payload: ExtractionEditRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "upload")
    operations = [item.model_dump() for item in payload.operations]
    try:
        with _edit_lock(document_id):
            document = _require_draft(document_id)
            extraction = repository_admin.get_source_extraction(str(document["id"])) or {}
            current_revision = int(extraction.get("revision") or 1)
            if payload.expected_revision != current_revision:
                raise SourceProblem(409, "revision_conflict", "The extraction has changed. Reload before saving.")
            try:
                blocks = edits.apply_edits(extraction.get("blocks") or [], operations)
            except ValueError as problem:
                raise SourceProblem(422, "extraction_edit_invalid", f"Invalid edit: {problem}")
            recomputed = _recompute_quality(extraction, blocks)
            counts = edits.operation_counts(operations)
            summary = ", ".join(f"{name}={count}" for name, count in sorted(counts.items()))
            try:
                saved = repository_admin.save_extraction_revision(
                    str(document["id"]),
                    blocks,
                    str(admin.get("user_id") or ""),
                    _admin_name(admin),
                    summary,
                    recomputed["quality"],
                    recomputed["quality_score"],
                    recomputed["issues"],
                    current_revision,
                )
            except ValueError as problem:
                if "draft" in str(problem):
                    raise SourceProblem(409, "not_a_draft", "This document is no longer a draft.")
                raise SourceProblem(409, "revision_conflict", "The extraction has changed. Reload before saving.")
            write_audit(
                admin,
                "source_extraction_edited",
                "document",
                str(document["id"]),
                _clean(document.get("title")),
                summary,
                request,
            )
            updated = repository_admin.get_source_extraction(str(document["id"])) or {}
            return {
                "document": _source_summary(document),
                "extraction": _extraction_view(document, updated),
                "revision": saved,
                "operation_counts": counts,
            }
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.get("/{document_id}/extraction/revisions")
def list_extraction_revisions(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document = _require_draft(document_id)
        revisions = repository_admin.list_extraction_revisions(str(document["id"]))
        return {"document_id": str(document["id"]), "revisions": revisions}
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.post("/{document_id}/extraction/revert")
def revert_extraction(
    document_id: str,
    payload: ExtractionRevertRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "upload")
    try:
        with _edit_lock(document_id):
            document = _require_draft(document_id)
            extraction = repository_admin.get_source_extraction(str(document["id"])) or {}
            revision = repository_admin.get_extraction_revision(str(document["id"]), payload.revision)
            if revision is None:
                raise SourceProblem(404, "revision_not_found", "That extraction revision was not found.")
            blocks = list(revision.get("blocks") or [])
            recomputed = _recompute_quality(extraction, blocks)
            saved = repository_admin.save_extraction_revision(
                str(document["id"]),
                blocks,
                str(admin.get("user_id") or ""),
                _admin_name(admin),
                f"reverted_to={payload.revision}",
                recomputed["quality"],
                recomputed["quality_score"],
                recomputed["issues"],
                int(extraction.get("revision") or 1),
            )
            write_audit(
                admin,
                "source_extraction_reverted",
                "document",
                str(document["id"]),
                _clean(document.get("title")),
                f"revert=1 target_revision={payload.revision}",
                request,
            )
            updated = repository_admin.get_source_extraction(str(document["id"])) or {}
            return {
                "document": _source_summary(document),
                "extraction": _extraction_view(document, updated),
                "revision": saved,
            }
    except SourceProblem as problem:
        raise _problem_exception(problem)
    except ValueError:
        raise _problem_exception(SourceProblem(409, "revision_conflict", "The extraction could not be reverted."))


def _confirm_extraction(
    document_id: str,
    admin: dict,
    request: Request,
    acknowledged_issue_codes: list[str],
    audit_action: str,
) -> dict:
    document = _require_draft(document_id)
    extraction = repository_admin.get_source_extraction(str(document["id"])) or {}
    blocking = _blocking_issue_codes(extraction)
    acknowledged = {str(code) for code in acknowledged_issue_codes or []}
    if any(code not in acknowledged for code in blocking):
        raise SourceProblem(
            422,
            "extraction_has_blocking_issues",
            "Acknowledge every blocking issue before confirming this extraction.",
        )
    confirmed_at = app_now()
    report = dict(extraction.get("quality") or {})
    report.update(
        {
            "confirmed_by_name": _admin_name(admin),
            "acknowledged_issue_codes": sorted(acknowledged),
            "needs_confirmation": False,
        }
    )
    updated = repository_admin.confirm_extraction(
        str(document["id"]),
        str(admin.get("user_id") or ""),
        _admin_name(admin),
        confirmed_at,
        report,
    ) or extraction

    # FIX 2c: every confirmation path (confirm + ocr-verify) must leave the
    # cleaned text stored, otherwise indexing fails with clean_text_stale.
    document_key = str(document["id"])
    try:
        fresh = repository_admin.get_source_document(document_key) or document
        source_metadata.ensure(fresh, updated)
    except Exception:
        logger.warning("metadata_prefill_failed document=%s", document_key, exc_info=True)
    try:
        revision = source_metadata.extraction_revision(updated)
        if source_metadata.stored_clean(document_key, revision) is None:
            source_metadata.ensure_clean_text(document_key, updated)  # requires fix 2d
    except Exception:
        logger.warning("clean_text_rebuild_failed document=%s", document_key, exc_info=True)

    write_audit(
        admin,
        audit_action,
        "document",
        document_key,
        _clean(document.get("title")),
        f"Extraction quality confirmed by {_admin_name(admin)}",
        request,
    )
    return {
        "document": _source_summary(document),
        "extraction": _extraction_view(document, updated),
        "confirmed": {
            "by": _admin_name(admin),
            "by_id": str(admin.get("user_id") or ""),
            "at": confirmed_at,
        },
    }


@router.post("/{document_id}/extraction/confirm")
def confirm_extraction(
    document_id: str,
    payload: ExtractionConfirmRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "upload")
    try:
        return _confirm_extraction(
            document_id, admin, request, payload.acknowledged_issue_codes, "source_quality_confirmed"
        )
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.get("/{document_id}/original")
def get_original(document_id: str, admin: dict = Depends(require_admin)):
    from fastapi.responses import Response

    try:
        document = _require_draft(document_id)
        file_path = str(document.get("file_path") or "") or None
        if not file_path:
            raise SourceProblem(404, "original_not_found", "Webpages do not have an original file.")
        data = storage.download_file(file_path)
        filename = _safe_upload_filename(str(document.get("original_filename") or "source"))
        mime_type = str(document.get("mime_type") or "application/pdf")
        disposition = "inline" if mime_type.startswith(("application/pdf", "image/")) else "attachment"
        return Response(
            content=data,
            media_type=mime_type,
            headers={
                "Content-Disposition": f'{disposition}; filename="{filename}"',
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "sandbox",
                "Cache-Control": "no-store",
            },
        )
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.post("/{document_id}/advance")
def advance_source(
    document_id: str,
    payload: AdvanceRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"]))
        if extraction is None:
            raise SourceProblem(422, "extraction_required", "An extraction is required before continuing.")
        state = _extraction_status(str(document["id"]), extraction)
        if state["status"] == "failed":
            raise SourceProblem(
                422,
                str(state.get("error_code") or "extraction_failed"),
                str(state.get("message") or "The file could not be read. Try another file."),
            )
        if state["status"] != "done":
            raise SourceProblem(422, "extraction_processing", "Extraction is still running.")

        # FIX 2c: verification rules apply only when leaving step 2.
        if int(payload.from_step or 0) == 2:
            if extraction.get("ocr_used") and not extraction.get("ocr_verified_at"):
                raise SourceProblem(422, "ocr_not_verified", ERROR_MESSAGES["ocr_not_verified"])
            if not extraction.get("confirmed_at"):
                if _blocking_issue_codes(extraction):
                    raise SourceProblem(
                        422,
                        "extraction_has_blocking_issues",
                        "Acknowledge every blocking issue before continuing.",
                    )
                raise SourceProblem(
                    422,
                    "extraction_not_confirmed",
                    "Confirm that the extraction matches the source before continuing.",
                )

        if int(payload.from_step or 0) == 4:
            chunks = repository_admin.get_document_chunks(str(document["id"]))
            index_run = repository_admin.get_latest_index_run(str(document["id"]))
            if (
                not chunks
                or index_run is None
                or str(index_run.get("status") or "") != "completed"
            ):
                raise SourceProblem(
                    422,
                    "index_not_ready",
                    "Finish indexing before continuing to review.",
                )
            clean = repository_admin.get_document_clean_text(str(document["id"])) or {}
            freshness = evaluate_index_freshness(
                document,
                chunks,
                extraction=extraction,
                index_run=index_run,
                clean_text_sha256=str(clean.get("text_sha256") or "") or None,
            )
            if freshness["stale"]:
                raise SourceProblem(
                    422,
                    "index_not_ready",
                    "The source changed after indexing. Re-run indexing before continuing.",
                )
            integrity = index_run.get("integrity")
            if isinstance(integrity, dict) and integrity and not integrity.get("ok", True):
                failed = ", ".join(str(key) for key in integrity.get("failed") or [])
                raise SourceProblem(
                    422,
                    "integrity_failed",
                    "Index integrity checks failed" + (f": {failed}." if failed else "."),
                )
        step = max(int(document.get("wizard_step") or 1), payload.from_step + 1)
        # Avoid bumping updated_at when already at/past this step. The optimistic
        # lock protects metadata/content edits; navigation is not a content change.
        if int(document.get("wizard_step") or 1) >= step:
            updated = document
        else:
            updated = repository_admin.update_source_document(
                str(document["id"]), {"wizard_step": step}
            )
        return {"wizard_step": step, "max_step": min(5, step), "updated_at": (updated or document).get("updated_at")}
    except SourceProblem as problem:
        raise _problem_exception(problem)


def _compute_metadata(document: dict, extraction: dict | None, *, persist: bool = True) -> dict:
    try:
        return source_metadata.compute(document, extraction, persist=persist)
    except Exception:
        return {
            "extraction_revision": source_metadata.extraction_revision(extraction),
            "clean": {"text": "", "blocks": [], "text_sha256": "", "normalisation_report": {}},
            "fields": {},
            "field_suggestions": {},
            "suggested_values": {},
            "field_status": dict(document.get("field_status") or {}),
            "clean_text_available": False,
            "prefilled": False,
            "llm": {"enabled": False, "reason": "error"},
        }


def _metadata_response(
    document: dict,
    extraction: dict | None,
    values_override: dict | None = None,
    *,
    refresh: bool = False,
) -> dict:
    lookups = repository_admin.get_source_lookups()
    saved = dict(document.get("service_fields") or {})
    blocks = (extraction or {}).get("blocks") or []
    suggestions = suggest_metadata(
        blocks,
        lookups,
        str(document.get("doc_type") or "pdf"),
        str(document.get("source_url") or ""),
    )
    suggested_values = dict(suggestions.get("values") or {})
    if document.get("service_id") and not suggested_values.get("service_id"):
        suggested_values["service_id"] = str(document["service_id"])
    if document.get("doc_category") and not suggested_values.get("doc_category"):
        suggested_values["doc_category"] = str(document["doc_category"])
    if document.get("office_code") and not suggested_values.get("office_code"):
        suggested_values["office_code"] = str(document["office_code"])
    if document.get("source_url") and not suggested_values.get("source_url"):
        suggested_values["source_url"] = str(document["source_url"])

    computation = _compute_metadata(document, extraction, persist=bool(refresh))
    field_status = dict(computation.get("field_status") or document.get("field_status") or {})

    values = dict(saved)
    if values_override is not None:
        values.update(values_override)
    service_id = values.get("service_id") or document.get("service_id")
    doc_category = values.get("doc_category") or document.get("doc_category")
    version_note = None
    if service_id and doc_category:
        version = repository_admin.find_version_note(
            str(service_id), str(doc_category), str(document["id"])
        )
        if version:
            version_note = {
                "replaces": {
                    "id": str(version["id"]),
                    "title": _clean(version.get("title")),
                }
            }

    result = {
        "document_id": str(document["id"]),
        "wizard_step": int(document.get("wizard_step") or 1),
        "values": values,
        "suggestions": suggested_values,
        "suggested_keys": suggestions.get("suggested_keys") or [],
        "field_suggestions": computation.get("field_suggestions") or {},
        "field_status": field_status,
        "clean_text_available": bool(computation.get("clean_text_available")),
        "clean_text": source_metadata.clean_text_payload(computation),
        "prefilled": bool(computation.get("prefilled")),
        "prefilled_at": document.get("metadata_prefilled_at"),
        "extraction_revision": int(computation.get("extraction_revision") or 1),
        "suggestions_revision": int(computation.get("extraction_revision") or 1),
        "source_url_locked": str(document.get("source_type") or "") == "city_site",
        "version_note": version_note,
        "lookups": {
            "services": lookups.get("services") or [],
            "offices": lookups.get("offices") or [],
            "categories": lookups.get("categories") or [],
        },
        "updated_at": document.get("updated_at"),
    }
    if extraction and ("ocr_used" in extraction or document.get("source_format")):
        result["ocr"] = {
            "used": bool(extraction.get("ocr_used")),
            "verified": bool(extraction.get("ocr_verified_at")),
            "confidence": extraction.get("ocr_confidence"),
            "engine": extraction.get("ocr_engine"),
            "low_confidence_pages": extraction.get("low_confidence_pages") or [],
        }
    return result


@router.get("/{document_id}/metadata")
def get_metadata(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"]))
        return _metadata_response(document, extraction)
    except SourceProblem as problem:
        raise _problem_exception(problem)


@router.post("/{document_id}/metadata/suggest/refresh")
def refresh_metadata_suggestions(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "upload")
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"]))
        response = _metadata_response(document, extraction, refresh=True)
        # FIX 4c: return the current updated_at so the next save does not 409.
        response["updated_at"] = (
            repository_admin.get_source_document(str(document["id"])) or document).get("updated_at")
        write_audit(
            admin,
            "source_metadata_suggestions_refreshed",
            "document",
            str(document["id"]),
            _clean(document.get("title")),
            "Metadata suggestions recomputed",
            request,
        )
        return response
    except SourceProblem as problem:
        raise _problem_exception(problem)


def _resolve_service(
    values: dict,
    lookups: dict,
    admin: dict,
    request: Request,
    confirmed: bool,
) -> tuple[str | None, bool, dict]:
    text = _clean(values.get("service_name_text"))
    if not text:
        return None, False, lookups
    needle = _normalized_lookup_text(text)
    for row in lookups.get("services") or []:
        candidates = (row.get("name"), row.get("short_name"))
        if any(_normalized_lookup_text(candidate) == needle for candidate in candidates):
            return str(row["id"]), False, lookups
    if not confirmed:
        for row in lookups.get("services") or []:
            candidates = (str(row.get("name") or ""), str(row.get("short_name") or ""))
            if any(
                SequenceMatcher(None, needle, _normalized_lookup_text(candidate)).ratio() >= 0.72
                for candidate in candidates
                if candidate
            ):
                raise SourceProblem(
                    409,
                    "possible_duplicate",
                    f"Similar to existing: {candidates[0]}",
                    {"service": f"Similar to existing: {candidates[0]}"},
                )
    enforce_source_rate_limit(admin, "source_create")
    record = {
        "name": text,
        "name_i18n": {"en": text},
        "short_name": text[:24],
        "keywords": [needle],
        "exclude_keywords": [],
        "required_fields": [
            "requirements",
            "office",
            "fees",
            "processing_time",
            "conditions",
        ],
        "is_demo": False,
    }
    try:
        created = repository_admin.insert_service_record(record)
    except Exception:
        created = None
        refreshed = repository_admin.get_source_lookups()
        for row in refreshed.get("services") or []:
            if _normalized_lookup_text(row.get("name")) == needle:
                return str(row["id"]), False, refreshed
        raise SourceProblem(409, "possible_duplicate", f"Similar to existing: {text}", {"service": f"Similar to existing: {text}"})
    if not created:
        raise SourceProblem(500, "registration_failed", "The service could not be created.")
    service_id = str(created["id"])
    write_audit(admin, "service_created", "service", service_id, text, "Service created", request)
    return service_id, True, repository_admin.get_source_lookups()


def _resolve_office(
    values: dict,
    lookups: dict,
    admin: dict,
    request: Request,
    confirmed: bool,
) -> tuple[str | None, bool, dict]:
    text = _clean(values.get("office_name_text"))
    if not text:
        return None, False, lookups
    needle = _normalized_lookup_text(text)
    for row in lookups.get("offices") or []:
        candidates = (row.get("name"), row.get("code"))
        if any(_normalized_lookup_text(candidate) == needle for candidate in candidates):
            return str(row["code"]), False, lookups
    if not confirmed:
        for row in lookups.get("offices") or []:
            candidate = str(row.get("name") or "")
            if candidate and SequenceMatcher(None, needle, _normalized_lookup_text(candidate)).ratio() >= 0.78:
                raise SourceProblem(
                    409,
                    "possible_duplicate",
                    f"Similar to existing: {candidate}",
                    {"office": f"Similar to existing: {candidate}"},
                )
    enforce_source_rate_limit(admin, "source_create")
    words = re.findall(r"[A-Za-z0-9]+", text)
    base_code = "".join(word[0] for word in words[:3]).upper() or "OFF"
    used = {str(row.get("code") or "").upper() for row in lookups.get("offices") or []}
    code = base_code
    suffix = 2
    while code.upper() in used:
        code = f"{base_code}{suffix}"
        suffix += 1
    record = {
        "code": code,
        "name": text,
        "name_i18n": {"en": text},
        "keywords": [needle],
        "exclude_keywords": [],
        "is_demo": False,
    }
    try:
        created = repository_admin.insert_office_record(record)
    except Exception:
        created = None
        refreshed = repository_admin.get_source_lookups()
        for row in refreshed.get("offices") or []:
            if _normalized_lookup_text(row.get("name")) == needle:
                return str(row["code"]), False, refreshed
        raise SourceProblem(409, "possible_duplicate", f"Similar to existing: {text}", {"office": f"Similar to existing: {text}"})
    if not created:
        raise SourceProblem(500, "registration_failed", "The office could not be created.")
    office_code = str(created["code"])
    write_audit(admin, "office_created", "office", office_code, text, "Office created", request)
    return office_code, True, repository_admin.get_source_lookups()


def _placeholder_error(field: str, label: str) -> str:
    return f"Enter the {label} or mark it as not in the document."


def _explicit_placeholder(value: object) -> bool:
    if value is None or isinstance(value, (list, tuple, dict)):
        return False
    text = str(value).strip()
    return bool(text) and is_placeholder(text)


def _validate_metadata(
    values: dict,
    lookups: dict,
    document: dict,
    mode: str,
    absent: set[str] | None = None,
) -> tuple[dict, dict, dict[str, str]]:
    errors: dict[str, str] = {}
    normalized: dict[str, object] = {}
    fields: dict = {}
    absent = set(absent or ())

    service_ids = {str(row["id"]) for row in lookups.get("services") or []}
    office_codes = {str(row["code"]): str(row.get("name") or "") for row in lookups.get("offices") or []}
    category_codes = {str(row["code"]) for row in lookups.get("categories") or []} or CATEGORIES

    service_id = str(values.get("service_id") or "").strip()
    service_text = str(values.get("service_name_text") or "")
    if "service_id" in absent or "service_name_text" in absent:
        pass
    elif _explicit_placeholder(service_text):
        errors["service"] = _placeholder_error("service", "service name")
    elif service_text and re.search(r"[\x00-\x08\x0a-\x0d\x0e-\x1f\x7f]", service_text):
        errors["service"] = "Enter a service name without control characters."
    elif len(_clean(service_text)) > 120:
        errors["service"] = "Service name must be 120 characters or fewer."
    elif service_id and _clean(service_text):
        errors["service"] = "Choose a service or enter a new name, not both."
    elif _clean(service_text):
        normalized["service_name_text"] = _clean(service_text)
    elif "service_id" in values or mode == "continue":
        if not service_id or service_id not in service_ids:
            errors["service_id"] = "Choose a service."
        else:
            normalized["service_id"] = service_id
            fields["service_id"] = service_id

    doc_category = str(values.get("doc_category") or "").strip()
    if "doc_category" not in absent and ("doc_category" in values or mode == "continue"):
        if doc_category not in category_codes:
            errors["doc_category"] = "Choose a document category."
        else:
            normalized["doc_category"] = doc_category
            fields["doc_category"] = doc_category

    office_code = str(values.get("office_code") or "").strip()
    office_text = str(values.get("office_name_text") or "")
    if "office_code" in absent or "office_name_text" in absent:
        pass
    elif _explicit_placeholder(office_text):
        errors["office"] = _placeholder_error("office", "office name")
    elif office_text and re.search(r"[\x00-\x08\x0a-\x0d\x0e-\x1f\x7f]", office_text):
        errors["office"] = "Enter an office name without control characters."
    elif len(_clean(office_text)) > 120:
        errors["office"] = "Office name must be 120 characters or fewer."
    elif office_code and _clean(office_text):
        errors["office"] = "Choose an office or enter a new name, not both."
    elif _clean(office_text):
        normalized["office_name_text"] = _clean(office_text)
    elif "office_code" in values or mode == "continue":
        if office_code not in office_codes:
            errors["office_code"] = "Choose an office."
        else:
            normalized["office_code"] = office_code
            fields["office_code"] = office_code
            fields["office"] = office_codes[office_code]

    document_date = _parse_date(values.get("document_date"))
    if "document_date" not in absent and ("document_date" in values or mode == "continue"):
        if not document_date:
            errors["document_date"] = "Enter a valid issue date."
        else:
            normalized["document_date"] = document_date
            fields["document_date"] = document_date

    valid_from = _parse_date(values.get("valid_from"))
    valid_until = _parse_date(values.get("valid_until"))
    if "valid_from" not in absent and ("valid_from" in values or mode == "continue"):
        if not valid_from:
            errors["valid_from"] = "Enter a valid effective date."
        else:
            normalized["valid_from"] = valid_from
    if "valid_until" not in absent and ("valid_until" in values or mode == "continue"):
        if not valid_until:
            errors["valid_until"] = "Enter a valid validity end date."
        else:
            normalized["valid_until"] = valid_until
    if mode == "continue" and valid_from and valid_until and valid_until < valid_from:
        errors["valid_until"] = "Valid until must be on or after the effective date."
    if valid_from:
        fields["effective_date"] = valid_from
    if valid_until:
        fields["validity_until"] = valid_until

    for key in ("fees", "processing_time"):
        if key in absent:
            continue
        if key in values or mode == "continue":
            raw = values.get(key)
            value = _clean(raw)
            if _explicit_placeholder(raw):
                errors[key] = _placeholder_error(key, key.replace("_", " "))
            elif not value or len(value) > 200:
                errors[key] = f"Enter {key.replace('_', ' ')} in 200 characters or fewer."
            else:
                normalized[key] = value

    # FIX 4a: conditions is required at indexing, so require it (or "not in document") here.
    if "conditions" not in absent and ("conditions" in values or mode == "continue"):
        raw = values.get("conditions")
        conditions = _clean(raw)
        if _explicit_placeholder(raw):
            errors["conditions"] = _placeholder_error("conditions", "conditions")
        elif not conditions:
            errors["conditions"] = "Enter the conditions or mark them as not in the document."
        elif len(conditions) > 1000:
            errors["conditions"] = "Conditions must be 1000 characters or fewer."
        else:
            normalized["conditions"] = conditions

    if "requirements" not in absent and ("requirements" in values or mode == "continue"):
        raw = values.get("requirements")
        if isinstance(raw, str):
            parts = re.split(r"[;\n]", raw)
        elif isinstance(raw, list):
            parts = raw
        else:
            parts = []
        requirements: list[str] = []
        seen: set[str] = set()
        for item in parts:
            text = _clean(item).strip(" ;")
            if not text or len(text) > 200 or is_placeholder(text):
                continue
            key = text.casefold()
            if key in seen:
                continue
            seen.add(key)
            requirements.append(text)
        if not requirements or len(requirements) > 30:
            errors["requirements"] = "Enter between 1 and 30 requirements."
        else:
            normalized["requirements"] = requirements

    if str(document.get("source_type") or "") == "city_site":
        source_url = str(document.get("source_url") or "")
    else:
        source_url = str(values.get("source_url") or "").strip()
        if "source_url" not in absent and ("source_url" in values or mode == "continue"):
            raw = values.get("source_url")
            if _explicit_placeholder(raw):
                errors["source_url"] = _placeholder_error("source_link", "source link")
            elif not source_url:
                errors["source_url"] = "Enter a source URL."
            else:
                try:
                    checked = validate_public_url(source_url)
                    normalized["source_url"] = checked["url"]
                except SourceProblem:
                    errors["source_url"] = "Enter an HTTPS URL on an allowed government domain."
    if source_url:
        fields["source_url"] = source_url

    if "replaces_document_id" in values:
        replace_id = str(values.get("replaces_document_id") or "").strip()
        if replace_id:
            try:
                normalized["replaces_document_id"] = str(UUID(replace_id))
                fields["replaces_document_id"] = normalized["replaces_document_id"]
            except ValueError:
                errors["replaces_document_id"] = "Choose a valid version to replace."

    return errors, normalized, fields


@router.patch("/{document_id}/metadata")
def save_metadata(
    document_id: str,
    payload: MetadataRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document = _require_draft(document_id)
        incoming = payload.expected_updated_at.astimezone(timezone.utc)
        current = _parse_datetime(document.get("updated_at"))
        if current is not None and current != incoming:
            raise SourceProblem(409, "stale_document", "This draft changed elsewhere. Reload and try again.")

        lookups = repository_admin.get_source_lookups()
        values = {key: payload.values[key] for key in METADATA_KEYS if key in payload.values}
        absent_fields = source_metadata.normalise_absent(payload.confirm_absent)
        errors: dict[str, str] = {}
        for field in sorted(absent_fields):
            if field not in FIELD_TO_METADATA:
                errors["confirm_absent"] = "Unknown field marked as not in the document."
                break
        absent_legacy = {FIELD_TO_METADATA[field] for field in absent_fields if field in FIELD_TO_METADATA}
        if "service" in absent_fields:
            absent_legacy.add("service_name_text")
        if "issuing_office" in absent_fields:
            absent_legacy.add("office_name_text")
        validation_errors, normalized, fields = _validate_metadata(
            values,
            lookups,
            document,
            payload.mode,
            absent_legacy,
        )
        errors.update(validation_errors)
        if errors:
            raise SourceProblem(422, "validation_failed", "Please correct the highlighted fields.", errors)

        for legacy in absent_legacy:
            normalized.pop(legacy, None)

        field_status = dict(document.get("field_status") or {})
        for raw_key, raw_value in (payload.confirm_absent or {}).items():
            field = source_metadata.normalise_absent({raw_key: raw_value})
            for name in field:
                if name not in FIELD_TO_METADATA:
                    continue
                if raw_value:
                    field_status[name] = "admin_confirmed_absent"
                elif field_status.get(name) == "admin_confirmed_absent":
                    field_status.pop(name, None)
        legacy_aliases = {
            "service_name_text": "service",
            "office_name_text": "issuing_office",
        }
        for legacy, value in normalized.items():
            field = legacy_aliases.get(legacy) or METADATA_TO_FIELD.get(legacy)
            if field and field not in absent_fields and not is_placeholder(value):
                field_status[field] = "admin_set"

        merged = dict(document.get("service_fields") or {})
        merged.update(normalized)
        for legacy in absent_legacy:
            merged.pop(legacy, None)

        service_created = False
        office_created = False
        if payload.mode == "continue":
            resolved_service, service_created, lookups = _resolve_service(
                values,
                lookups,
                admin,
                request,
                payload.confirm_new_service,
            )
            resolved_office, office_created, lookups = _resolve_office(
                values,
                lookups,
                admin,
                request,
                payload.confirm_new_office,
            )
            if resolved_service:
                fields["service_id"] = resolved_service
            if resolved_office:
                fields["office_code"] = resolved_office
                fields["office"] = next(
                    (
                        str(row.get("name") or "")
                        for row in lookups.get("offices") or []
                        if str(row.get("code") or "") == resolved_office
                    ),
                    "",
                )

        # FIX 4b: resolved service/office IDs must also land in service_fields,
        # otherwise review checks report "Add the service" / "Add the office".
        service_id = fields.get("service_id")
        if service_id:
            merged["service_id"] = service_id
            merged.pop("service_name_text", None)
        office_code = fields.get("office_code")
        if office_code:
            merged["office_code"] = office_code
            merged.pop("office_name_text", None)

        fields["service_fields"] = merged
        fields["field_status"] = field_status
        if payload.mode == "continue":
            fields["wizard_step"] = max(int(document.get("wizard_step") or 1), 4)

        updated = repository_admin.update_source_document(str(document["id"]), fields)
        if updated is None:
            raise SourceProblem(409, "stale_document", "This draft changed elsewhere. Reload and try again.")

        warnings: list[dict] = []
        if merged.get("valid_until"):
            try:
                if date.fromisoformat(str(merged["valid_until"])) < app_now().date():
                    warnings.append(
                        {
                            "code": "validity_ended",
                            "message": "This document's validity has already ended.",
                        }
                    )
            except ValueError:
                pass

        action = "source_metadata_saved" if payload.mode == "continue" else "source_draft_saved"
        summary = "Metadata saved" if payload.mode == "continue" else "Draft saved"
        write_audit(
            admin,
            action,
            "document",
            str(document["id"]),
            _clean(document.get("title")),
            summary,
            request,
        )
        extraction = repository_admin.get_source_extraction(str(document["id"]))
        response = _metadata_response(updated, extraction, merged)
        response["warnings"] = warnings
        response["service_created"] = service_created
        response["office_created"] = office_created
        return response
    except SourceProblem as problem:
        raise _problem_exception(problem)