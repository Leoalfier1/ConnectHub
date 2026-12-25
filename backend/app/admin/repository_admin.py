import logging
import os

from supabase import create_client

from app.admin.repository.plan import display_title
from app.admin.sources import config as source_config
from app.admin.sources import detect
from app.admin.sources import extract as source_extract
from app.admin.sources import ocr as source_ocr
from app.db import supabase, supabase_long

logger = logging.getLogger(__name__)


def authenticate_admin(email: str, password: str) -> dict | None:
    supabase_url = os.environ.get("SUPABASE_URL", "")
    anon_key = os.environ.get("SUPABASE_ANON_KEY", "")
    if not supabase_url or not anon_key:
        return None

    client = None
    try:
        client = create_client(supabase_url, anon_key)
        response = client.auth.sign_in_with_password(
            {"email": email, "password": password}
        )
        user = getattr(response, "user", None)
        user_id = getattr(user, "id", None) if user is not None else None
        if not user_id:
            return None
        return {
            "id": str(user_id),
            "email": str(getattr(user, "email", None) or email),
        }
    except Exception:
        logger.warning("Administrator sign-in attempt failed")
        return None
    finally:
        if client is not None:
            try:
                client.auth.sign_out()
            except Exception:
                pass


def get_admin_profile(user_id: str) -> dict | None:
    try:
        response = (
            supabase.table("admin_profiles")
            .select("user_id, full_name, role, is_active")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )
        rows = response.data or []
        if not rows:
            return None
        row = dict(rows[0])
        return {
            "user_id": str(row.get("user_id") or user_id),
            "full_name": str(row.get("full_name") or ""),
            "role": str(row.get("role") or "administrator"),
            "is_active": bool(row.get("is_active")),
        }
    except Exception:
        logger.warning("Administrator profile lookup failed")
        return None


def get_auth_user_email(user_id: str) -> str | None:
    try:
        response = supabase.auth.admin.get_user_by_id(user_id)
        user = response.get("user") if isinstance(response, dict) else getattr(response, "user", None)
        if user is None:
            return None
        email = user.get("email") if isinstance(user, dict) else getattr(user, "email", None)
        return str(email) if email else None
    except Exception:
        logger.warning("Administrator email lookup failed")
        return None


def insert_audit_log(record: dict) -> None:
    supabase.table("admin_audit_log").insert(record).execute()


DOCUMENT_DETAIL_COLUMNS = (
    "id, title, doc_type, source_url, file_path, service_id, office, office_code, "
    "source_type, effective_date, validity_until, status, metadata, is_sample, "
    "description, wizard_step, published_at, created_by, created_at, updated_at, "
    "source_format, mime_type, field_status, metadata_prefilled_at, service_fields"
)
LEGACY_DOCUMENT_DETAIL_COLUMNS = (
    "id, title, doc_type, source_url, file_path, service_id, office, office_code, "
    "source_type, effective_date, validity_until, status, metadata, is_sample, "
    "description, wizard_step, published_at, created_by, created_at, updated_at, "
    "source_format, mime_type, service_fields"
)


def _missing_column(error: Exception) -> bool:
    code = str(getattr(error, "code", "") or "")
    message = str(getattr(error, "message", "") or error)
    return code == "42703" or ("does not exist" in message and "column" in message)


def _execute_with_columns(build, columns: str, fallback: str):
    try:
        return build(columns).execute()
    except Exception as error:
        if not _missing_column(error):
            raise
        return build(fallback).execute()

SOURCE_EXTRACTION_COLUMNS = (
    "document_id, method, status, error_code, page_count, char_count, blocks, warnings, "
    "truncated, ocr_used, ocr_confidence, ocr_engine, low_confidence_pages, "
    "ocr_verified_by, ocr_verified_at, extracted_at, extractor_version, quality, quality_score, "
    "issues, confirmed_by, confirmed_at, edited, revision"
)

SOURCE_EXTRACTION_DEFAULTS = {
    "status": "done",
    "error_code": None,
    "ocr_used": False,
    "ocr_confidence": None,
    "ocr_engine": None,
    "low_confidence_pages": [],
    "ocr_verified_by": None,
    "ocr_verified_at": None,
    "extractor_version": None,
    "quality": {},
    "quality_score": None,
    "issues": [],
    "confirmed_by": None,
    "confirmed_at": None,
    "edited": False,
    "revision": 1,
}

SOURCE_EXTRACTION_LEGACY_COLUMNS = (
    "document_id, method, page_count, char_count, blocks, warnings, truncated, extracted_at"
)
SOURCE_EXTRACTION_PARTIAL_COLUMNS = f"{SOURCE_EXTRACTION_LEGACY_COLUMNS}, status"
SOURCE_EXTRACTION_COLUMN_SETS = (
    SOURCE_EXTRACTION_COLUMNS,
    SOURCE_EXTRACTION_PARTIAL_COLUMNS,
    SOURCE_EXTRACTION_LEGACY_COLUMNS,
)

CLEAN_TEXT_COLUMNS = (
    "document_id, extraction_revision, text, blocks, normalisation_report, text_sha256, created_at"
)

FIELD_SUGGESTION_COLUMNS = (
    "id, document_id, extraction_revision, field_key, value, status, method, confidence, "
    "source, alternatives, created_at"
)


def _rows(response) -> list[dict]:
    return [dict(row) for row in (getattr(response, "data", None) or [])]


