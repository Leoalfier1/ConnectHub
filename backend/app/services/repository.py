import copy
import logging
import threading
import time
from datetime import date, datetime, timezone
from typing import Callable, TypeVar

import httpx

from app.db import supabase

logger = logging.getLogger(__name__)

SERVICE_COLUMNS = (
    "id, name, description, office, name_i18n, keywords, exclude_keywords, "
    "required_fields, portal_name, portal_url, portal_display_url, portal_description_i18n, "
    "referral_office_name, referral_guidance_i18n, referral_location, "
    "referral_directory_url, referral_contact_url"
)
DOCUMENT_COLUMNS = (
    "id, service_id, title, doc_type, office, status, is_sample, "
    "document_date, effective_date, validity_until, description, published_at"
)
CHUNK_COLUMNS = "id, document_id, section, content, position"
FIELD_COLUMNS = "id, document_id, service_id, field_key, value, evidence_chunk_id"
SERVICE_KEYWORDS_CACHE_SECONDS = 60
SOURCE_PREVIEW_CACHE_SECONDS = 60
SERVICE_DOCUMENTS_CACHE_SECONDS = 60
SERVICE_FIELDS_CACHE_SECONDS = 60
_service_keywords_cache: tuple[float, tuple[str, ...]] | None = None
_source_preview_cache: dict[tuple[str, str], tuple[float, dict]] = {}
_service_documents_cache: dict[str, tuple[float, list[dict]]] = {}
_service_fields_cache: dict[str, tuple[float, dict[str, list[dict]]]] = {}

_T = TypeVar("_T")
_RETRY_DELAYS = (0.3, 0.9)
_retry_lock = threading.Lock()
_retry_count = 0
_retry_delay_ms = 0.0
_RETRYABLE_EXCEPTIONS = (
    httpx.WriteError,
    httpx.ReadError,
    httpx.ConnectError,
    httpx.RemoteProtocolError,
    httpx.TimeoutException,
)


class RepositoryReadError(Exception):
    def __init__(self, operation: str, cause_type: str) -> None:
        super().__init__(operation)
        self.operation = operation
        self.cause_type = cause_type


def reset_retry_stats() -> None:
    global _retry_count, _retry_delay_ms
    with _retry_lock:
        _retry_count = 0
        _retry_delay_ms = 0.0


def retry_stats() -> tuple[int, float]:
    with _retry_lock:
        return _retry_count, _retry_delay_ms


def _execute_read(operation: str, build: Callable[[], object]) -> object:
    global _retry_count, _retry_delay_ms
    for attempt in range(len(_RETRY_DELAYS) + 1):
        try:
            return build().execute()
        except _RETRYABLE_EXCEPTIONS as exc:
            if attempt < len(_RETRY_DELAYS):
                with _retry_lock:
                    _retry_count += 1
                    _retry_delay_ms += _RETRY_DELAYS[attempt] * 1000
                time.sleep(_RETRY_DELAYS[attempt])
                continue
            logger.warning("%s failed: %s", operation, type(exc).__name__)
            raise RepositoryReadError(operation, type(exc).__name__) from None
        except Exception as exc:
            logger.warning("%s failed: %s", operation, type(exc).__name__)
            raise RepositoryReadError(operation, type(exc).__name__) from None
    raise RepositoryReadError(operation, "unknown")


def _date_string(value: object) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    return text[:10] if len(text) >= 10 else text


def _is_current(document: dict) -> bool:
    valid_until = document.get("validity_until")
    if not valid_until:
        return True
    value = _date_string(valid_until)
    if not value:
        return True
    try:
        return date.fromisoformat(value) >= datetime.now(timezone.utc).date()
    except ValueError:
        return True


def _has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def get_services() -> list[dict]:
    try:
        response = _execute_read(
            "service lookup",
            lambda: supabase.table("services").select(SERVICE_COLUMNS),
        )
        return list(response.data or [])
    except RepositoryReadError:
        return []


def _copy_rows(rows: object) -> list[dict]:
    return [copy.deepcopy(row) for row in (rows or []) if isinstance(row, dict)]


def clear_service_evidence_cache(service_id: str | None = None) -> None:
    if service_id is None:
        _service_documents_cache.clear()
        _service_fields_cache.clear()
        return
    key = str(service_id)
    _service_documents_cache.pop(key, None)
    _service_fields_cache.pop(key, None)


def clear_document_preview_cache(document_id: str) -> None:
    key = str(document_id)
    for preview_key in [item for item in _source_preview_cache if item[0] == key]:
        _source_preview_cache.pop(preview_key, None)


def clear_repository_caches() -> None:
    global _service_keywords_cache
    _service_keywords_cache = None
    _source_preview_cache.clear()
    clear_service_evidence_cache()


