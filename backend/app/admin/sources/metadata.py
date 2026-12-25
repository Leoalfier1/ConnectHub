from __future__ import annotations

import logging
from typing import Any

from app.admin import repository_admin
from app.admin.sources import config as source_config
from app.admin.sources.clean_text import build_clean_text
from app.admin.sources.field_extract import (
    ABSENT_FIELD_ALIASES,
    ADMIN_SET,
    FIELDS,
    FIELD_TO_METADATA,
    display_value,
    field_suggestion_api,
    is_placeholder,
    suggestion_rows,
    suggested_values,
)
from app.admin.sources.field_extract import extract_fields

logger = logging.getLogger(__name__)


def extraction_revision(extraction: dict | None) -> int:
    try:
        return max(1, int((extraction or {}).get("revision") or 1))
    except (TypeError, ValueError):
        return 1


def normalise_absent(confirm_absent: dict | None) -> set[str]:
    fields: set[str] = set()
    for raw_key, raw_value in (confirm_absent or {}).items():
        if not raw_value:
            continue
        key = str(raw_key or "").strip()
        if not key:
            continue
        mapped = ABSENT_FIELD_ALIASES.get(key, key)
        fields.add(mapped)
    return fields


def is_absent(field_status: dict | None, field: str) -> bool:
    return str((field_status or {}).get(field) or "") == "admin_confirmed_absent"


def build_clean(extraction: dict | None) -> dict:
    extraction = extraction or {}
    quality = extraction.get("quality") or {}
    page_furniture = (
        quality.get("page_furniture")
        or extraction.get("page_furniture")
        or []
    )
    dehyphenate = bool(quality.get("dehyphenated") or quality.get("dehyphenate"))
    return build_clean_text(
        list(extraction.get("blocks") or []),
        page_furniture,
        dehyphenate=dehyphenate,
    )


def _admin_value(saved: dict, field: str) -> object:
    legacy = FIELD_TO_METADATA.get(field, field)
    value = saved.get(legacy)
    if field == "service":
        value = saved.get("service_id") or saved.get("service_name_text")
    elif field == "issuing_office":
        value = saved.get("office_code") or saved.get("office_name_text")
    elif field == "source_link":
        value = saved.get("source_url")
    return None if is_placeholder(value) else value


def _apply_admin_fields(fields: dict, saved: dict, field_status: dict) -> None:
    for field, status in (field_status or {}).items():
        if field not in FIELD_TO_METADATA:
            continue
        if status == "admin_confirmed_absent":
            fields[field] = {
                "value": None,
                "status": "not_found",
                "method": "rule",
                "confidence": 0.0,
                "sources": [],
                "alternatives": [],
                "preserved": True,
            }
        elif status == "admin_set":
            value = _admin_value(saved, field)
            if value is None:
                continue
            current = fields.get(field) or {}
            fields[field] = {
                "value": value,
                "status": "found",
                "method": str(current.get("method") or "rule"),
                "confidence": 1.0,
                "sources": list(current.get("sources") or []),
                "alternatives": [],
                "preserved": True,
            }


def compute(
    document: dict,
    extraction: dict | None,
    lookups: dict | None = None,
    *,
    force: bool = False,
    persist: bool = True,
) -> dict:
    revision = extraction_revision(extraction)
    document_id = str(document.get("id") or "")
    field_status = dict(document.get("field_status") or {})
    saved = document.get("service_fields") or {}
    if not isinstance(saved, dict):
        saved = {}

    clean = build_clean(extraction)
    skip = {field for field, status in field_status.items() if status in ADMIN_SET}
    result = extract_fields(
        clean,
        lookups if lookups is not None else repository_admin.get_source_lookups(),
        doc_type=str(document.get("doc_type") or ""),
        source_url=str(document.get("source_url") or ""),
        skip_fields=skip,
    )
    fields = dict(result.get("fields") or {})
    _apply_admin_fields(fields, saved, field_status)

    computation = {
        "document_id": document_id,
        "extraction_revision": revision,
        "clean": clean,
        "fields": fields,
        "field_suggestions": field_suggestion_api(fields, field_status),
        "suggested_values": suggested_values(fields, field_status),
        "field_status": field_status,
        "llm": result.get("llm") or {},
        "clean_text_available": bool(clean.get("text")),
        "prefilled": any(
            entry.get("status") == "found" and not is_placeholder(entry.get("value"))
            for entry in fields.values()
        ),
    }
    if persist:
        store(document_id, revision, computation)
    return computation


