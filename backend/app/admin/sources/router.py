import hashlib
import re
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.security import admin_http_exception, enforce_source_rate_limit, require_admin
from app.admin.sources import pdf_extract, storage, web_extract
from app.admin.sources.config import app_now, max_upload_bytes
from app.admin.sources.schemas import AdvanceRequest, MetadataRequest, SourceProblem, UrlRequest
from app.admin.sources.suggest import suggest_metadata
from app.admin.sources.url_guard import normalize_url, validate_public_url

router = APIRouter(prefix="/api/admin/sources", tags=["admin-sources"])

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


def _safe_filename(value: str) -> str:
    name = str(value or "source.pdf").replace("\\", "/").split("/")[-1]
    name = _clean(name).replace('"', "")
    return (name or "source.pdf")[:200]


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
    is_webpage = str(document.get("source_type") or "") == "city_site" or not document.get("file_path")
    return {
        "id": str(document["id"]),
        "title": _clean(document.get("title")),
        "source_kind": "webpage" if is_webpage else "pdf",
        "original_filename": str(document.get("original_filename") or "") or None,
        "file_size_bytes": document.get("file_size_bytes"),
        "page_count": document.get("page_count"),
        "source_url": str(document.get("source_url") or "") or None,
        "is_sample": bool(document.get("is_sample")),
        "wizard_step": step,
        "max_step": min(5, step),
        "created_at": document.get("created_at"),
        "updated_at": document.get("updated_at"),
    }


def _insert_extraction(document_id: str, result: dict, method: str) -> None:
    record = {
        "document_id": document_id,
        "method": method,
        "page_count": int(result.get("page_count") or 1),
        "char_count": int(result.get("char_count") or 0),
        "blocks": result.get("blocks") or [],
        "warnings": result.get("warnings") or [],
        "truncated": bool(result.get("truncated")),
    }
    repository_admin.insert_source_extraction(record)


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
    file: UploadFile = File(...),
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_source_rate_limit(admin, "upload")
    maximum = max_upload_bytes()
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > maximum + 1024 * 1024:
        raise _problem_exception(
            SourceProblem(413, "file_too_large", f"Files must be {maximum // (1024 * 1024)} MB or smaller.")
        )

    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = await file.read(1024 * 1024)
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
        await file.close()

    data = b"".join(chunks)
    try:
        extracted = pdf_extract.extract_pdf(data)
        filename = _safe_filename(file.filename or "source.pdf")
        sha256 = hashlib.sha256(data).hexdigest()
        duplicate = repository_admin.find_source_duplicate("file_sha256", sha256)
        if duplicate:
            raise SourceProblem(
                409,
                "duplicate_file",
                f"This file is already registered as “{_clean(duplicate.get('title'))}”.",
            )

        title = _clean(extracted.get("title")) or Path(filename).stem
        version = _version_for_filename(filename)
        if version and version.casefold() not in title.casefold():
            title = f"{title} {version}"
        title = title[:200]

        document_id = storage.new_document_id()
        file_path = storage.document_path(document_id, sha256)
        storage.upload_pdf(document_id, sha256, data)
        try:
            document = repository_admin.insert_source_draft(
                {
                    "id": document_id,
                    "title": title,
                    "doc_type": "pdf",
                    "source_type": "upload",
                    "file_path": file_path,
                    "source_url": None,
                    "original_filename": filename,
                    "file_size_bytes": total,
                    "file_sha256": sha256,
                    "page_count": int(extracted["page_count"]),
                    "is_sample": bool(extracted.get("is_sample")),
                    "status": "draft",
                    "wizard_step": 1,
                    "service_fields": {},
                    "created_by": str(admin.get("user_id") or "") or None,
                }
            )
        except Exception:
            storage.remove_file(file_path)
            raise SourceProblem(
                409,
                "duplicate_file",
                "This file is already registered as a non-archived document.",
            )
        if document is None:
            storage.remove_file(file_path)
            raise SourceProblem(500, "registration_failed", "The source could not be registered.")

        try:
            _insert_extraction(document_id, extracted, "pdf_text")
        except Exception:
            _cleanup_failed_draft(document_id, file_path)
            raise SourceProblem(500, "registration_failed", "The source could not be registered.")
    except SourceProblem as problem:
        raise _problem_exception(problem)

    write_audit(
        admin,
        "source_uploaded",
        "document",
        document_id,
        title,
        f"Uploaded {filename}",
        request,
    )
    return _source_summary(document)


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
    repository_admin.delete_source_extraction(document_id)
    storage.remove_file(file_path)
    repository_admin.delete_source_document(document_id)
    write_audit(admin, "source_draft_discarded", "document", document_id, title, "Draft discarded", request)
    return None


