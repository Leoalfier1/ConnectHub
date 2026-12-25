from datetime import datetime, timezone
from math import ceil
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.schemas import DocumentUpdateRequest
from app.admin.security import admin_http_exception, require_admin
from app.services import repository as service_repository

router = APIRouter(prefix="/api/admin", tags=["admin-documents"])

STATUSES = {"draft", "pending", "approved", "archived"}


def _invalid(message: str):
    raise admin_http_exception(422, "invalid_query", message)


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


def _list_item(row: dict) -> dict:
    service_id = row.get("service_id")
    office_code = row.get("office_code")
    result = {
        "id": str(row.get("id") or ""),
        "title": str(row.get("title") or ""),
        "doc_type": str(row.get("doc_type") or "pdf"),
        "service": {
            "id": str(service_id or ""),
            "name": str(row.get("service_name") or ""),
            "short_name": str(row.get("service_short_name") or row.get("service_name") or ""),
        },
        "office": {
            "code": str(office_code or ""),
            "name": str(row.get("office") or ""),
        },
        "source_type": str(row.get("source_type") or "upload"),
        "status": str(row.get("status") or "draft"),
        "is_sample": bool(row.get("is_sample")),
        "updated_at": row.get("updated_at"),
    }
    result["doc_type"] = str(row.get("doc_type") or "pdf")
    if row.get("source_format") or row.get("mime_type"):
        result["source_format"] = str(row.get("source_format") or "")
        result["mime_type"] = str(row.get("mime_type") or "")
    if "ocr_used" in row:
        result["ocr_used"] = bool(row.get("ocr_used"))
    return result


def _detail_response(detail: dict, returned_to_review: bool | None = None) -> dict:
    response = dict(detail)
    if returned_to_review is not None:
        response["returned_to_review"] = returned_to_review
    return response


