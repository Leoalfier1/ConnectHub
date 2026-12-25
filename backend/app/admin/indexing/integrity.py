from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from app.admin.indexing.chunker import coverage_ratio, field_keys_for_text
from app.admin.indexing.config import embedding_dim, index_min_coverage
from app.admin.indexing.embedder import embed_texts
from app.sarec import field_specs

CHECK_KEYS = (
    "coverage",
    "no_invention",
    "values_preserved",
    "field_evidence",
    "vectors",
    "duplicates",
    "retrieval_selftest",
)

STATUS_OK = "ok"
STATUS_WARNING = "warning"
STATUS_FAIL = "fail"

_PLACEHOLDER = re.compile(
    r"^(?:n\s*/\s*a|na|none|null|nil|not applicable|no data|tbd|to be determined|[-–—]+)$",
    re.IGNORECASE,
)
_VALUE_TOKEN = re.compile(
    r"(?:\bphp\s*|₱\s*|\$\s*)\d[\d,]*(?:\.\d+)?"
    r"|\b20\d{2}-\d{2}-\d{2}\b"
    r"|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b"
    r"|\b\d+(?:\.\d+)?\s*(?:working\s+|business\s+|calendar\s+)?"
    r"(?:minutes?|hours?|days?|weeks?|months?|years?)\b"
    r"|https?://[^\s<>\"'|]+",
    re.IGNORECASE,
)
_SPACE = re.compile(r"\s+")

_FIELD_METADATA = {
    "requirements": "requirements",
    "office": "issuing_office",
    "fees": "fees",
    "processing_time": "processing_time",
    "conditions": "conditions",
}


def _norm(value: object) -> str:
    text = str(value or "").replace("\xa0", " ").replace("\r", " ").replace("\n", " ")
    return _SPACE.sub(" ", text).strip().casefold()


def _is_placeholder(value: object) -> bool:
    text = " ".join(str(value or "").split()).strip(" .;:|")
    return not text or bool(_PLACEHOLDER.match(text))


def _check(key: str, status: str, detail: dict | None = None, message: str | None = None) -> dict:
    return {
        "key": key,
        "status": status,
        "ok": status != STATUS_FAIL,
        "detail": detail or {},
        "message": message,
    }


def _chunks(chunks: list[dict]) -> list[dict]:
    return [chunk for chunk in chunks or [] if isinstance(chunk, dict)]


def _content_hash(chunk: dict) -> str:
    digest = str(chunk.get("content_sha256") or "")
    if digest:
        return digest
    content = str(chunk.get("content") or "")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _chunk_kind(chunk: dict) -> str:
    quality = chunk.get("quality") if isinstance(chunk.get("quality"), dict) else {}
    metadata = chunk.get("metadata") if isinstance(chunk.get("metadata"), dict) else {}
    return str(quality.get("kind") or metadata.get("kind") or "")


def _source_texts(chunk: dict) -> list[str]:
    quality = chunk.get("quality") if isinstance(chunk.get("quality"), dict) else {}
    values = quality.get("source_texts")
    if isinstance(values, list):
        return [str(value) for value in values if str(value or "").strip()]
    content = str(chunk.get("content") or "").strip()
    return [content] if content else []


def _clean_blocks(clean_text: dict | None) -> list[dict]:
    clean = clean_text or {}
    return [block for block in clean.get("blocks") or [] if isinstance(block, dict)]


def _clean_chars(clean_text: dict | None) -> int:
    blocks = _clean_blocks(clean_text)
    if blocks:
        total = 0
        for block in blocks:
            if str(block.get("type") or "") == "heading":
                continue
            text = str(block.get("text") or "")
            if str(block.get("type") or "") == "table" and "\n" in text:
                total += sum(len(line) for line in text.split("\n") if line)
            else:
                total += len(text)
        return total
    clean = clean_text or {}
    return len(str(clean.get("text") or ""))


def _clean_text_string(clean_text: dict | None) -> str:
    clean = clean_text or {}
    text = str(clean.get("text") or "")
    if text:
        return text
    return "\n".join(str(block.get("text") or "") for block in _clean_blocks(clean))


def _value_tokens(clean_text: dict | None) -> list[str]:
    blocks = _clean_blocks(clean_text)
    if blocks:
        text = "\n".join(
            str(block.get("text") or "")
            for block in blocks
            if str(block.get("type") or "") != "heading"
        )
    else:
        text = _clean_text_string(clean_text)
    return list(dict.fromkeys(match.group(0).strip() for match in _VALUE_TOKEN.finditer(text)))


def _expected_field_keys(clean_text: dict | None) -> set[str]:
    keys: set[str] = set()
    for block in _clean_blocks(clean_text):
        keys.update(field_keys_for_text(str(block.get("text") or "")))
    return keys


def _facts_value(facts: dict, field: str) -> object:
    key = _FIELD_METADATA.get(field, field)
    value = facts.get(key)
    if value is None and field == "office":
        value = facts.get("office")
    return value