def get_service_keywords_cached() -> list[str]:
    global _service_keywords_cache
    now = time.monotonic()
    if _service_keywords_cache is not None:
        cached_at, keywords = _service_keywords_cache
        if now - cached_at < SERVICE_KEYWORDS_CACHE_SECONDS:
            return list(keywords)

    keywords: list[str] = []
    try:
        for service in get_services():
            values = service.get("keywords")
            if isinstance(values, list):
                keywords.extend(str(value) for value in values if str(value).strip())
            elif isinstance(values, str) and values.strip():
                keywords.append(values.strip())
            names = service.get("name_i18n")
            if isinstance(names, dict):
                keywords.extend(str(value) for value in names.values() if str(value).strip())
            name = service.get("name")
            if isinstance(name, str) and name.strip():
                keywords.append(name.strip())
    except Exception:
        logger.exception("Service keyword lookup failed")

    unique = tuple(dict.fromkeys(keywords))
    _service_keywords_cache = (now, unique)
    return list(unique)


def get_service_by_id(service_id: str) -> dict | None:
    try:
        response = _execute_read(
            "service lookup",
            lambda: supabase.table("services")
            .select(SERVICE_COLUMNS)
            .eq("id", service_id)
            .limit(1),
        )
        rows = response.data or []
        return rows[0] if rows else None
    except RepositoryReadError:
        return None


def _load_documents_for_service(service_id: str) -> list[dict]:
    try:
        response = _execute_read(
            "document lookup",
            lambda: supabase.table("documents")
            .select(DOCUMENT_COLUMNS)
            .eq("service_id", service_id),
        )
        return _copy_rows(response.data)
    except RepositoryReadError:
        return []


def get_documents_for_service(service_id: str) -> list[dict]:
    key = str(service_id)
    now = time.monotonic()
    cached = _service_documents_cache.get(key)
    if cached is not None and now - cached[0] < SERVICE_DOCUMENTS_CACHE_SECONDS:
        return _copy_rows(cached[1])
    documents = _load_documents_for_service(key)
    _service_documents_cache[key] = (now, documents)
    return _copy_rows(documents)


def _is_published(document: dict) -> bool:
    return document.get("published_at") is not None


def is_public_document(document: dict) -> bool:
    return (
        document.get("status") == "approved"
        and _is_published(document)
        and _is_current(document)
    )


def get_approved_documents_for_service(service_id: str) -> list[dict]:
    documents = get_documents_for_service(service_id)
    return [copy.deepcopy(document) for document in documents if is_public_document(document)]


def _group_rows_by_document(rows: object) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in _copy_rows(rows):
        document_id = str(row.get("document_id") or "")
        if document_id:
            grouped.setdefault(document_id, []).append(row)
    return grouped


def get_document_fields(document_id: str) -> list[dict]:
    try:
        response = _execute_read(
            "field lookup",
            lambda: supabase.table("document_fields")
            .select(FIELD_COLUMNS)
            .eq("document_id", document_id),
        )
        return _copy_rows(response.data)
    except RepositoryReadError:
        return []


def _load_service_fields(service_id: str) -> dict[str, list[dict]]:
    try:
        response = _execute_read(
            "field lookup",
            lambda: supabase.table("document_fields")
            .select(FIELD_COLUMNS)
            .eq("service_id", service_id),
        )
        return _group_rows_by_document(response.data)
    except RepositoryReadError:
        return {}


def get_document_fields_for_documents(
    document_ids: object,
    service_id: str | None = None,
) -> dict[str, list[dict]]:
    ids = [str(document_id) for document_id in (document_ids or []) if str(document_id).strip()]
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}

    grouped: dict[str, list[dict]] = {}
    if service_id:
        key = str(service_id)
        now = time.monotonic()
        cached = _service_fields_cache.get(key)
        if cached is not None and now - cached[0] < SERVICE_FIELDS_CACHE_SECONDS:
            grouped = cached[1]
        else:
            grouped = _load_service_fields(key)
            _service_fields_cache[key] = (now, grouped)
    else:
        try:
            response = _execute_read(
                "field lookup",
                lambda: supabase.table("document_fields")
                .select(FIELD_COLUMNS)
                .in_("document_id", ids),
            )
            grouped = _group_rows_by_document(response.data)
        except RepositoryReadError:
            grouped = {}

    return {document_id: _copy_rows(grouped.get(document_id) or []) for document_id in ids}


def get_chunks_for_document(document_id: str) -> list[dict]:
    return get_chunks_for_documents([document_id]).get(str(document_id), [])


def get_chunks_for_documents(document_ids: object) -> dict[str, list[dict]]:
    ids = [str(document_id) for document_id in (document_ids or []) if str(document_id).strip()]
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}
    try:
        response = _execute_read(
            "chunk lookup",
            lambda: supabase.table("chunks")
            .select(CHUNK_COLUMNS)
            .in_("document_id", ids)
            .order("position", desc=False),
        )
        return _group_rows_by_document(response.data)
    except RepositoryReadError:
        return {document_id: [] for document_id in ids}


def search_field_chunks(
    service_id: str,
    query_vector: list[float],
    top_k: int,
    today: date | None = None,
) -> list[dict]:
    if not service_id or not query_vector:
        return []
    response = _execute_read(
        "field chunk search",
        lambda: supabase.rpc(
            "match_field_chunks",
            {
                "query_embedding": list(query_vector),
                "match_count": max(1, int(top_k)),
                "filter_service": str(service_id),
                "p_today": _date_string(today or datetime.now(timezone.utc).date()),
            },
        ),
    )
    return list(response.data or [])


