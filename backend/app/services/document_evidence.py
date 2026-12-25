from dataclasses import dataclass

from app.sarec import fields
from app.services import repository


@dataclass(frozen=True)
class ServiceEvidence:
    document: dict | None
    document_id: str | None
    candidates: dict
    rows: dict


def localized_candidate(value: object) -> object:
    if not isinstance(value, dict):
        return value
    for key in ("en", "*"):
        if fields.has_value(value.get(key)):
            return value[key]
    if any(str(key) in ("en", "*") for key in value):
        return ""
    return value


def current_document(documents: list[dict]) -> dict | None:
    return max(
        documents,
        key=lambda document: str(
            document.get("published_at") or document.get("effective_date") or ""
        ),
        default=None,
    )


def select_service_evidence(
    service_id: str,
    documents: list[dict] | None = None,
) -> ServiceEvidence:
    public_documents = (
        documents
        if documents is not None
        else repository.get_approved_documents_for_service(str(service_id))
    )
    document = current_document(list(public_documents or []))
    if document is None:
        return ServiceEvidence(None, None, {}, {})

    document_id = str(document["id"])
    grouped = repository.get_document_fields_for_documents([document_id], str(service_id))
    candidates: dict = {}
    rows: dict = {}
    for row in grouped.get(document_id, []):
        field = str(row.get("field_key") or "")
        value = localized_candidate(row.get("value"))
        if not field or field in candidates or not fields.has_value(value):
            continue
        candidates[field] = value
        rows[field] = row
    return ServiceEvidence(document, document_id, candidates, rows)
