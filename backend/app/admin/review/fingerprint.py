import hashlib
import json
import re
from datetime import date, datetime

CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Fingerprint scope (single source of truth for index + submit freshness):
# INCLUDED because they affect indexed content/retrieval or the meaning of the
# indexed snapshot: title, service/category/office, source URL, effective/valid
# dates, service_fields, field_status, extractor+extraction revision/schema,
# clean_text_sha256, chunker_version, embedding_model, and passage identity
# (position/page/section/content hash).
# EXCLUDED because they are workflow/audit state, not indexed content: status,
# wizard_step, updated_at/created_at/published_at, review notes/submission rows,
# actor ids, audit fields, and UI-only timestamps.
FINGERPRINT_METADATA_KEYS = (
    "title",
    "service_id",
    "doc_category",
    "office_code",
    "source_url",
    "effective_date",
    "validity_until",
    "service_fields",
    "field_status",
    "extractor_version",
    "extraction_revision",
    "extraction_schema_version",
    "chunker_version",
    "clean_text_sha256",
    "embedding_model",
)


def normalize_text(value: object) -> str:
    raw = str(value or "")
    raw = raw.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    raw = CONTROL_PATTERN.sub("", raw)
    return " ".join(raw.split())


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_date(value: object) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return ""
    # Accept ISO datetimes/strings; normalize to YYYY-MM-DD when possible.
    for parser in (lambda v: datetime.fromisoformat(v.replace("Z", "+00:00")).date(), lambda v: date.fromisoformat(v[:10])):
        try:
            return parser(text).isoformat()
        except ValueError:
            continue
    return text[:10]