def count_approved_chunks(service_id: str) -> int:
    document_ids = [str(document["id"]) for document in get_approved_documents_for_service(service_id)]
    chunks = get_chunks_for_documents(document_ids)
    return sum(len(rows) for rows in chunks.values())


def count_embedded_chunks_for_service(service_id: str) -> int | None:
    document_ids = [
        str(document["id"])
        for document in get_approved_documents_for_service(service_id)
        if document.get("id")
    ]
    if not document_ids:
        return 0
    try:
        response = _execute_read(
            "embedded chunk lookup",
            lambda: supabase.table("chunks")
            .select("id")
            .in_("document_id", document_ids)
            .not_.is_("embedding", None),
        )
    except RepositoryReadError:
        return None
    return len(response.data or [])


def get_document_by_id(document_id: str) -> dict | None:
    try:
        response = _execute_read(
            "document lookup",
            lambda: supabase.table("documents")
            .select(DOCUMENT_COLUMNS)
            .eq("id", document_id)
            .limit(1),
        )
        rows = response.data or []
        return rows[0] if rows else None
    except RepositoryReadError:
        return None


def _localized_mapping(mapping: object, lang: str) -> tuple[object | None, bool]:
    if not isinstance(mapping, dict):
        return None, False
    for key in (lang, "*", "en"):
        if key in mapping and _has_value(mapping[key]):
            return mapping[key], key == "en" and lang != "en"
    return None, False


def _localized_field(value: object, lang: str) -> tuple[object | None, bool]:
    if isinstance(value, dict) and any(key in value for key in (lang, "*", "en")):
        return _localized_mapping(value, lang)
    return value, False


def _preview_requirements(value: object) -> list[str] | None:
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        return None
    result = [text for item in items if (text := _text(item))]
    return result or None


def _preview_fees(value: object) -> dict | None:
    if isinstance(value, dict):
        amount = _text(value.get("amount"))
        if not amount:
            return None
        note = value.get("note")
        return {"amount": amount, "note": note if isinstance(note, str) else ""}
    amount = _text(value)
    if not amount:
        return None
    return {"amount": amount, "note": ""}


def _preview_office(document: dict, value: object) -> dict | None:
    name = None
    location = None
    if isinstance(value, dict):
        name = _text(value.get("name"))
        location = _text(value.get("location"))
    else:
        name = _text(value)
    if not name:
        name = _text(document.get("office"))
    if not name:
        return None
    return {"name": name, "location": location}


def _preview_service_title(service: dict | None, lang: str) -> tuple[str | None, bool]:
    if service is None:
        return None, False
    value, fallback = _localized_mapping(service.get("name_i18n"), lang)
    title = _text(value)
    if not title:
        title = _text(service.get("name"))
    return title, fallback


def get_document_preview(document_id: str, lang: str) -> dict | None:
    document_id = str(document_id)
    lang = str(lang)
    key = (document_id, lang)
    now = time.monotonic()
    cached = _source_preview_cache.get(key)
    if cached and now - cached[0] < SOURCE_PREVIEW_CACHE_SECONDS:
        return copy.deepcopy(cached[1])

    document = get_document_by_id(document_id)
    if document is None or not is_public_document(document):
        return None

    fields: dict[str, object] = {}
    for row in get_document_fields(document_id):
        field_key = str(row.get("field_key") or "")
        if field_key and field_key not in fields:
            fields[field_key] = row.get("value")

    service = None
    if document.get("service_id"):
        service = get_service_by_id(str(document["service_id"]))

    service_title, fallback = _preview_service_title(service, lang)

    office_value, used_fallback = _localized_field(fields.get("office"), lang)
    fallback = fallback or used_fallback
    office = _preview_office(document, office_value)

    requirements_value, used_fallback = _localized_field(fields.get("requirements"), lang)
    fallback = fallback or used_fallback
    requirements = _preview_requirements(requirements_value)

    fees_value, used_fallback = _localized_field(fields.get("fees"), lang)
    fallback = fallback or used_fallback
    fees = _preview_fees(fees_value)

    processing_value, used_fallback = _localized_field(fields.get("processing_time"), lang)
    fallback = fallback or used_fallback
    processing_time = _text(processing_value)

    conditions_value, used_fallback = _localized_field(fields.get("conditions"), lang)
    fallback = fallback or used_fallback
    conditions = _text(conditions_value)

    preview = {
        "id": str(document["id"]),
        "title": _text(document.get("title")) or "",
        "is_sample": bool(document.get("is_sample", False)),
        "language": lang,
        "language_fallback": fallback,
        "office": office,
        "service_title": service_title,
        "requirements": requirements,
        "fees": fees,
        "processing_time": processing_time,
        "conditions": conditions,
        "issue_date": _date_string(document.get("document_date") or document.get("effective_date")),
        "valid_until": _date_string(document.get("validity_until")),
    }
    _source_preview_cache[key] = (now, copy.deepcopy(preview))
    return preview
