from app.admin.indexing.config import city_location
from app.admin.review.fingerprint import normalize_text


FIELD_DEFINITIONS = (
    {"key": "requirements", "label": "Requirements", "type": "list"},
    {"key": "office", "label": "Office", "type": "office"},
    {"key": "fees", "label": "Fees", "type": "fees"},
    {"key": "processing_time", "label": "Processing time", "type": "text"},
    {"key": "conditions", "label": "Conditions", "type": "text"},
)
FIELD_KEYS = {definition["key"] for definition in FIELD_DEFINITIONS}


class FieldProblem(Exception):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


def _value_text(value: object) -> str:
    if isinstance(value, dict):
        return " ".join(normalize_text(item) for item in value.values() if item)
    if isinstance(value, list):
        return " ".join(normalize_text(item) for item in value)
    return normalize_text(value)


def _citation(value: object, chunks: list[dict]) -> dict | None:
    needle = _value_text(value).casefold()
    if not needle:
        return None
    for chunk in chunks:
        content = normalize_text(chunk.get("content"))
        if needle[:80] and needle[:80] in content.casefold():
            return {
                "chunk_id": str(chunk.get("id") or ""),
                "section": str(chunk.get("section") or "") or None,
                "page_number": int(chunk.get("page_number") or 1),
                "preview": content[:220],
            }
    return None


def build_review_fields(document: dict, chunks: list[dict], stored_fields: list[dict]) -> list[dict]:
    values = document.get("service_fields") or {}
    if not isinstance(values, dict):
        values = {}
    stored = {str(row.get("field_key") or ""): row for row in stored_fields}
    office_code = str(document.get("office_code") or "")
    office_name = str(document.get("office") or office_code)
    items: list[dict] = []

    for definition in FIELD_DEFINITIONS:
        key = definition["key"]
        row = stored.get(key) or {}
        value = row.get("value")
        if value is None:
            if key == "office":
                value = {"name": office_name, "location": city_location()}
            elif key == "fees":
                amount = normalize_text(values.get("fees"))
                value = {"amount": amount, "note": ""} if amount else None
            else:
                value = values.get(key)
        evidence_id = str(row.get("evidence_chunk_id") or "") or None
        citation = None
        if evidence_id:
            for chunk in chunks:
                if str(chunk.get("id") or "") == evidence_id:
                    citation = {
                        "chunk_id": evidence_id,
                        "section": str(chunk.get("section") or "") or None,
                        "page_number": int(chunk.get("page_number") or 1),
                        "preview": normalize_text(chunk.get("content"))[:220],
                    }
                    break
            if citation is None:
                evidence_id = None
        if citation is None and value is not None:
            citation = _citation(value, chunks)
        status = "supported" if _value_text(value) else "missing"
        items.append(
            {
                "key": key,
                "label": definition["label"],
                "type": definition["type"],
                "value": value,
                "evidence_chunk_id": evidence_id or (citation or {}).get("chunk_id"),
                "citation": citation,
                "status": status,
            }
        )
    return items


def normalize_decision_fields(
    raw_fields: list[dict] | None,
    chunks: list[dict],
    service_id: str | None,
) -> list[dict]:
    if not raw_fields:
        return []
    chunk_ids = {str(chunk.get("id") or "") for chunk in chunks}
    normalized: list[dict] = []
    seen: set[str] = set()
    for raw in raw_fields:
        if not isinstance(raw, dict):
            raise FieldProblem("Each field must be an object.")
        key = str(raw.get("field_key") or "").strip()
        if key not in FIELD_KEYS:
            raise FieldProblem("Choose a valid field.", key or None)
        if key in seen:
            raise FieldProblem("Each field can only appear once.", key)
        seen.add(key)
        value = raw.get("value")
        if key == "requirements":
            if isinstance(value, str):
                value = [item.strip() for item in value.replace("\n", ";").split(";") if item.strip()]
            if not isinstance(value, list) or not any(normalize_text(item) for item in value):
                raise FieldProblem("Add at least one requirement.", key)
            value = [normalize_text(item)[:200] for item in value if normalize_text(item)][:30]
        elif key == "office":
            if isinstance(value, str):
                value = {"name": normalize_text(value), "location": city_location()}
            if not isinstance(value, dict) or not normalize_text(value.get("name")):
                raise FieldProblem("Add the office name.", key)
            value = {
                "name": normalize_text(value.get("name"))[:200],
                "location": normalize_text(value.get("location"))[:200],
            }
        elif key == "fees":
            if isinstance(value, str):
                value = {"amount": normalize_text(value), "note": ""}
            if not isinstance(value, dict) or not normalize_text(value.get("amount")):
                raise FieldProblem("Add the fee amount.", key)
            value = {
                "amount": normalize_text(value.get("amount"))[:200],
                "note": normalize_text(value.get("note"))[:200],
            }
        else:
            text = normalize_text(value)
            if not text:
                raise FieldProblem("This field cannot be empty.", key)
            value = text[:1000]
        evidence_id = str(raw.get("evidence_chunk_id") or "").strip() or None
        if evidence_id and evidence_id not in chunk_ids:
            raise FieldProblem("Choose evidence from this document.", key)
        normalized.append(
            {
                "field_key": key,
                "value": value,
                "evidence_chunk_id": evidence_id,
                "service_id": service_id,
            }
        )
    return normalized