def _integer(value: object, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _canonical_json(value: object) -> object:
    if isinstance(value, dict):
        return {str(key): _canonical_json(value[key]) for key in sorted(value.keys(), key=str)}
    if isinstance(value, (list, tuple)):
        return [_canonical_json(item) for item in value]
    if isinstance(value, set):
        return sorted((_canonical_json(item) for item in value), key=lambda item: _canonical(item))
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _canonical(value: object) -> str:
    return json.dumps(_canonical_json(value), sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def fingerprint_document(
    document: dict,
    extraction: dict | None = None,
    *,
    clean_text_sha256: str | None = None,
    chunker_version: str | None = None,
    embedding_model: str | None = None,
) -> dict:
    """
    Build the single canonical document view used for index + submit fingerprints.

    Included (indexed/retrieval meaning): title, service/category/office, source URL,
    effective/validity dates, service_fields, field_status, extractor+extraction
    revision/schema, clean_text_sha256, chunker_version, embedding_model, and passage
    hashes/positions (passages passed separately to document_fingerprint_payload).

    Excluded (workflow/audit only): status, wizard_step, updated_at/created_at/published_at,
    review notes/submissions, actor ids, audit/UI timestamps.
    """
    result = dict(document)
    source = extraction or {}
    # Prefer the extraction record; normalize to a stable string (empty when absent).
    if "extractor_version" in source:
        result["extractor_version"] = str(source.get("extractor_version") or "")
    else:
        result["extractor_version"] = str(result.get("extractor_version") or "")
    if "revision" in source:
        result["extraction_revision"] = _integer(source.get("revision"), 1)
    else:
        result["extraction_revision"] = _integer(result.get("extraction_revision"), 1)
    if "schema_version" in source:
        result["extraction_schema_version"] = _integer(source.get("schema_version"), 1)
    else:
        result["extraction_schema_version"] = _integer(result.get("extraction_schema_version"), 1)
    if clean_text_sha256 is not None:
        result["clean_text_sha256"] = str(clean_text_sha256 or "")
    if chunker_version is not None:
        result["chunker_version"] = str(chunker_version or "")
    if embedding_model is not None:
        result["embedding_model"] = str(embedding_model or "")
    return result


def _chunk_meta(chunks: list[dict]) -> dict:
    for row in chunks:
        meta = row.get("metadata")
        if isinstance(meta, dict) and meta:
            return meta
    return {}


def _chunk_value(chunks: list[dict], *keys: str) -> object:
    # Prefer explicit top-level chunk columns, then metadata.
    for row in chunks:
        for key in keys:
            if key in row and row.get(key) not in (None, ""):
                return row.get(key)
        meta = row.get("metadata")
        if isinstance(meta, dict):
            for key in keys:
                if key in meta and meta.get(key) not in (None, ""):
                    return meta.get(key)
    return None


def document_fingerprint_payload(document: dict, chunks: list[dict]) -> dict:
    """Canonical payload used by BOTH indexing and submission freshness checks."""
    chunk_meta = _chunk_meta(chunks)
    metadata = {
        "title": normalize_text(document.get("title")),
        "service_id": str(document.get("service_id") or ""),
        "doc_category": str(document.get("doc_category") or ""),
        "office_code": str(document.get("office_code") or ""),
        "source_url": normalize_text(document.get("source_url")),
        "effective_date": _canonical_date(document.get("effective_date")),
        "validity_until": _canonical_date(document.get("validity_until")),
        "service_fields": _canonical_json(document.get("service_fields") or {}),
        "field_status": _canonical_json(document.get("field_status") or {}),
        "extractor_version": str(document.get("extractor_version") or ""),
        "extraction_revision": _integer(document.get("extraction_revision"), 1),
        "extraction_schema_version": _integer(document.get("extraction_schema_version"), 1),
        "chunker_version": str(document.get("chunker_version") or ""),
        "clean_text_sha256": str(document.get("clean_text_sha256") or ""),
        "embedding_model": str(document.get("embedding_model") or ""),
    }
    # Fall back to stored chunk provenance/metadata for values not present on the
    # document row. This keeps submit-time computation aligned with index-time state.
    for key in ("extractor_version", "extraction_revision", "extraction_schema_version", "chunker_version", "clean_text_sha256", "embedding_model"):
        current = metadata[key]
        empty = (current in ("", 0, 1) and key in {"extraction_revision", "extraction_schema_version"}) or (not current and key not in {"extraction_revision", "extraction_schema_version"})
        if not empty:
            continue
        value = _chunk_value(chunks, key)
        if value in (None, ""):
            value = chunk_meta.get(key)
        if value not in (None, ""):
            metadata[key] = _integer(value, 1) if key in {"extraction_revision", "extraction_schema_version"} else str(value or "")
    passages = []
    for chunk in sorted(chunks, key=lambda row: (int(row.get("position") or 0), str(row.get("id") or ""))):
        content = normalize_text(chunk.get("content"))
        passages.append(
            {
                "position": _integer(chunk.get("position"), 0),
                "page_number": _integer(chunk.get("page_number"), 1),
                "section": normalize_text(chunk.get("section")),
                "sha256": str(chunk.get("content_sha256") or "") or sha256_text(content),
            }
        )
    return {"metadata": {key: metadata[key] for key in FINGERPRINT_METADATA_KEYS}, "passages": passages}


def document_fingerprint(document: dict, chunks: list[dict]) -> str:
    return sha256_text(_canonical(document_fingerprint_payload(document, chunks)))


def compute_document_fingerprint(
    document: dict,
    chunks: list[dict],
    *,
    extraction: dict | None = None,
    index_run: dict | None = None,
    clean_text_sha256: str | None = None,
) -> tuple[str, dict]:
    """
    Single entry point for all freshness comparisons.

    Resolution order (same for index/store, submit check, review detail/queue,
    indexing state, and approval verification):
    - extraction provenance: extraction record > document fields > chunk provenance
    - clean_text_sha256: explicit arg > document.clean_text_sha256 > run.clean_text_sha256
    - chunker_version: run.chunker_version > document.chunker_version > CHUNKER_VERSION constant
      (NOT chunk metadata: old chunks carry an inconsistent label)
    - embedding_model: run.embedding_model > document.embedding_model

    Status/wizard_step/updated_at/review rows/notes/actors are never included
    (document_fingerprint_payload whitelists metadata keys).
    """
    run = index_run or {}
    from app.admin.indexing.chunker import CHUNKER_VERSION

    resolved_clean = (
        clean_text_sha256
        if clean_text_sha256 is not None
        else (document.get("clean_text_sha256") or run.get("clean_text_sha256") or None)
    )
    resolved_chunker = (
        run.get("chunker_version")
        or document.get("chunker_version")
        or CHUNKER_VERSION
    )
    resolved_model = (
        run.get("embedding_model")
        or document.get("embedding_model")
        or None
    )
    source = fingerprint_document(
        document,
        extraction,
        clean_text_sha256=resolved_clean,
        chunker_version=resolved_chunker,
        embedding_model=resolved_model,
    )
    payload = document_fingerprint_payload(source, chunks)
    return sha256_text(_canonical(payload)), payload


def indexed_extraction_provenance(chunks: list[dict]) -> dict | None:
    """Extraction provenance captured on the indexed passages, if available."""
    revision = _chunk_value(chunks, "extraction_revision")
    extractor = _chunk_value(chunks, "extractor_version")
    schema = _chunk_value(chunks, "extraction_schema_version")
    if revision is None and extractor is None and schema is None:
        return None
    source: dict = {}
    if revision is not None:
        source["revision"] = _integer(revision, 1)
    if extractor is not None:
        source["extractor_version"] = str(extractor or "")
    if schema is not None:
        source["schema_version"] = _integer(schema, 1)
    return source


def evaluate_index_freshness(
    document: dict,
    chunks: list[dict],
    *,
    extraction: dict | None = None,
    index_run: dict | None = None,
    clean_text_sha256: str | None = None,
) -> dict:
    """
    Single freshness decision for indexing, submit, review, and publish paths.

    The current fingerprint uses the CURRENT extraction, clean text, chunker
    version, and embedding model. The pinned fingerprint uses the provenance
    stored on the run/passages. Comparing the two names the exact input that
    changed so every endpoint reports the same reason.
    """
    run = index_run or {}
    current_clean = (
        clean_text_sha256
        if clean_text_sha256 is not None
        else (document.get("clean_text_sha256") or None)
    )
    expected_fp, expected_payload = compute_document_fingerprint(
        document,
        chunks,
        extraction=extraction,
        index_run=run,
        clean_text_sha256=current_clean,
    )
    pinned_extraction = indexed_extraction_provenance(chunks) or extraction
    pinned_clean = run.get("clean_text_sha256") if run else current_clean
    _, pinned_payload = compute_document_fingerprint(
        document,
        chunks,
        extraction=pinned_extraction,
        index_run=run,
        clean_text_sha256=pinned_clean,
    )
    stored = str(run.get("fingerprint") or "")
    indexed = str(run.get("status") or "") == "completed"
    stale = bool(run) and indexed and stored != expected_fp
    components = diff_fingerprint_payloads(pinned_payload, expected_payload) if stale else []
    if stale and not components:
        components = ["stored_fingerprint_format"]
    clean_text_stale = bool(
        run
        and run.get("clean_text_sha256")
        and current_clean
        and str(run.get("clean_text_sha256")) != str(current_clean)
    )
    return {
        "fingerprint": expected_fp,
        "index_fingerprint": stored or None,
        "fresh": bool(run) and indexed and bool(stored) and not stale,
        "stale": stale,
        "stale_components": components,
        "clean_text_stale": clean_text_stale,
        "expected_payload": expected_payload,
        "index_payload": pinned_payload,
    }


def fingerprint_components(payload: dict) -> dict:
    meta = payload.get("metadata") or {}
    return {
        "title": meta.get("title"),
        "service_id": meta.get("service_id"),
        "doc_category": meta.get("doc_category"),
        "office_code": meta.get("office_code"),
        "source_url": meta.get("source_url"),
        "effective_date": meta.get("effective_date"),
        "validity_until": meta.get("validity_until"),
        "service_fields": meta.get("service_fields"),
        "field_status": meta.get("field_status"),
        "extractor_version": meta.get("extractor_version"),
        "extraction_revision": meta.get("extraction_revision"),
        "extraction_schema_version": meta.get("extraction_schema_version"),
        "clean_text_sha256": meta.get("clean_text_sha256"),
        "chunker_version": meta.get("chunker_version"),
        "embedding_model": meta.get("embedding_model"),
        "passages": passages_fingerprint(payload.get("passages") or []),
    }


def diff_fingerprint_payloads(expected: dict, actual: dict) -> list[str]:
    """Return human-safe component names that differ (no document text)."""
    exp = fingerprint_components(expected)
    act = fingerprint_components(actual)
    changed: list[str] = []
    for key in ("title","service_id","doc_category","office_code","source_url","effective_date","validity_until"):
        if exp.get(key) != act.get(key):
            changed.append(f"metadata:{key}")
    exp_sf = exp.get("service_fields") or {}
    act_sf = act.get("service_fields") or {}
    if exp_sf != act_sf:
        keys = sorted(set(exp_sf.keys()) | set(act_sf.keys()))
        sf_changed = [k for k in keys if exp_sf.get(k) != act_sf.get(k)]
        changed.extend([f"metadata:service_fields.{k}" for k in sf_changed] or ["metadata:service_fields"])
    if exp.get("field_status") != act.get("field_status"):
        changed.append("metadata:field_status")
    for key in ("extractor_version","extraction_revision","extraction_schema_version"):
        if exp.get(key) != act.get(key):
            changed.append(f"extraction:{key}")
    if exp.get("clean_text_sha256") != act.get("clean_text_sha256"):
        changed.append("clean_text:sha256")
    if exp.get("chunker_version") != act.get("chunker_version"):
        changed.append("index:chunker_version")
    if exp.get("embedding_model") != act.get("embedding_model"):
        changed.append("index:embedding_model")
    if exp.get("passages") != act.get("passages"):
        changed.append("passages:content")
    return changed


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
