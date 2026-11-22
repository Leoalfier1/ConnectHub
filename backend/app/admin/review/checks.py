from datetime import date

from app.admin.indexing.config import embedding_dim
from app.admin.review.fingerprint import document_fingerprint, normalize_text
from app.admin.sources.config import app_now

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


def _check(code: str, status: str, message: str, field: str | None = None) -> dict:
    item = {"code": code, "status": status, "message": message}
    if field:
        item["field"] = field
    return item


def _has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def _date_value(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def evaluate_submission(document: dict, chunks: list[dict], index_run: dict | None) -> dict:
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
        value = values.get(key)
        if key == "source_url" and not value:
            value = document.get("source_url")
        if _has_value(value):
            checks.append(_check(f"{key}_present", "ok", f"{label} is set.", key))
        else:
            checks.append(_check(f"{key}_required", "error", f"Add the {label.lower()}.", key))

    for key, label in REQUIRED_TEXT_FIELDS.items():
        if normalize_text(values.get(key)):
            checks.append(_check(f"{key}_present", "ok", f"{label} is set.", key))
        else:
            checks.append(_check(f"{key}_required", "error", f"Add the {label.lower()}.", key))

    requirements = values.get("requirements")
    if isinstance(requirements, list) and any(normalize_text(item) for item in requirements):
        checks.append(_check("requirements_present", "ok", "Requirements are set.", "requirements"))
    elif normalize_text(requirements):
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

    fingerprint = document_fingerprint(document, chunks)
    run = index_run or {}
    run_status = str(run.get("status") or "")
    if not run:
        checks.append(_check("index_required", "error", "Run indexing before submitting for review."))
    elif run_status == "running":
        checks.append(_check("index_incomplete", "error", "Indexing is still running."))
    elif run_status in {"failed", "cancelled"}:
        checks.append(_check("index_failed", "error", "Indexing did not finish. Run it again."))
    elif run_status == "completed":
        if str(run.get("fingerprint") or "") != fingerprint:
            checks.append(
                _check(
                    "index_stale",
                    "error",
                    "The document changed after indexing. Run indexing again.",
                )
            )
        else:
            checks.append(_check("index_current", "ok", "The index matches the current document."))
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
    }