def _field_status(facts: dict, field: str) -> str:
    statuses = facts.get("field_status")
    if not isinstance(statuses, dict):
        return ""
    key = _FIELD_METADATA.get(field, field)
    return str(statuses.get(key) or statuses.get(field) or "")


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    length = min(len(left), len(right))
    dot = sum(left[index] * right[index] for index in range(length))
    norm_left = math.sqrt(sum(left[index] * left[index] for index in range(length)))
    norm_right = math.sqrt(sum(right[index] * right[index] for index in range(length)))
    if norm_left <= 0 or norm_right <= 0:
        return 0.0
    return dot / (norm_left * norm_right)


def _coverage_check(chunks: list[dict], clean_text: dict | None) -> tuple[dict, float]:
    total = _clean_chars(clean_text)
    minimum = index_min_coverage()
    if not total:
        return _check("coverage", STATUS_WARNING, {"skipped": "no_clean_text", "minimum": minimum}), 1.0
    coverage = coverage_ratio(chunks, total)
    status = STATUS_OK if coverage + 1e-9 >= minimum else STATUS_FAIL
    return (
        _check(
            "coverage",
            status,
            {"coverage": round(coverage, 4), "minimum": minimum, "total_chars": total},
            None if status == STATUS_OK else "Indexed passages do not cover enough of the clean text.",
        ),
        coverage,
    )


def _no_invention_check(chunks: list[dict], clean_text: dict | None) -> dict:
    clean = _norm(_clean_text_string(clean_text))
    if not clean:
        return _check("no_invention", STATUS_WARNING, {"skipped": "no_clean_text"})
    invented: list[dict] = []
    for chunk in chunks:
        if _chunk_kind(chunk) == "facts":
            continue
        for text in _source_texts(chunk):
            value = _norm(text)
            if value and value not in clean:
                invented.append(
                    {
                        "position": chunk.get("position"),
                        "text": text[:120],
                    }
                )
                break
    status = STATUS_OK if not invented else STATUS_FAIL
    return _check(
        "no_invention",
        status,
        {"invented": invented[:20], "invented_count": len(invented)},
        None if status == STATUS_OK else "Indexed passages contain text that is not in the clean source.",
    )


def _values_preserved_check(chunks: list[dict], clean_text: dict | None) -> dict:
    tokens = _value_tokens(clean_text)
    if not tokens:
        return _check("values_preserved", STATUS_WARNING, {"skipped": "no_value_tokens"})
    indexed = _norm(
        " \n ".join(text for chunk in chunks if _chunk_kind(chunk) != "facts" for text in _source_texts(chunk))
    )
    missing = [token for token in tokens if _norm(token) not in indexed]
    status = STATUS_OK if not missing else STATUS_FAIL
    return _check(
        "values_preserved",
        status,
        {"missing": missing[:50], "missing_count": len(missing), "checked": len(tokens)},
        None if status == STATUS_OK else "Some numeric or date values from the source are missing from the index.",
    )


def _field_evidence_check(chunks: list[dict], facts: dict | None) -> dict:
    if not isinstance(facts, dict) or not facts:
        return _check("field_evidence", STATUS_WARNING, {"skipped": "no_metadata"})
    missing: list[str] = []
    evidence: dict[str, int] = {}
    for field in field_specs.FIELD_ORDER:
        if _field_status(facts, field) == "admin_confirmed_absent":
            continue
        value = _facts_value(facts, field)
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            if not any(not _is_placeholder(item) for item in value):
                continue
        elif _is_placeholder(value):
            continue
        count = 0
        for chunk in chunks:
            keys = chunk.get("field_keys")
            if keys is None:
                keys = field_keys_for_text(str(chunk.get("content") or ""))
            if field not in {str(key) for key in keys or []}:
                continue
            if field_specs.is_valid(field, str(chunk.get("content") or "")):
                count += 1
        evidence[field] = count
        if count == 0:
            missing.append(field)
    if not evidence:
        return _check("field_evidence", STATUS_WARNING, {"skipped": "no_confirmed_fields"})
    status = STATUS_OK if not missing else STATUS_FAIL
    return _check(
        "field_evidence",
        status,
        {"evidence": evidence, "missing": sorted(missing)},
        None if status == STATUS_OK else "Confirmed fields have no valid passage evidence.",
    )


def _vectors_check(chunks: list[dict], embedder: Any) -> dict:
    expected = int(getattr(embedder, "dim", 0) or 0) or embedding_dim()
    missing = [
        chunk.get("position")
        for chunk in chunks
        if not isinstance(chunk.get("embedding"), list) or len(chunk["embedding"]) != expected
    ]
    status = STATUS_OK if chunks and not missing else STATUS_FAIL
    return _check(
        "vectors",
        status,
        {"expected": expected, "missing": missing[:20], "missing_count": len(missing)},
        None if status == STATUS_OK else "Some passages are missing vectors or have the wrong size.",
    )