def store(document_id: str, revision: int, computation: dict) -> None:
    if not document_id:
        return
    clean = computation.get("clean") or {}
    try:
        repository_admin.upsert_document_clean_text(
            {
                "document_id": document_id,
                "extraction_revision": revision,
                "text": str(clean.get("text") or ""),
                "blocks": list(clean.get("blocks") or []),
                "normalisation_report": dict(clean.get("normalisation_report") or {}),
                "text_sha256": str(clean.get("text_sha256") or ""),
            }
        )
    except Exception:
        logger.info("clean_text_store_skipped", exc_info=False)
    try:
        repository_admin.replace_document_field_suggestions(
            document_id,
            revision,
            suggestion_rows(document_id, revision, computation.get("fields") or {}),
        )
    except Exception:
        logger.info("field_suggestion_store_skipped", exc_info=False)
    try:
        repository_admin.update_source_document(
            document_id,
            {"metadata_prefilled_at": source_config.app_now().isoformat()},
        )
    except Exception:
        logger.info("metadata_prefilled_marker_skipped", exc_info=False)


def stored_clean(document_id: str, revision: int) -> dict | None:
    try:
        row = repository_admin.get_document_clean_text(document_id)
    except Exception:
        return None
    if not row or int(row.get("extraction_revision") or 0) != int(revision):
        return None
    return row


def stored_suggestions(document_id: str, revision: int) -> list[dict]:
    try:
        rows = repository_admin.list_document_field_suggestions(document_id)
    except Exception:
        return []
    return [
        row
        for row in rows
        if int(row.get("extraction_revision") or 0) == int(revision)
    ]


def suggestions_stale(document: dict, extraction: dict | None) -> bool:
    document_id = str(document.get("id") or "")
    if not document_id:
        return False
    revision = extraction_revision(extraction)
    try:
        rows = repository_admin.list_document_field_suggestions(document_id)
    except Exception:
        return False
    if not rows:
        return False
    revisions = []
    for row in rows:
        try:
            revisions.append(int(row.get("extraction_revision") or 0))
        except (TypeError, ValueError):
            continue
    if not revisions:
        return False
    return max(revisions) < revision


def clean_text_payload(computation: dict) -> dict:
    clean = computation.get("clean") or {}
    return {
        "text": str(clean.get("text") or ""),
        "blocks": list(clean.get("blocks") or []),
        "text_sha256": str(clean.get("text_sha256") or ""),
        "normalisation_report": dict(clean.get("normalisation_report") or {}),
    }


def suggestion_payload(computation: dict) -> dict:
    return dict(computation.get("field_suggestions") or {})


def all_fields() -> tuple[str, ...]:
    return FIELDS


def ensure(document: dict, extraction: dict | None) -> dict:
    return compute(document, extraction, persist=True)

def ensure_clean_text(document_id: str, extraction: dict | None) -> dict:
    clean = build_clean(extraction)
    repository_admin.upsert_document_clean_text(
        {
            "document_id": document_id,
            "extraction_revision": extraction_revision(extraction),
            "text": str(clean.get("text") or ""),
            "blocks": list(clean.get("blocks") or []),
            "normalisation_report": dict(clean.get("normalisation_report") or {}),
            "text_sha256": str(clean.get("text_sha256") or ""),
        }
    )
    return clean


def record_by_field(rows: list[dict]) -> dict[str, dict]:
    return {str(row.get("field_key") or ""): row for row in rows}


def stored_suggestion_api(
    rows: list[dict],
    field_status: dict | None = None,
) -> dict[str, dict]:
    field_status = field_status or {}
    by_field = record_by_field(rows)
    result: dict[str, dict] = {}
    for field in FIELDS:
        row = by_field.get(field)
        if not row:
            continue
        status = str(row.get("status") or "not_found")
        if field_status.get(field) == "admin_confirmed_absent":
            status = "not_found"
        value = row.get("value")
        if status == "not_found" or is_placeholder(value):
            value = None
        result[field] = {
            "field": field,
            "value": value,
            "status": status,
            "display": display_value(value),
            "confidence": round(float(row.get("confidence") or 0.0), 3),
            "method": str(row.get("method") or "rule"),
            "sources": list(row.get("source") or []),
            "alternatives": list(row.get("alternatives") or []),
            "admin_set": field_status.get(field) == "admin_set",
            "confirmed_absent": field_status.get(field) == "admin_confirmed_absent",
        }
    return result


def value_from_suggestion(entry: Any) -> object:
    if isinstance(entry, dict):
        return entry.get("value")
    return None
