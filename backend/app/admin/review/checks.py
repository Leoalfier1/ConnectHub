from datetime import date

from app.admin.indexing.config import embedding_dim
from app.admin.review.fingerprint import evaluate_index_freshness, normalize_text
from app.admin.sources.config import app_now
from app.admin.sources.field_extract import is_placeholder

REQUIRED_TEXT_FIELDS = {
    "fees": "Fees",
    "processing_time": "Processing time",
}
REQUIRED_META_FIELDS = {
    "service_id": "Service",
    "doc_category": "Document category",
    "office_code": "Office",
    "document_date": "Issue date",
    "valid_from": "Valid from",
    "valid_until": "Valid until",
    "source_url": "Source URL",
}
FIELD_STATUS_KEYS = {
    "service_id": "service",
    "doc_category": "document_category",
    "office_code": "issuing_office",
    "source_url": "source_link",
    **{key: key for key in REQUIRED_TEXT_FIELDS},
    "requirements": "requirements",
    "conditions": "conditions",
}


def _check(code: str, status: str, message: str, field: str | None = None) -> dict:
    item = {"code": code, "status": status, "message": message}
    if field:
        item["field"] = field
    return item


def _has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        text = value.strip()
        return bool(text) and not is_placeholder(text)
    if isinstance(value, (list, tuple)):
        return any(_has_value(item) for item in value)
    if isinstance(value, dict):
        return any(_has_value(item) for item in value.values())
    return True


def _confirmed_absent(document: dict, key: str) -> bool:
    field_status = document.get("field_status") or {}
    if not isinstance(field_status, dict):
        return False
    field = FIELD_STATUS_KEYS.get(key, key)
    return str(field_status.get(field) or "") == "admin_confirmed_absent"


DOCUMENT_COLUMN_FALLBACK = {"valid_from": "effective_date", "valid_until": "validity_until"}


def _meta_value(document: dict, values: dict, key: str):
    value = values.get(key)
    if _has_value(value):
        return value
    return document.get(DOCUMENT_COLUMN_FALLBACK.get(key, key))


def _date_value(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def evaluate_submission(
    document: dict,
    chunks: list[dict],
    index_run: dict | None,
    extraction: dict | None = None,
    clean_text_sha256: str | None = None,
) -> dict:
    checks: list[dict] = []
    values = document.get("service_fields") or {}
    if not isinstance(values, dict):
        values = {}

    title = normalize_text(document.get("title"))
    if len(title) < 3:
        checks.append(_check("title_required", "error", "Enter a document title.", "title"))
    else:
        checks.append(_check("title_present", "ok", "Document title is set."))

    for key, label in REQUIRED_META_FIELDS.items():
        value = _meta_value(document, values, key)
        if key == "source_url" and not value:
            value = document.get("source_url")
        if _confirmed_absent(document, key):
            checks.append(_check(f"{key}_absent", "ok", f"{label} is not in the source document.", key))
        elif _has_value(value):
            checks.append(_check(f"{key}_present", "ok", f"{label} is set.", key))
        else:
            checks.append(_check(f"{key}_required", "error", f"Add the {label.lower()}.", key))

    for key, label in REQUIRED_TEXT_FIELDS.items():
        if _confirmed_absent(document, key):
            checks.append(_check(f"{key}_absent", "ok", f"{label} is not in the source document.", key))
        elif _has_value(values.get(key)):
            checks.append(_check(f"{key}_present", "ok", f"{label} is set.", key))
        else:
            checks.append(_check(f"{key}_required", "error", f"Add the {label.lower()}.", key))

    requirements = values.get("requirements")
    if _confirmed_absent(document, "requirements"):
        checks.append(
            _check("requirements_absent", "ok", "Requirements are not in the source document.", "requirements")
        )
    elif _has_value(requirements):
        checks.append(_check("requirements_present", "ok", "Requirements are set.", "requirements"))
    else:
        checks.append(_check("requirements_required", "error", "Add at least one requirement.", "requirements"))

    valid_until = _date_value(values.get("valid_until") or document.get("validity_until"))
    if valid_until is not None and valid_until < app_now().date():
        checks.append(
            _check(
                "validity_ended",
                "warning",
                "This document’s validity has already ended.",
                "valid_until",
            )
        )

    if document.get("is_sample"):
        checks.append(
            _check(
                "sample_source",
                "warning",
                "This is a prototype sample document. Replace it with a verified source before relying on it.",
            )
        )

    if not chunks:
        checks.append(_check("passages_missing", "error", "Index the document before submitting it for review."))
    else:
        checks.append(_check("passages_present", "ok", f"{len(chunks)} passages are ready."))

    run = index_run or {}
    freshness = evaluate_index_freshness(
        document,
        chunks,
        extraction=extraction,
        index_run=run,
        clean_text_sha256=clean_text_sha256,
    )
    fingerprint = freshness["fingerprint"]
    stale_components = list(freshness["stale_components"])
    run_status = str(run.get("status") or "")
    if not run:
        checks.append(_check("index_required", "error", "Run indexing before submitting for review."))
    elif run_status == "running":
        checks.append(_check("index_incomplete", "error", "Indexing is still running."))
    elif run_status in {"failed", "cancelled"}:
        checks.append(_check("index_failed", "error", "Indexing did not finish. Run it again."))
    elif run_status == "completed":
        if freshness["stale"]:
            detail = " Changed: " + ", ".join(stale_components) + "."
            checks.append(
                _check(
                    "index_stale",
                    "error",
                    "The document changed after indexing. Run indexing again." + detail,
                )
            )
        else:
            checks.append(_check("index_current", "ok", "The index matches the current document."))
        integrity = run.get("integrity") if isinstance(run.get("integrity"), dict) else {}
        if integrity and not integrity.get("ok", True):
            failed = ", ".join(integrity.get("failed") or [])
            checks.append(
                _check(
                    "index_integrity",
                    "error",
                    "Index integrity checks failed" + (f": {failed}." if failed else "."),
                )
            )
        elif integrity:
            checks.append(_check("index_integrity", "ok", "Index integrity checks passed."))
        else:
            checks.append(
                _check(
                    "index_unverified",
                    "warning",
                    "Re-run indexing to verify passage integrity.",
                )
            )
        if run.get("is_stub"):
            checks.append(
                _check(
                    "stub_embeddings",
                    "warning",
                    "Development test vectors are in use. Not suitable for real retrieval.",
                )
            )
        try:
            run_dim = int(run.get("embedding_dim") or 0)
        except (TypeError, ValueError):
            run_dim = 0
        if run_dim and run_dim != embedding_dim():
            checks.append(
                _check(
                    "embedding_dimension",
                    "warning",
                    "The index was built with a different embedding size.",
                )
            )
    else:
        checks.append(_check("index_required", "error", "Run indexing before submitting for review."))

    errors = sum(1 for item in checks if item["status"] == "error")
    warnings = sum(1 for item in checks if item["status"] == "warning")
    return {
        "checks": checks,
        "blocking": errors > 0,
        "errors": errors,
        "warnings": warnings,
        "fingerprint": fingerprint,
        "index_fingerprint": str(run.get("fingerprint") or "") or None,
        "stale_components": stale_components,
    }