def _duplicates_check(chunks: list[dict]) -> dict:
    positions = [int(chunk.get("position") or 0) for chunk in chunks]
    hashes = [_content_hash(chunk) for chunk in chunks]
    empty = [chunk.get("position") for chunk in chunks if not str(chunk.get("content") or "").strip()]
    duplicate_positions = sorted({value for value in positions if positions.count(value) > 1})
    duplicate_hashes = sorted({value for value in hashes if hashes.count(value) > 1})
    status = STATUS_OK if chunks and not empty and not duplicate_positions and not duplicate_hashes else STATUS_FAIL
    return _check(
        "duplicates",
        status,
        {
            "count": len(chunks),
            "empty": empty[:20],
            "duplicate_positions": duplicate_positions[:20],
            "duplicate_hashes": duplicate_hashes[:20],
        },
        None if status == STATUS_OK else "Passages contain empty, duplicate, or repeated content.",
    )


def _retrieval_selftest_check(
    chunks: list[dict],
    facts: dict | None,
    embedder: Any,
    run: dict | None,
) -> dict:
    if embedder is None or not chunks:
        return _check("retrieval_selftest", STATUS_WARNING, {"skipped": "no_embedder"})
    service = ""
    if isinstance(facts, dict):
        service = str(facts.get("service_name") or "").strip()
        if not service:
            candidate = str(facts.get("service") or "").strip()
            service = candidate if candidate and " " in candidate else ""
    if not service:
        service = str((run or {}).get("title") or "").strip() or "service"
    fields = [
        field
        for field in field_specs.FIELD_ORDER
        if any(
            field in {str(key) for key in (chunk.get("field_keys") or [])}
            for chunk in chunks
        )
    ]
    if not fields:
        return _check("retrieval_selftest", STATUS_WARNING, {"skipped": "no_field_evidence"})

    chunk_vectors = [chunk.get("embedding") for chunk in chunks]
    if any(not isinstance(vector, list) or not vector for vector in chunk_vectors):
        return _check("retrieval_selftest", STATUS_WARNING, {"skipped": "missing_chunk_vectors"})

    queries = [
        field_specs.QUERY_TEMPLATES[field][0].format(service_en=service or "service")
        for field in fields
    ]
    try:
        query_vectors = embed_texts(queries, embedder=embedder)
    except Exception:
        return _check("retrieval_selftest", STATUS_WARNING, {"skipped": "embedding_failed"})

    failures: list[str] = []
    top_scores: dict[str, float] = {}
    top_k = max(1, field_specs.assess_top_k())
    for field, query_vector in zip(fields, query_vectors):
        scored = [
            (_cosine(list(query_vector), list(vector)), chunk)
            for vector, chunk in zip(chunk_vectors, chunks)
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        top = scored[:top_k]
        matched = any(
            field in {str(key) for key in (chunk.get("field_keys") or [])}
            for _, chunk in top
        )
        top_scores[field] = round(top[0][0], 4) if top else 0.0
        if not matched:
            failures.append(field)
    return _check(
        "retrieval_selftest",
        STATUS_WARNING if failures else STATUS_OK,
        {"top_scores": top_scores, "unretrieved": failures},
        None if not failures else "Some confirmed fields were not retrievable in the self-test.",
    )


def evaluate_integrity(
    *,
    chunks: list[dict],
    run: dict | None = None,
    clean_text: dict | None = None,
    embedder: Any = None,
    facts: dict | None = None,
) -> dict:
    chunks = _chunks(chunks)
    checks: list[dict] = []

    coverage_check, coverage = _coverage_check(chunks, clean_text)
    checks.append(coverage_check)
    checks.append(_no_invention_check(chunks, clean_text))
    checks.append(_values_preserved_check(chunks, clean_text))
    checks.append(_field_evidence_check(chunks, facts))
    checks.append(_vectors_check(chunks, embedder))
    checks.append(_duplicates_check(chunks))
    checks.append(_retrieval_selftest_check(chunks, facts, embedder, run))

    failed = [item["key"] for item in checks if item["status"] == STATUS_FAIL]
    warnings = [item["key"] for item in checks if item["status"] == STATUS_WARNING]
    return {
        "ok": not failed,
        "checks": checks,
        "failed": failed,
        "warnings": warnings,
        "coverage": round(coverage, 4),
    }


def integrity_summary(result: dict | None) -> dict:
    result = result or {}
    return {
        "ok": bool(result.get("ok", True)),
        "failed": list(result.get("failed") or []),
        "warnings": list(result.get("warnings") or []),
        "coverage": result.get("coverage"),
        "checks": [
            {
                "key": item.get("key"),
                "status": item.get("status") or (STATUS_OK if item.get("ok") else STATUS_FAIL),
                "ok": bool(item.get("ok")),
                "detail": item.get("detail") or {},
                "message": item.get("message"),
            }
            for item in result.get("checks") or []
        ],
    }
