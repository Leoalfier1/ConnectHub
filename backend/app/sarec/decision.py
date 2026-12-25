from __future__ import annotations

PUBLIC_GATE_REASONS = {
    "no_approved_documents",
    "not_approved",
    "not_published",
    "expired_source",
    "topic_not_covered",
}
RETRIEVAL_ERROR_REASON = "retrieval_error"


def _field(item: object) -> str | None:
    if not isinstance(item, dict):
        return None
    field = str(item.get("field") or "")
    return field or None


def decide(
    service: dict | None,
    assessments: list[dict],
    *,
    public_gate_reason: str | None = None,
) -> dict:
    required_fields = [field for item in assessments or [] if (field := _field(item))]
    missing_fields = [
        field
        for item in assessments or []
        if (field := _field(item)) and str(item.get("status") or "missing") != "supported"
    ]
    field_reasons = {
        field: str(item.get("reason") or "missing")
        for item in assessments or []
        if (field := _field(item))
    }

    if service is None:
        reason_code: str | None = "no_service_match"
    elif any(
        str(item.get("reason") or "") == RETRIEVAL_ERROR_REASON
        for item in assessments or []
        if isinstance(item, dict)
    ):
        reason_code = "retrieval_unavailable"
    elif public_gate_reason in PUBLIC_GATE_REASONS:
        reason_code = public_gate_reason
    elif missing_fields:
        reason_code = "missing_fields"
    else:
        reason_code = None

    all_fields_supported = reason_code is None and bool(required_fields)
    return {
        "status": "sufficient" if all_fields_supported else "insufficient",
        "reason_code": reason_code,
        "all_fields_supported": all_fields_supported,
        "missing_fields": list(missing_fields),
        "field_reasons": field_reasons,
    }
