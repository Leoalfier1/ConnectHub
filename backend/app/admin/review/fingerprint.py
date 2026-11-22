import hashlib
import json
import re

CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalize_text(value: object) -> str:
    raw = str(value or "")
    raw = raw.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    raw = CONTROL_PATTERN.sub("", raw)
    return " ".join(raw.split())


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _date_value(value: object) -> str:
    return str(value or "")[:10]


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def document_fingerprint(document: dict, chunks: list[dict]) -> str:
    metadata = {
        "title": normalize_text(document.get("title")),
        "service_id": str(document.get("service_id") or ""),
        "doc_category": str(document.get("doc_category") or ""),
        "office_code": str(document.get("office_code") or ""),
        "source_url": normalize_text(document.get("source_url")),
        "effective_date": _date_value(document.get("effective_date")),
        "validity_until": _date_value(document.get("validity_until")),
        "service_fields": document.get("service_fields") or {},
    }
    passages = []
    for chunk in sorted(chunks, key=lambda row: int(row.get("position") or 0)):
        content = normalize_text(chunk.get("content"))
        passages.append(
            {
                "position": int(chunk.get("position") or 0),
                "page_number": int(chunk.get("page_number") or 1),
                "section": normalize_text(chunk.get("section")),
                "sha256": str(chunk.get("content_sha256") or "") or sha256_text(content),
            }
        )
    return sha256_text(_canonical({"metadata": metadata, "passages": passages}))


def passages_fingerprint(chunks: list[dict]) -> str:
    return sha256_text(
        _canonical(
            [
                {
                    "position": int(chunk.get("position") or 0),
                    "sha256": str(chunk.get("content_sha256") or "") or sha256_text(normalize_text(chunk.get("content"))),
                }
                for chunk in sorted(chunks, key=lambda row: int(row.get("position") or 0))
            ]
        )
    )