def _first_row(response) -> dict | None:
    rows = _rows(response)
    return rows[0] if rows else None


def _approved_not_published_count(row: dict) -> int:
    value = row.get("approved_not_published")
    if value is not None:
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            pass
    try:
        response = (
            supabase.table("documents")
            .select("id")
            .eq("status", "approved")
            .is_("published_at", None)
            .execute()
        )
        return len(_rows(response))
    except Exception:
        return 0


def get_dashboard_stats(days: int = 30) -> dict:
    response = supabase.rpc("admin_dashboard_stats", {"p_days": days}).execute()
    row = _rpc_object(response)
    return {
        "total_documents": int(row.get("total_documents") or 0),
        "services_with_documents": int(row.get("services_with_documents") or 0),
        "pending": int(row.get("pending") or 0),
        "approved": int(row.get("approved") or 0),
        "approved_not_published": _approved_not_published_count(row),
        "recently_updated": int(row.get("recently_updated") or 0),
        "answered": int(row.get("answered") or 0),
        "limitations": int(row.get("limitations") or 0),
        "unsupported": int(row.get("unsupported") or 0),
        "has_sample_data": bool(row.get("has_sample_data")),
    }


def get_recent_activity(limit: int = 4) -> list[dict]:
    response = (
        supabase.table("admin_audit_log")
        .select("id, entity_type, entity_title, action, admin_name, created_at")
        .in_("entity_type", ["document", "repository"])
        .order("created_at", desc=True)
        .limit(max(limit * 3, 12))
        .execute()
    )
    excluded = {"document_published", "document_retired"}
    return [
        row
        for row in _rows(response)
        if str(row.get("action") or "") not in excluded
    ][:limit]


def list_admin_documents(
    q: str,
    status: str | None,
    service: str | None,
    office: str | None,
    limit: int,
    offset: int,
) -> list[dict]:
    response = supabase.rpc(
        "admin_list_documents",
        {
            "p_q": q or None,
            "p_status": status or None,
            "p_service": service or None,
            "p_office": office or None,
            "p_limit": limit,
            "p_offset": offset,
        },
    ).execute()
    rows = _rows(response)
    try:
        ids = [str(row["id"]) for row in rows if row.get("id")]
        if ids:
            formats = {
                str(row["id"]): str(row.get("source_format") or "")
                for row in _rows(
                    supabase.table("documents").select("id, source_format").in_("id", ids).execute()
                )
            }
            ocr_ids = {
                str(row["document_id"])
                for row in _rows(
                    supabase.table("document_extractions")
                    .select("document_id, ocr_used")
                    .in_("document_id", ids)
                    .execute()
                )
                if row.get("ocr_used")
            }
            for row in rows:
                row["source_format"] = formats.get(str(row.get("id")), "")
                row["ocr_used"] = str(row.get("id")) in ocr_ids
    except Exception:
        pass
    return rows


def get_document_lookups() -> dict:
    services = _rows(
        supabase.table("services").select("id, name, short_name").order("name").execute()
    )
    offices = _rows(
        supabase.table("offices").select("code, name").order("name").execute()
    )
    return {
        "statuses": ["draft", "pending", "approved", "archived"],
        "services": [
            {
                "id": str(row["id"]),
                "name": str(row.get("name") or ""),
                "short_name": str(row.get("short_name") or row.get("name") or ""),
            }
            for row in services
        ],
        "offices": [
            {"code": str(row["code"]), "name": str(row.get("name") or "")}
            for row in offices
        ],
        "extensions": [
            "pdf", "docx", "doc", "xlsx", "xls", "csv", "pptx", "ppt",
            "odt", "ods", "odp", "txt", "md", "html", "htm", "rtf",
            "jpg", "jpeg", "png", "webp", "tif", "tiff", "bmp", "gif",
        ],
        "formats": sorted(
            {"pdf", "docx", *source_extract.LEGACY_FORMATS, *source_extract.SPREADSHEET_FORMATS,
             *source_extract.PRESENTATION_FORMATS, *source_extract.TEXT_FORMATS,
             *source_extract.IMAGE_FORMATS}
        ),
        "max_upload_bytes": source_config.max_upload_bytes(),
        "max_files_per_upload": source_config.max_files_per_upload(),
        "ocr_available": source_ocr.available(),
        "ocr_languages": source_ocr.installed_languages(),
        "legacy_conversion_available": bool(source_config.libreoffice_cmd()),
    }


def get_admin_document_record(document_id: str) -> dict | None:
    response = _execute_with_columns(
        lambda columns: supabase.table("documents")
        .select(columns)
        .eq("id", document_id)
        .limit(1),
        DOCUMENT_DETAIL_COLUMNS,
        LEGACY_DOCUMENT_DETAIL_COLUMNS,
    )
    return _first_row(response)