@router.get("/{document_id}/extraction")
def get_extraction(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"]))
        if extraction is None:
            raise SourceProblem(404, "extraction_not_found", "No extraction is available for this draft.")
        blocks = extraction.get("blocks") or []
        truncated = bool(extraction.get("truncated")) or len(blocks) > 400
        return {
            "document_id": str(document["id"]),
            "title": _clean(document.get("title")),
            "method": str(extraction.get("method") or "pdf_text"),
            "page_count": int(extraction.get("page_count") or 1),
            "char_count": int(extraction.get("char_count") or 0),
            "blocks": blocks[:400],
            "warnings": extraction.get("warnings") or [],
            "truncated": truncated,
            "extracted_at": extraction.get("extracted_at"),
        }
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
        data = storage.download_pdf(file_path)
        filename = _safe_filename(str(document.get("original_filename") or "source.pdf"))
        return Response(
            content=data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'inline; filename="{filename}"',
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
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document = _require_draft(document_id)
        if repository_admin.get_source_extraction(str(document["id"])) is None:
            raise SourceProblem(422, "extraction_required", "An extraction is required before continuing.")
        step = max(int(document.get("wizard_step") or 1), payload.from_step + 1)
        updated = repository_admin.update_source_document(
            str(document["id"]), {"wizard_step": step}
        )
        return {"wizard_step": step, "max_step": min(5, step), "updated_at": (updated or {}).get("updated_at")}
    except SourceProblem as problem:
        raise _problem_exception(problem)


def _metadata_response(document: dict, extraction: dict | None, values_override: dict | None = None) -> dict:
    lookups = repository_admin.get_source_lookups()
    saved = dict(document.get("service_fields") or {})
    blocks = (extraction or {}).get("blocks") or []
    suggestions = suggest_metadata(
        blocks,
        lookups,
        str(document.get("doc_type") or "pdf"),
        bool(document.get("is_sample")),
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

    return {
        "document_id": str(document["id"]),
        "wizard_step": int(document.get("wizard_step") or 1),
        "values": values,
        "suggestions": suggested_values,
        "suggested_keys": suggestions.get("suggested_keys") or [],
        "source_url_locked": str(document.get("source_type") or "") == "city_site",
        "version_note": version_note,
        "lookups": {
            "services": lookups.get("services") or [],
            "offices": lookups.get("offices") or [],
            "categories": lookups.get("categories") or [],
        },
        "updated_at": document.get("updated_at"),
    }


@router.get("/{document_id}/metadata")
def get_metadata(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document = _require_draft(document_id)
        extraction = repository_admin.get_source_extraction(str(document["id"]))
        return _metadata_response(document, extraction)
    except SourceProblem as problem:
        raise _problem_exception(problem)


def _validate_metadata(values: dict, lookups: dict, document: dict, mode: str) -> tuple[dict, dict, dict[str, str]]:
    errors: dict[str, str] = {}
    normalized: dict[str, object] = {}
    fields: dict = {}

    service_ids = {str(row["id"]) for row in lookups.get("services") or []}
    office_codes = {str(row["code"]): str(row.get("name") or "") for row in lookups.get("offices") or []}
    category_codes = {str(row["code"]) for row in lookups.get("categories") or []} or CATEGORIES

    service_id = str(values.get("service_id") or "").strip()
    if "service_id" in values or mode == "continue":
        if not service_id or service_id not in service_ids:
            errors["service_id"] = "Choose a service."
        else:
            normalized["service_id"] = service_id
            fields["service_id"] = service_id

    doc_category = str(values.get("doc_category") or "").strip()
    if "doc_category" in values or mode == "continue":
        if doc_category not in category_codes:
            errors["doc_category"] = "Choose a document category."
        else:
            normalized["doc_category"] = doc_category
            fields["doc_category"] = doc_category

    office_code = str(values.get("office_code") or "").strip()
    if "office_code" in values or mode == "continue":
        if office_code not in office_codes:
            errors["office_code"] = "Choose an office."
        else:
            normalized["office_code"] = office_code
            fields["office_code"] = office_code
            fields["office"] = office_codes[office_code]

    document_date = _parse_date(values.get("document_date"))
    if "document_date" in values or mode == "continue":
        if not document_date:
            errors["document_date"] = "Enter a valid issue date."
        else:
            normalized["document_date"] = document_date
            fields["document_date"] = document_date

    valid_from = _parse_date(values.get("valid_from"))
    valid_until = _parse_date(values.get("valid_until"))
    if "valid_from" in values or mode == "continue":
        if not valid_from:
            errors["valid_from"] = "Enter a valid effective date."
        else:
            normalized["valid_from"] = valid_from
    if "valid_until" in values or mode == "continue":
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
        if key in values or mode == "continue":
            value = _clean(values.get(key))
            if not value or len(value) > 200:
                errors[key] = f"Enter {key.replace('_', ' ')} in 200 characters or fewer."
            else:
                normalized[key] = value
    if "conditions" in values:
        conditions = _clean(values.get("conditions"))
        if len(conditions) > 1000:
            errors["conditions"] = "Conditions must be 1000 characters or fewer."
        else:
            normalized["conditions"] = conditions

    if "requirements" in values or mode == "continue":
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
            if not text or len(text) > 200:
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
        if "source_url" in values or mode == "continue":
            if not source_url:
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
        errors, normalized, fields = _validate_metadata(values, lookups, document, payload.mode)
        if errors:
            raise SourceProblem(422, "validation_failed", "Please correct the highlighted fields.", errors)

        merged = dict(document.get("service_fields") or {})
        merged.update(normalized)
        fields["service_fields"] = merged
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
        return response
    except SourceProblem as problem:
        raise _problem_exception(problem)
