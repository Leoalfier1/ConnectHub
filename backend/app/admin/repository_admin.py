import logging
import os

from supabase import create_client

from app.admin.repository.plan import display_title
from app.db import supabase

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
    "description, wizard_step, published_at, created_by, created_at, updated_at"
)


def _rows(response) -> list[dict]:
    return [dict(row) for row in (getattr(response, "data", None) or [])]


def _first_row(response) -> dict | None:
    rows = _rows(response)
    return rows[0] if rows else None


def get_dashboard_stats(days: int = 30) -> dict:
    response = supabase.rpc("admin_dashboard_stats", {"p_days": days}).execute()
    row = _rpc_object(response)
    return {
        "total_documents": int(row.get("total_documents") or 0),
        "services_with_documents": int(row.get("services_with_documents") or 0),
        "pending": int(row.get("pending") or 0),
        "approved": int(row.get("approved") or 0),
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
    return _rows(response)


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
    }


def get_admin_document_record(document_id: str) -> dict | None:
    response = (
        supabase.table("documents")
        .select(DOCUMENT_DETAIL_COLUMNS)
        .eq("id", document_id)
        .limit(1)
        .execute()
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
    source_url = str(document.get("source_url") or "")
    if not source_url.lower().startswith(("http://", "https://")):
        source_url = ""
    return {
        "id": str(document["id"]),
        "title": str(document.get("title") or ""),
        "doc_type": str(document.get("doc_type") or "pdf"),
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
    response = (
        supabase.table("documents")
        .update(fields)
        .eq("id", document_id)
        .select(DOCUMENT_DETAIL_COLUMNS)
        .execute()
    )
    return _first_row(response)


def set_admin_document_status(document_id: str, status: str) -> dict | None:
    response = (
        supabase.table("documents")
        .update({"status": status})
        .eq("id", document_id)
        .select(DOCUMENT_DETAIL_COLUMNS)
        .execute()
    )
    return _first_row(response)


SOURCE_DOCUMENT_COLUMNS = (
    "id, title, doc_type, source_url, file_path, service_id, office, office_code, "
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
        },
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


def insert_source_draft(record: dict) -> dict | None:
    response = (
        supabase.table("documents")
        .insert(record)
        .select(SOURCE_DOCUMENT_COLUMNS)
        .execute()
    )
    return _first_row(response)


def get_source_document(document_id: str) -> dict | None:
    response = (
        supabase.table("documents")
        .select(SOURCE_DOCUMENT_COLUMNS)
        .eq("id", document_id)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def update_source_document(document_id: str, fields: dict) -> dict | None:
    response = (
        supabase.table("documents")
        .update(fields)
        .eq("id", document_id)
        .select(SOURCE_DOCUMENT_COLUMNS)
        .execute()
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


def insert_source_extraction(record: dict) -> dict | None:
    response = supabase.table("document_extractions").insert(record).execute()
    return _first_row(response)


def get_source_extraction(document_id: str) -> dict | None:
    response = (
        supabase.table("document_extractions")
        .select("document_id, method, page_count, char_count, blocks, warnings, truncated, extracted_at")
        .eq("document_id", document_id)
        .limit(1)
        .execute()
    )
    return _first_row(response)


def delete_source_extraction(document_id: str) -> None:
    supabase.table("document_extractions").delete().eq("document_id", document_id).execute()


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
    "heartbeat_at, finished_at"
)

CHUNK_REVIEW_COLUMNS = (
    "id, document_id, content, section, page_number, position, metadata, "
    "char_count, content_sha256"
)


def _rpc_object(response) -> dict:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return dict(data)
    if isinstance(data, list) and data:
        first = data[0]
        return dict(first) if isinstance(first, dict) else {}
    return {}


def create_index_run(record: dict) -> dict | None:
    response = (
        supabase.table("document_index_runs")
        .insert(record)
        .select(INDEX_RUN_COLUMNS)
        .execute()
    )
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


def get_document_chunks(document_id: str) -> list[dict]:
    response = (
        supabase.table("chunks")
        .select(CHUNK_REVIEW_COLUMNS)
        .eq("document_id", document_id)
        .order("position", desc=False)
        .execute()
    )
    return _rows(response)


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


def replace_document_chunks(document_id: str, chunks: list[dict]) -> int:
    response = supabase.rpc(
        "admin_replace_chunks",
        {"p_document_id": document_id, "p_chunks": chunks},
    ).execute()
    data = getattr(response, "data", None)
    if isinstance(data, (int, float)):
        return int(data)
    if isinstance(data, str) and data.isdigit():
        return int(data)
    return 0


# ---------------------------------------------------------------------------
# Review workflow
# ---------------------------------------------------------------------------

REVIEW_DOCUMENT_COLUMNS = (
    "id, title, doc_type, source_url, file_path, service_id, office, office_code, "
    "source_type, effective_date, validity_until, status, metadata, is_sample, "
    "description, wizard_step, doc_category, document_date, page_count, service_fields, "
    "replaces_document_id, published_at, created_by, created_at, updated_at"
)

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


def set_document_published_at(document_id: str, published_at: str) -> dict | None:
    response = (
        supabase.table("documents")
        .update({"published_at": published_at})
        .eq("id", document_id)
        .select("id, title, status, published_at")
        .execute()
    )
    return _first_row(response)


REPOSITORY_VERSION_COLUMNS = (
    "id, major, minor, label, status, published_at, published_by_name, "
    "passages_count, sources_count, new_passages, retired_passages, summary, is_demo"
)
REPOSITORY_PLAN_DOCUMENT_COLUMNS = (
    "id, title, service_id, doc_category, replaces_document_id, wizard_step, "
    "validity_until, effective_date, source_url, office_code, service_fields, "
    "updated_at, status, published_at"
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