def get_service_record(service_id: str) -> dict | None:
    response = (
        supabase.table("services")
        .select("id, name, short_name")
        .eq("id", service_id)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def get_office_record(office_code: str) -> dict | None:
    response = (
        supabase.table("offices")
        .select("code, name")
        .eq("code", office_code)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def count_document_passages(document_id: str) -> int:
    response = (
        supabase.table("chunks").select("id", count="exact").eq("document_id", document_id).execute()
    )
    return int(getattr(response, "count", 0) or 0)


def get_document_history(document_id: str, limit: int = 5) -> list[dict]:
    response = (
        supabase.table("admin_audit_log")
        .select("id, action, admin_name, created_at, summary")
        .eq("entity_type", "document")
        .eq("entity_id", document_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return _rows(response)


def get_admin_document_detail(document_id: str) -> dict | None:
    document = get_admin_document_record(document_id)
    if document is None:
        return None
    service = get_service_record(str(document.get("service_id") or "")) if document.get("service_id") else None
    office = get_office_record(str(document.get("office_code") or "")) if document.get("office_code") else None
    ocr_used = False
    try:
        extraction = get_source_extraction(document_id)
        ocr_used = bool(extraction and extraction.get("ocr_used"))
    except Exception:
        pass
    source_url = str(document.get("source_url") or "")
    if not source_url.lower().startswith(("http://", "https://")):
        source_url = ""
    return {
        "id": str(document["id"]),
        "title": str(document.get("title") or ""),
        "doc_type": str(document.get("doc_type") or "pdf"),
        "source_format": str(document.get("source_format") or ""),
        "mime_type": str(document.get("mime_type") or ""),
        "ocr_used": ocr_used,
        "service": {
            "id": str(service["id"]) if service else str(document.get("service_id") or ""),
            "name": str(service.get("name") or "") if service else "",
            "short_name": str(service.get("short_name") or service.get("name") or "") if service else "",
        },
        "office": {
            "code": str(office["code"]) if office else str(document.get("office_code") or ""),
            "name": str(office.get("name") or document.get("office") or "") if office else str(document.get("office") or ""),
        },
        "source_type": str(document.get("source_type") or "upload"),
        "source_url": source_url,
        "status": str(document.get("status") or "draft"),
        "is_sample": bool(document.get("is_sample")),
        "description": str(document.get("description") or ""),
        "wizard_step": int(document["wizard_step"]) if document.get("wizard_step") else None,
        "effective_date": str(document.get("effective_date") or "")[:10] or None,
        "validity_until": str(document.get("validity_until") or "")[:10] or None,
        "created_at": document.get("created_at"),
        "updated_at": document.get("updated_at"),
        "passages_count": count_document_passages(document_id),
        "history": get_document_history(document_id),
        "publication": get_document_publication(document_id),
    }


def count_admin_documents(
    q: str,
    status: str | None,
    service: str | None,
    office: str | None,
) -> tuple[int, int]:
    documents = _rows(
        supabase.table("documents").select(
            "id, title, description, office, office_code, source_url, status, is_sample, service_id"
        ).execute()
    )
    services = _rows(supabase.table("services").select("id, name, short_name").execute())
    service_names = {
        str(row["id"]): f"{row.get('name') or ''} {row.get('short_name') or ''}".casefold()
        for row in services
    }
    needle = q.strip().casefold()
    total = 0
    sample_count = 0
    for row in documents:
        if status and str(row.get("status") or "") != status:
            continue
        if service and str(row.get("service_id") or "") != service:
            continue
        if office and str(row.get("office_code") or "") != office:
            continue
        if needle:
            searchable = " ".join(
                str(row.get(key) or "")
                for key in ("title", "description", "office", "office_code", "source_url")
            )
            searchable += " " + service_names.get(str(row.get("service_id") or ""), "")
            if needle not in searchable.casefold():
                continue
        total += 1
        if row.get("is_sample"):
            sample_count += 1
    return total, sample_count


def update_admin_document(document_id: str, fields: dict) -> dict | None:
    response = _execute_with_columns(
        lambda columns: supabase.table("documents")
        .update(fields)
        .eq("id", document_id)
        .select(columns),
        DOCUMENT_DETAIL_COLUMNS,
        LEGACY_DOCUMENT_DETAIL_COLUMNS,
    )
    return _first_row(response)


def set_admin_document_status(document_id: str, status: str) -> dict | None:
    response = _execute_with_columns(
        lambda columns: supabase.table("documents")
        .update({"status": status})
        .eq("id", document_id)
        .select(columns),
        DOCUMENT_DETAIL_COLUMNS,
        LEGACY_DOCUMENT_DETAIL_COLUMNS,
    )
    return _first_row(response)


SOURCE_DOCUMENT_COLUMNS = (
    "id, title, doc_type, source_format, mime_type, source_url, file_path, service_id, office, office_code, "
    "source_type, effective_date, validity_until, status, metadata, is_sample, "
    "description, wizard_step, doc_category, document_date, original_filename, "
    "file_size_bytes, file_sha256, page_count, service_fields, replaces_document_id, "
    "published_at, created_by, created_at, updated_at, field_status, metadata_prefilled_at"
)
LEGACY_SOURCE_DOCUMENT_COLUMNS = (
    "id, title, doc_type, source_format, mime_type, source_url, file_path, service_id, office, office_code, "
    "source_type, effective_date, validity_until, status, metadata, is_sample, "
    "description, wizard_step, doc_category, document_date, original_filename, "
    "file_size_bytes, file_sha256, page_count, service_fields, replaces_document_id, "
    "published_at, created_by, created_at, updated_at"
)


def get_source_lookups() -> dict:
    services = _rows(
        supabase.table("services")
        .select("id, name, short_name, is_demo")
        .order("name")
        .execute()
    )
    offices = _rows(
        supabase.table("offices").select("code, name").order("name").execute()
    )
    return {
        "limits": {
            "max_upload_mb": int(os.environ.get("MAX_UPLOAD_MB", "20")),
            "max_pdf_pages": int(os.environ.get("MAX_PDF_PAGES", "200")),
            "max_html_mb": int(os.environ.get("MAX_HTML_MB", "5")),
            "max_files_per_upload": source_config.max_files_per_upload(),
            "max_image_pixels": source_config.max_image_pixels(),
            "ocr_max_pages": source_config.ocr_max_pages(),
        },
        "extensions": detect.allowed_extensions(),
        "formats": sorted(
            {"pdf", "docx", *source_extract.LEGACY_FORMATS, *source_extract.SPREADSHEET_FORMATS,
             *source_extract.PRESENTATION_FORMATS, *source_extract.TEXT_FORMATS,
             *source_extract.IMAGE_FORMATS}
        ),
        "ocr_available": source_ocr.available(),
        "ocr_languages": source_ocr.installed_languages(),
        "legacy_conversion_available": bool(source_config.libreoffice_cmd()),
        "services": [
            {
                "id": str(row["id"]),
                "name": str(row.get("name") or ""),
                "short_name": str(row.get("short_name") or row.get("name") or ""),
                "is_demo": bool(row.get("is_demo")),
            }
            for row in services
        ],
        "offices": [
            {"code": str(row["code"]), "name": str(row.get("name") or "")}
            for row in offices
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


def insert_service_record(record: dict) -> dict | None:
    response = (
        supabase.table("services")
        .insert(record)
        .select("id, name, short_name")
        .execute()
    )
    return _first_row(response)


def insert_office_record(record: dict) -> dict | None:
    response = (
        supabase.table("offices")
        .insert(record)
        .select("code, name")
        .execute()
    )
    return _first_row(response)


def insert_source_draft(record: dict) -> dict | None:
    response = _execute_with_columns(
        lambda columns: supabase.table("documents")
        .insert(record)
        .select(columns),
        SOURCE_DOCUMENT_COLUMNS,
        LEGACY_SOURCE_DOCUMENT_COLUMNS,
    )
    return _first_row(response)


def get_source_document(document_id: str) -> dict | None:
    response = _execute_with_columns(
        lambda columns: supabase.table("documents")
        .select(columns)
        .eq("id", document_id)
        .limit(1),
        SOURCE_DOCUMENT_COLUMNS,
        LEGACY_SOURCE_DOCUMENT_COLUMNS,
    )
    return _first_row(response)


def get_source_page_paths(document_id: str) -> list[str]:
    response = (
        supabase.table("documents")
        .select("page_paths")
        .eq("id", document_id)
        .limit(1)
        .execute()
    )
    row = _first_row(response)
    if not row or not isinstance(row.get("page_paths"), list):
        return []
    return [str(path) for path in row["page_paths"] if path]


def update_source_document(document_id: str, fields: dict) -> dict | None:
    response = _execute_with_columns(
        lambda columns: supabase.table("documents")
        .update(fields)
        .eq("id", document_id)
        .select(columns),
        SOURCE_DOCUMENT_COLUMNS,
        LEGACY_SOURCE_DOCUMENT_COLUMNS,
    )
    return _first_row(response)


def find_source_duplicate(column: str, value: str) -> dict | None:
    response = (
        supabase.table("documents")
        .select("id, title")
        .eq(column, value)
        .neq("status", "archived")
        .limit(1)
        .execute()
    )
    return _first_row(response)


def _filter_extraction_fields(record: dict, columns: str) -> dict:
    allowed = {name.strip() for name in columns.split(",") if name.strip()}
    return {key: value for key, value in record.items() if key in allowed}


def _extraction_write(build, payload: dict):
    last_error = None
    for columns in SOURCE_EXTRACTION_COLUMN_SETS:
        filtered = _filter_extraction_fields(payload, columns)
        try:
            return build(filtered, columns).execute()
        except Exception as exc:
            if not _missing_column(exc):
                raise
            last_error = exc
    raise last_error


def _extraction_select(document_id: str):
    last_error = None
    for columns in SOURCE_EXTRACTION_COLUMN_SETS:
        try:
            return (
                supabase.table("document_extractions")
                .select(columns)
                .eq("document_id", document_id)
                .limit(1)
                .execute()
            )
        except Exception as exc:
            if not _missing_column(exc):
                raise
            last_error = exc
    raise last_error


def insert_source_extraction(record: dict) -> dict | None:
    response = _extraction_write(
        lambda payload, columns: supabase.table("document_extractions")
        .insert(payload)
        .select(columns),
        record,
    )
    row = _first_row(response)
    if row is None:
        return None
    for key, value in SOURCE_EXTRACTION_DEFAULTS.items():
        row.setdefault(key, value)
    return row


def update_source_extraction(document_id: str, fields: dict) -> dict | None:
    response = _extraction_write(
        lambda payload, columns: supabase.table("document_extractions")
        .update(payload)
        .eq("document_id", document_id)
        .select(columns),
        fields,
    )
    row = _first_row(response)
    if row is None:
        return None
    for key, value in SOURCE_EXTRACTION_DEFAULTS.items():
        row.setdefault(key, value)
    return row


def get_source_extraction(document_id: str) -> dict | None:
    response = _extraction_select(document_id)
    row = _first_row(response)
    if row is None:
        return None
    for key, value in SOURCE_EXTRACTION_DEFAULTS.items():
        row.setdefault(key, value)
    row.setdefault("schema_version", 1)
    return row


def delete_source_extraction(document_id: str) -> None:
    supabase.table("document_extractions").delete().eq("document_id", document_id).execute()


def save_extraction_revision(
    document_id: str,
    blocks: list[dict],
    changed_by: str,
    changed_by_name: str,
    summary: str,
    quality: dict,
    quality_score: float | None,
    issues: list[dict],
    expected_revision: int,
) -> dict:
    response = supabase.rpc(
        "admin_save_extraction_revision",
        {
            "p_document_id": document_id,
            "p_blocks": blocks,
            "p_changed_by": changed_by,
            "p_changed_by_name": changed_by_name,
            "p_summary": summary,
            "p_quality": quality,
            "p_quality_score": quality_score,
            "p_issues": issues,
            "p_expected_revision": expected_revision,
        },
    ).execute()
    data = _rpc_object(response)
    if not data:
        raise ValueError("revision_not_saved")
    return data


def list_extraction_revisions(document_id: str, limit: int = 100) -> list[dict]:
    response = (
        supabase.table("extraction_revisions")
        .select("id, document_id, revision, changed_by, changed_by_name, summary, created_at")
        .eq("document_id", document_id)
        .order("revision", desc=True)
        .limit(limit)
        .execute()
    )
    return _rows(response)


def get_extraction_revision(document_id: str, revision: int) -> dict | None:
    response = (
        supabase.table("extraction_revisions")
        .select("id, document_id, revision, blocks, changed_by, changed_by_name, summary, created_at")
        .eq("document_id", document_id)
        .eq("revision", revision)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def confirm_extraction(
    document_id: str,
    admin_id: str,
    admin_name: str,
    confirmed_at: str,
    quality: dict | None = None,
) -> dict:
    fields = {
        "status": "done",
        "error_code": None,
        "confirmed_by": admin_id,
        "confirmed_at": confirmed_at,
        "ocr_verified_by": admin_id,
        "ocr_verified_at": confirmed_at,
    }
    if quality is not None:
        fields["quality"] = quality
    return update_source_extraction(document_id, fields) or {}


def upsert_document_clean_text(record: dict) -> dict | None:
    response = (
        supabase.table("document_clean_text")
        .upsert(record)
        .select(CLEAN_TEXT_COLUMNS)
        .execute()
    )
    return _first_row(response)


def get_document_clean_text(document_id: str) -> dict | None:
    response = (
        supabase.table("document_clean_text")
        .select(CLEAN_TEXT_COLUMNS)
        .eq("document_id", document_id)
        .order("extraction_revision", desc=True)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def replace_document_field_suggestions(document_id: str, revision: int, rows: list[dict]) -> None:
    supabase.table("document_field_suggestions").delete().eq("document_id", document_id).execute()
    if rows:
        supabase.table("document_field_suggestions").insert(rows).execute()


def list_document_field_suggestions(document_id: str) -> list[dict]:
    response = (
        supabase.table("document_field_suggestions")
        .select(FIELD_SUGGESTION_COLUMNS)
        .eq("document_id", document_id)
        .order("field_key")
        .execute()
    )
    return _rows(response)


def delete_source_document(document_id: str) -> None:
    supabase.table("documents").delete().eq("id", document_id).execute()


def find_version_note(service_id: str, doc_category: str, exclude_id: str) -> dict | None:
    response = (
        supabase.table("documents")
        .select("id, title")
        .eq("service_id", service_id)
        .eq("doc_category", doc_category)
        .neq("id", exclude_id)
        .neq("status", "archived")
        .order("updated_at", desc=True)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def list_expired_source_drafts() -> list[dict]:
    rows = _rows(
        supabase.table("documents")
        .select("id, file_path, source_type, wizard_step, status, updated_at")
        .eq("status", "draft")
        .execute()
    )
    return [row for row in rows if row.get("wizard_step") is not None and int(row["wizard_step"]) < 4]


# ---------------------------------------------------------------------------
# Indexing runs and passages
# ---------------------------------------------------------------------------

INDEX_RUN_COLUMNS = (
    "id, document_id, status, phase, total, done, chunk_count, fingerprint, "
    "embedding_model, embedding_dim, is_stub, error_code, started_by, started_at, "
    "heartbeat_at, finished_at, chunker_version, clean_text_sha256, integrity, "
    "warnings, resumed_from"
)

CHUNK_REVIEW_COLUMNS = (
    "id, document_id, content, section, page_number, position, metadata, "
    "char_count, content_sha256, embedding, block_ids, char_start, char_end, "
    "token_count, chunker_version, extraction_revision, clean_text_sha256, "
    "field_keys, quality"
)
CHUNK_LIGHT_COLUMNS = CHUNK_REVIEW_COLUMNS.replace(" embedding,", "")


def _rpc_object(response) -> dict:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return dict(data)
    if isinstance(data, list) and data:
        first = data[0]
        return dict(first) if isinstance(first, dict) else {}
    return {}


class IndexRunConflict(Exception):
    """Raised when the one-running-run-per-document guard rejects an insert."""


def _is_unique_violation(exc: Exception) -> bool:
    code = str(getattr(exc, "code", "") or "")
    text = str(getattr(exc, "message", "") or exc).casefold()
    return code == "23505" or "duplicate key value" in text or "one_running" in text


def create_index_run(record: dict) -> dict | None:
    try:
        response = (
            supabase.table("document_index_runs")
            .insert(record)
            .select(INDEX_RUN_COLUMNS)
            .execute()
        )
    except Exception as exc:
        if _is_unique_violation(exc):
            raise IndexRunConflict() from exc
        raise
    return _first_row(response)


def get_index_run(run_id: str) -> dict | None:
    response = (
        supabase.table("document_index_runs")
        .select(INDEX_RUN_COLUMNS)
        .eq("id", run_id)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def get_latest_index_run(document_id: str) -> dict | None:
    response = (
        supabase.table("document_index_runs")
        .select(INDEX_RUN_COLUMNS)
        .eq("document_id", document_id)
        .order("started_at", desc=True)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def get_running_index_run(document_id: str) -> dict | None:
    response = (
        supabase.table("document_index_runs")
        .select(INDEX_RUN_COLUMNS)
        .eq("document_id", document_id)
        .eq("status", "running")
        .limit(1)
        .execute()
    )
    return _first_row(response)


def update_index_run(run_id: str, fields: dict) -> dict | None:
    response = (
        supabase.table("document_index_runs")
        .update(fields)
        .eq("id", run_id)
        .select(INDEX_RUN_COLUMNS)
        .execute()
    )
    return _first_row(response)


def get_document_chunks(document_id: str, with_vectors: bool = False) -> list[dict]:
    response = (
        supabase.table("chunks")
        .select(CHUNK_REVIEW_COLUMNS if with_vectors else CHUNK_LIGHT_COLUMNS)
        .eq("document_id", document_id)
        .order("position", desc=False)
        .execute()
    )
    return _rows(response)


def get_running_index_runs() -> list[dict]:
    response = (
        supabase.table("document_index_runs")
        .select(INDEX_RUN_COLUMNS)
        .eq("status", "running")
        .execute()
    )
    return _rows(response)


def _slim_vectors(chunks: list[dict]) -> list[dict]:
    slim = []
    for chunk in chunks:
        vector = chunk.get("embedding")
        if isinstance(vector, list):
            chunk = {**chunk, "embedding": [round(float(v), 6) for v in vector]}
        slim.append(chunk)
    return slim


def count_document_chunks(document_id: str) -> int:
    response = (
        supabase.table("chunks")
        .select("id", count="exact")
        .eq("document_id", document_id)
        .limit(1)
        .execute()
    )
    count = getattr(response, "count", None)
    if count is not None:
        return int(count)
    return len(_rows(response))


def count_missing_embeddings(document_id: str) -> int:
    response = (
        supabase.table("chunks")
        .select("id", count="exact")
        .eq("document_id", document_id)
        .is_("embedding", None)
        .execute()
    )
    count = getattr(response, "count", None)
    if count is not None:
        return int(count)
    return len(_rows(response))


CHUNK_REPLACE_RPCS = {
    "draft": "admin_replace_chunks",
    "pending": "admin_replace_chunks_review",
    "approved": "admin_replace_chunks_published",
}


def replace_chunks_rpc(status: str | None) -> str:
    name = CHUNK_REPLACE_RPCS.get(str(status or ""))
    if name is None:
        raise ValueError("not_a_draft")
    return name


def replace_document_chunks(document_id: str, chunks: list[dict], status: str | None = None) -> int:
    if status is None:
        document = get_source_document(document_id)
        status = str((document or {}).get("status") or "")
    try:
        rpc_name = replace_chunks_rpc(status)
    except ValueError:
        raise ValueError("not_a_draft")
    response = supabase_long.rpc(
        rpc_name,
        {"p_document_id": document_id, "p_chunks": _slim_vectors(chunks)},
    ).execute()
    data = getattr(response, "data", None)
    if isinstance(data, (int, float)):
        return int(data)
    if isinstance(data, str) and data.isdigit():
        return int(data)
    return 0


def replace_index_integrity_checks(
    document_id: str,
    run_id: str,
    checks: list[dict],
) -> None:
    supabase.table("index_integrity_checks").delete().eq("run_id", run_id).execute()
    rows = [
        {
            "document_id": document_id,
            "run_id": run_id,
            "check_key": str(item.get("key") or ""),
            "ok": bool(item.get("ok")),
            "detail": dict(item.get("detail") or {}),
        }
        for item in checks
        if item.get("key")
    ]
    if rows:
        supabase.table("index_integrity_checks").insert(rows).execute()


def get_index_integrity_checks(document_id: str, run_id: str | None = None) -> list[dict]:
    query = supabase.table("index_integrity_checks").select(
        "id, document_id, run_id, check_key, ok, detail, created_at"
    ).eq("document_id", document_id)
    if run_id:
        query = query.eq("run_id", run_id)
    response = query.order("created_at", desc=True).limit(50).execute()
    return _rows(response)


# ---------------------------------------------------------------------------
# Review workflow
# ---------------------------------------------------------------------------

REVIEW_DOCUMENT_COLUMNS = SOURCE_DOCUMENT_COLUMNS 

REVIEW_COLUMNS = (
    "id, document_id, action, submission_no, actor_id, actor_name, note, "
    "fingerprint, created_at"
)


def get_admin_document_fields(document_id: str) -> list[dict]:
    response = (
        supabase.table("document_fields")
        .select("id, document_id, service_id, field_key, value, evidence_chunk_id")
        .eq("document_id", document_id)
        .execute()
    )
    return _rows(response)


def get_document_reviews(document_id: str, limit: int = 20) -> list[dict]:
    response = (
        supabase.table("document_reviews")
        .select(REVIEW_COLUMNS)
        .eq("document_id", document_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return _rows(response)


def get_latest_submission(document_id: str) -> dict | None:
    response = (
        supabase.table("document_reviews")
        .select(REVIEW_COLUMNS)
        .eq("document_id", document_id)
        .eq("action", "submitted")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def submit_document_for_review(
    document_id: str,
    admin_id: str | None,
    admin_name: str,
    note: str | None,
    fingerprint: str,
    expected_updated_at,
    index_run_id: str | None = None,
) -> dict:
    response = supabase.rpc(
        "admin_submit_for_review",
        {
            "p_document_id": document_id,
            "p_admin_id": admin_id,
            "p_admin_name": admin_name,
            "p_note": note,
            "p_fingerprint": fingerprint,
            "p_expected_updated_at": expected_updated_at,
            "p_index_run_id": index_run_id,
        },
    ).execute()
    return _rpc_object(response)


def invalidate_submission_for_reindex(
    document_id: str,
    admin_id: str | None,
    admin_name: str,
    note: str | None = None,
) -> dict:
    response = supabase.rpc(
        "admin_invalidate_submission_for_reindex",
        {
            "p_document_id": document_id,
            "p_admin_id": admin_id,
            "p_admin_name": admin_name,
            "p_note": note,
        },
    ).execute()
    return _rpc_object(response)


def decide_document_review(
    document_id: str,
    action: str,
    admin_id: str | None,
    admin_name: str,
    note: str | None,
    expected_updated_at,
    fields: list[dict] | None,
) -> dict:
    response = supabase.rpc(
        "admin_review_decide",
        {
            "p_document_id": document_id,
            "p_action": action,
            "p_admin_id": admin_id,
            "p_admin_name": admin_name,
            "p_note": note,
            "p_expected_updated_at": expected_updated_at,
            "p_fields": fields or [],
        },
    ).execute()
    return _rpc_object(response)


def list_pending_review_documents() -> list[dict]:
    response = (
        supabase.table("documents")
        .select(REVIEW_DOCUMENT_COLUMNS)
        .eq("status", "pending")
        .order("updated_at", desc=True)
        .execute()
    )
    return _rows(response)


def get_review_document(document_id: str) -> dict | None:
    response = (
        supabase.table("documents")
        .select(REVIEW_DOCUMENT_COLUMNS)
        .eq("id", document_id)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def get_submissions_for_documents(document_ids: list[str]) -> list[dict]:
    if not document_ids:
        return []
    response = (
        supabase.table("document_reviews")
        .select(REVIEW_COLUMNS)
        .in_("document_id", document_ids)
        .eq("action", "submitted")
        .order("created_at", desc=True)
        .execute()
    )
    return _rows(response)


# ---------------------------------------------------------------------------
# Publication helper (development script)
# ---------------------------------------------------------------------------


def get_publish_candidate(document_id: str) -> dict | None:
    response = (
        supabase.table("documents")
        .select("id, title, service_id, doc_category, status, published_at, updated_at")
        .eq("id", document_id)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def find_published_sibling(service_id: str | None, doc_category: str | None, exclude_id: str) -> list[dict]:
    if not service_id or not doc_category:
        return []
    response = (
        supabase.table("documents")
        .select("id, title, service_id, doc_category, status, published_at")
        .eq("service_id", service_id)
        .eq("doc_category", doc_category)
        .neq("id", exclude_id)
        .neq("status", "archived")
        .execute()
    )
    return [row for row in _rows(response) if row.get("published_at")]


REPOSITORY_VERSION_COLUMNS = (
    "id, major, minor, label, status, published_at, published_by_name, "
    "passages_count, sources_count, new_passages, retired_passages, summary, is_demo"
)
REPOSITORY_PLAN_DOCUMENT_COLUMNS = (
    "id, title, service_id, doc_category, replaces_document_id, wizard_step, "
    "validity_until, effective_date, source_url, office_code, service_fields, "
    "field_status, updated_at, status, published_at"
)
REPOSITORY_CHUNK_COLUMNS = (
    "id, document_id, content, section, page_number, position, content_sha256"
)


def get_live_repository_version() -> dict | None:
    response = (
        supabase.table("repository_versions")
        .select(REPOSITORY_VERSION_COLUMNS)
        .eq("status", "live")
        .limit(1)
        .execute()
    )
    return _first_row(response)


def get_repository_versions(limit: int, offset: int) -> tuple[list[dict], int]:
    count_response = (
        supabase.table("repository_versions").select("id", count="exact").execute()
    )
    total = int(getattr(count_response, "count", 0) or 0)
    response = (
        supabase.table("repository_versions")
        .select(REPOSITORY_VERSION_COLUMNS)
        .order("published_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )
    return _rows(response), total


def get_repository_version(version_id: str) -> dict | None:
    version = _first_row(
        supabase.table("repository_versions")
        .select(REPOSITORY_VERSION_COLUMNS)
        .eq("id", version_id)
        .limit(1)
        .execute()
    )
    if version is None:
        return None
    item_rows = _rows(
        supabase.table("repository_version_items")
        .select("document_id, document_title, action, passages, replaced_document_id")
        .eq("version_id", version_id)
        .order("created_at", desc=False)
        .execute()
    )
    document_ids = [str(row["document_id"]) for row in item_rows if row.get("document_id")]
    categories: dict[str, str] = {}
    if document_ids:
        documents = _rows(
            supabase.table("documents").select("id, doc_category").in_("id", document_ids).execute()
        )
        categories = {
            str(row["id"]): str(row.get("doc_category") or "") or None
            for row in documents
        }
    items = [
        {
            "title": str(row.get("document_title") or ""),
            "display_title": display_title(row.get("document_title")),
            "action": str(row.get("action") or ""),
            "passages": int(row.get("passages") or 0),
            "doc_category": categories.get(str(row.get("document_id") or "")),
        }
        for row in item_rows
    ]
    return {
        "id": str(version["id"]),
        "label": str(version.get("label") or ""),
        "status": str(version.get("status") or ""),
        "published_at": version.get("published_at"),
        "published_by_name": str(version.get("published_by_name") or "") or None,
        "passages": int(version.get("passages_count") or 0),
        "sources": int(version.get("sources_count") or 0),
        "new_passages": int(version.get("new_passages") or 0),
        "retired_passages": int(version.get("retired_passages") or 0),
        "summary": str(version.get("summary") or "") or None,
        "items": items,
    }


def get_repository_version_by_request_id(request_id: str) -> dict | None:
    row = _first_row(
        supabase.table("repository_versions")
        .select("id")
        .eq("request_id", request_id)
        .limit(1)
        .execute()
    )
    if row is None:
        return None
    return get_repository_version(str(row["id"]))


def get_repository_counts(today) -> dict:
    data = _rpc_object(supabase.rpc("admin_repository_counts", {"p_today": str(today)}).execute())
    return {
        "sources": int(data.get("sources") or 0),
        "passages": int(data.get("passages") or 0),
    }


def get_repository_health(today) -> dict:
    data = _rpc_object(supabase.rpc("admin_repository_health", {"p_today": str(today)}).execute())
    keys = (
        "published_without_passages",
        "unembedded",
        "wrong_dimension",
        "duplicate_published",
        "expired_published",
    )
    return {key: int(data.get(key) or 0) for key in keys}


def get_repository_plan_documents() -> tuple[list[dict], list[dict]]:
    rows = _rows(
        supabase.table("documents")
        .select(REPOSITORY_PLAN_DOCUMENT_COLUMNS)
        .in_("status", ["approved"])
        .execute()
    )
    candidates = [dict(row) for row in rows if not row.get("published_at")]
    published = [dict(row) for row in rows if row.get("published_at")]
    return candidates, published


def get_repository_chunks(document_ids: list[str]) -> tuple[dict[str, list[dict]], set[str]]:
    if not document_ids:
        return {}, set()
    chunks: dict[str, list[dict]] = {document_id: [] for document_id in document_ids}
    response = (
        supabase.table("chunks")
        .select(REPOSITORY_CHUNK_COLUMNS)
        .in_("document_id", document_ids)
        .execute()
    )
    for row in _rows(response):
        chunks.setdefault(str(row.get("document_id") or ""), []).append(dict(row))
    missing_response = (
        supabase.table("chunks")
        .select("document_id")
        .in_("document_id", document_ids)
        .is_("embedding", None)
        .execute()
    )
    missing = {str(row.get("document_id") or "") for row in _rows(missing_response)}
    return chunks, missing


def get_repository_index_runs(document_ids: list[str]) -> dict[str, dict]:
    if not document_ids:
        return {}
    runs = _rows(
        supabase.table("document_index_runs")
        .select(INDEX_RUN_COLUMNS)
        .in_("document_id", document_ids)
        .execute()
    )
    latest: dict[str, dict] = {}
    for row in sorted(runs, key=lambda item: str(item.get("started_at") or ""), reverse=True):
        document_id = str(row.get("document_id") or "")
        if document_id and document_id not in latest:
            latest[document_id] = dict(row)
    return latest


def call_admin_publish_repository(params: dict) -> dict:
    response = supabase.rpc("admin_publish_repository", params).execute()
    return _rpc_object(response)


def get_document_publication(document_id: str) -> dict | None:
    item_rows = _rows(
        supabase.table("repository_version_items")
        .select("version_id, action")
        .eq("document_id", document_id)
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    if not item_rows:
        return None
    item = next(
        (row for row in item_rows if str(row.get("action") or "") in {"added", "replaced"}),
        item_rows[0],
    )
    version_id = str(item.get("version_id") or "")
    if not version_id:
        return None
    version = _first_row(
        supabase.table("repository_versions")
        .select("label, published_at")
        .eq("id", version_id)
        .limit(1)
        .execute()
    )
    if version is None:
        return None
    return {
        "published_at": version.get("published_at"),
        "version_label": str(version.get("label") or ""),
    }


def repository_has_sample_data() -> bool:
    checks = (
        ("repository_versions", "is_demo"),
        ("documents", "is_sample"),
        ("query_logs", "is_demo"),
        ("admin_audit_log", "is_demo"),
    )
    for table, column in checks:
        try:
            response = supabase.table(table).select("id").eq(column, True).limit(1).execute()
        except Exception:
            logger.warning("Sample-data lookup failed for %s", table)
            continue
        if _rows(response):
            return True
    return False