@router.get("/documents")
def documents(
    q: str = "",
    status: str = "",
    service: str = "",
    office: str = "",
    page: int = 1,
    page_size: int = 6,
    admin: dict = Depends(require_admin),
) -> dict:
    query = q.strip()
    if len(query) > 100:
        _invalid("Search text must be 100 characters or fewer.")
    if status and status not in STATUSES:
        _invalid("Choose a valid status.")
    if service:
        try:
            service = str(UUID(service))
        except ValueError:
            _invalid("Choose a valid service.")
    if office and repository_admin.get_office_record(office) is None:
        _invalid("Choose a valid office.")
    if page < 1:
        _invalid("Page must be 1 or greater.")
    if page_size < 1 or page_size > 50:
        _invalid("Page size must be between 1 and 50.")

    service_filter = service or None
    status_filter = status or None
    office_filter = office or None
    total, sample_count = repository_admin.count_admin_documents(
        query, status_filter, service_filter, office_filter
    )
    total_pages = max(1, ceil(total / page_size))
    rows = []
    if page <= total_pages:
        rows = repository_admin.list_admin_documents(
            query,
            status_filter,
            service_filter,
            office_filter,
            page_size,
            (page - 1) * page_size,
        )
    return {
        "items": [_list_item(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "sample_count": sample_count,
    }


@router.get("/documents/lookups")
def document_lookups(admin: dict = Depends(require_admin)) -> dict:
    return repository_admin.get_document_lookups()


@router.get("/documents/{document_id}")
def document_detail(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document_id = str(UUID(document_id))
    except ValueError:
        _invalid("Document ID must be a valid UUID.")
    detail = repository_admin.get_admin_document_detail(document_id)
    if detail is None:
        raise admin_http_exception(404, "not_found", "Document not found.")
    return detail


@router.patch("/documents/{document_id}")
def update_document(
    document_id: str,
    payload: DocumentUpdateRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document_id = str(UUID(document_id))
    except ValueError:
        _invalid("Document ID must be a valid UUID.")

    record = repository_admin.get_admin_document_record(document_id)
    if record is None:
        raise admin_http_exception(404, "not_found", "Document not found.")

    expected = _parse_datetime(payload.expected_updated_at)
    stored = _parse_datetime(record.get("updated_at"))
    if expected is None or stored is None or expected != stored:
        raise admin_http_exception(
            409,
            "stale_document",
            "This document was changed by someone else. Reload and try again.",
        )

    service = repository_admin.get_service_record(str(payload.service_id))
    office = repository_admin.get_office_record(payload.office_code)
    if service is None:
        _invalid("Choose a valid service.")
    if office is None:
        _invalid("Choose a valid office.")

    doc_type = str(record.get("doc_type") or "pdf")
    if doc_type != "webpage" and payload.source_url:
        _invalid("Source URL is only available for web documents.")

    new_values = {
        "title": payload.title,
        "service_id": str(payload.service_id),
        "office_code": payload.office_code,
        "effective_date": payload.effective_date.isoformat() if payload.effective_date else None,
        "validity_until": payload.validity_until.isoformat() if payload.validity_until else None,
        "description": payload.description or "",
    }
    if doc_type == "webpage":
        new_values["source_url"] = payload.source_url or None

    service_fields = dict(record.get("service_fields") or {})
    for key, value in (("valid_from", new_values["effective_date"]),
                       ("valid_until", new_values["validity_until"]),
                       ("service_id", new_values["service_id"]),
                       ("office_code", new_values["office_code"])):
        if value:
            service_fields[key] = value
        elif key in ("valid_from", "valid_until"):
            service_fields.pop(key, None)
    update_fields = dict(new_values)
    update_fields["service_fields"] = service_fields

    changed = [
        "title"
        for old, new in [(record.get("title"), new_values["title"])] if str(old or "") != str(new or "")
    ]
    if str(record.get("service_id") or "") != new_values["service_id"]:
        changed.append("service_id")
    if str(record.get("office_code") or "") != new_values["office_code"]:
        changed.append("office_code")
    if str(record.get("effective_date") or "")[:10] != str(new_values["effective_date"] or ""):
        changed.append("effective_date")
    if str(record.get("validity_until") or "")[:10] != str(new_values["validity_until"] or ""):
        changed.append("validity_until")
    if "source_url" in new_values and str(record.get("source_url") or "") != str(new_values["source_url"] or ""):
        changed.append("source_url")
    if str(record.get("description") or "") != str(new_values["description"] or ""):
        changed.append("description")

    returned_to_review = False
    update_fields["office"] = str(office.get("name") or "")
    if str(record.get("status") or "") == "approved":
        update_fields["status"] = "pending"
        returned_to_review = True
        changed.append("status")

    updated = repository_admin.update_admin_document(document_id, update_fields)
    if updated is None:
        raise admin_http_exception(404, "not_found", "Document not found.")
    if returned_to_review:
        service_repository.clear_service_evidence_cache()
        service_repository.clear_document_preview_cache(document_id)
    write_audit(
        admin,
        "document_metadata_updated",
        entity_type="document",
        entity_id=document_id,
        entity_title=str(updated.get("title") or ""),
        summary="Updated " + ", ".join(changed) if changed else "No fields changed.",
        request=request,
    )
    detail = repository_admin.get_admin_document_detail(document_id)
    return _detail_response(detail or {}, returned_to_review)


@router.post("/documents/{document_id}/archive")
def archive_document(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document_id = str(UUID(document_id))
    except ValueError:
        _invalid("Document ID must be a valid UUID.")

    record = repository_admin.get_admin_document_record(document_id)
    if record is None:
        raise admin_http_exception(404, "not_found", "Document not found.")
    if str(record.get("status") or "") == "archived":
        raise admin_http_exception(409, "already_archived", "This document is already archived.")

    updated = repository_admin.set_admin_document_status(document_id, "archived")
    if updated is None:
        raise admin_http_exception(404, "not_found", "Document not found.")
    service_repository.clear_service_evidence_cache(record.get("service_id"))
    service_repository.clear_document_preview_cache(document_id)
    write_audit(
        admin,
        "document_archived",
        entity_type="document",
        entity_id=document_id,
        entity_title=str(updated.get("title") or ""),
        summary="Document archived.",
        request=request,
    )
    return _detail_response(repository_admin.get_admin_document_detail(document_id) or {})


@router.post("/documents/{document_id}/restore")
def restore_document(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document_id = str(UUID(document_id))
    except ValueError:
        _invalid("Document ID must be a valid UUID.")

    record = repository_admin.get_admin_document_record(document_id)
    if record is None:
        raise admin_http_exception(404, "not_found", "Document not found.")
    if str(record.get("status") or "") != "archived":
        raise admin_http_exception(409, "invalid_status", "Only archived documents can be restored.")

    updated = repository_admin.set_admin_document_status(document_id, "draft")
    if updated is None:
        raise admin_http_exception(404, "not_found", "Document not found.")
    service_repository.clear_service_evidence_cache(record.get("service_id"))
    service_repository.clear_document_preview_cache(document_id)
    write_audit(
        admin,
        "document_restored",
        entity_type="document",
        entity_id=document_id,
        entity_title=str(updated.get("title") or ""),
        summary="Document restored to draft.",
        request=request,
    )
    return _detail_response(repository_admin.get_admin_document_detail(document_id) or {})
