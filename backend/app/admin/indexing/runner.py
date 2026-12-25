import hashlib
import httpx
import logging
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.indexing.chunker import CHUNKER_VERSION, build_passages
from app.admin.indexing.config import (
    embedding_backend,
    embedding_batch_size,
    embedding_dim,
    embedding_model,
    index_stale_seconds,
    max_passages,
)
from app.admin.indexing.embedder import EmbeddingProblem, embed_texts, get_embedder
from app.admin.indexing.integrity import evaluate_integrity, integrity_summary
from app.admin.review.fingerprint import (
    compute_document_fingerprint,
    diff_fingerprint_payloads,
    document_fingerprint,
    document_fingerprint_payload,
    normalize_text,
    sha256_text,
)
from app.admin.sources import metadata as source_metadata
from app.admin.sources.field_extract import FIELD_TO_METADATA, REQUIRED_FIELDS, is_placeholder

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
PROGRESS_WINDOW = 8
EMBED_RETRIES = 3
EMBED_BACKOFF_SECONDS = 0.25
ERROR_MESSAGES = {
    "index_stale": "Indexing stopped responding and was marked failed. Run it again.",
    "server_restarted": "The server restarted while indexing. Run it again.",
    "embedding_unavailable": "The embedding model is not available on this server.",
    "embedding_failed": "The passages could not be embedded.",
    "embedding_timeout": "The embedding model took too long. Check the server and run again.",
    "embedding_count_mismatch": "The number of vectors did not match the passages.",
    "embedding_dimension_mismatch": "The model returned an unexpected vector size. Check EMBEDDING_DIM.",
    "integrity_failed": "Index integrity checks failed. Open the checks for details.",
    "document_changed_during_indexing": "The document changed while indexing ran. Run it again.",
    "stale_extraction": "The extraction changed after indexing started. Run it again.",
    "inconsistent_chunk_provenance": "The passages mix extraction revisions. Run it again.",
    "save_timeout": "Saving the passages took too long. Run it again.",
    "index_failed": "Indexing failed. Check the server log.",
}
DB_ERROR_CODES = (
    "stale_extraction", "inconsistent_chunk_provenance", "embeddings_missing", "not_a_draft",
)


def _db_error_code(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "save_timeout"
    text = str(getattr(exc, "message", "") or exc).casefold()
    for code in DB_ERROR_CODES:
        if code in text:
            return code
    return "save_timeout" if "timeout" in text or "timed out" in text else "index_failed"


def _fail_run(run_id: str, code: str, integrity: dict | None = None) -> bool:
    """Mark failed only if still running, so a cancelled run stays cancelled."""
    try:
        current = repository_admin.get_index_run(run_id)
        if current is not None and str(current.get("status") or "") != "running":
            return False
        fields = {"status": "failed", "error_code": code, "finished_at": _now_iso()}
        if integrity:
            fields["integrity"] = integrity
        repository_admin.update_index_run(run_id, fields)
        return True
    except Exception:
        logger.exception("Could not record index failure for run %s", run_id)
        return False


def recover_orphaned_runs() -> int:
    """Call once at startup. Single-process deployments only."""
    count = 0
    try:
        for run in repository_admin.get_running_index_runs():
            repository_admin.update_index_run(
                str(run["id"]),
                {"status": "failed", "error_code": "server_restarted", "finished_at": _now_iso()},
            )
            count += 1
    except Exception:
        logger.exception("Could not recover orphaned index runs")
    return count
HEARTBEAT_INTERVAL_SECONDS = 10  # FIX: background heartbeat so slow model loads are not reaped
_progress_lock = threading.Lock()
_batch_stats: defaultdict[str, list[tuple[float, int, bool]]] = defaultdict(list)
_batch_counts: dict[str, int] = defaultdict(int)


class IndexProblem(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _is_stale(run: dict) -> bool:
    if str(run.get("status") or "") != "running":
        return False
    heartbeat = _parse_datetime(run.get("heartbeat_at") or run.get("started_at"))
    if heartbeat is None:
        return False
    return (datetime.now(timezone.utc) - heartbeat).total_seconds() >= index_stale_seconds()


def _start_heartbeat(run_id: str) -> threading.Event:
    """FIX: keep the run alive while the embedding model loads or a batch is slow.

    Without this, the only heartbeat is written once before the (slow) first
    model load, and the stale-run reaper marks the run as failed.
    """
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(HEARTBEAT_INTERVAL_SECONDS):
            try:
                repository_admin.update_index_run(run_id, {"heartbeat_at": _now_iso()})
            except Exception:
                logger.exception("Heartbeat failed for index run %s", run_id)

    threading.Thread(
        target=beat,
        name=f"connecthub-index-heartbeat-{run_id[:8]}",
        daemon=True,
    ).start()
    return stop


def _record_batch(run_id: str, count: int, duration: float, include_in_rate: bool) -> None:
    with _progress_lock:
        _batch_counts[run_id] += 1
        _batch_stats[run_id].append((max(duration, 0.001), max(count, 0), include_in_rate))
        _batch_stats[run_id] = _batch_stats[run_id][-PROGRESS_WINDOW:]


def _progress_metrics(run: dict) -> tuple[float | None, float | None]:
    run_id = str(run.get("id") or "")
    total = int(run.get("total") or 0)
    done = int(run.get("done") or 0)
    with _progress_lock:
        batches = _batch_counts.get(run_id, 0)
        stats = list(_batch_stats.get(run_id, []))
    usable = [entry for entry in stats if entry[2]]
    if not usable:
        return None, None
    duration = sum(entry[0] for entry in usable)
    count = sum(entry[1] for entry in usable)
    if duration <= 0 or count <= 0:
        return None, None
    rate = count / duration
    if str(run.get("status") or "") in TERMINAL_STATUSES:
        return round(rate, 2), 0.0
    if batches < 2 or done >= total:
        return round(rate, 2), None
    eta = max(0.0, (total - done) / rate)
    return round(rate, 2), round(eta, 1)


def _elapsed_seconds(run: dict, now: datetime) -> float:
    started = _parse_datetime(run.get("started_at"))
    if started is None:
        return 0.0
    return max(0.0, (now - started).total_seconds())


def _phase_detail(run: dict, done: int, total: int) -> str | None:
    if str(run.get("status") or "") != "running":
        return None
    phase = str(run.get("phase") or "")
    if phase in {"cleaning", "chunking", "metadata", "verifying", "saving"}:
        return phase
    if total and done >= total:
        return "saving"
    if done == 0:
        return "loading_model"
    return "embedding"


def index_embedding_batch_size() -> int:
    return max(1, min(4, embedding_batch_size()))


def _embed_key(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\x00{text}".encode("utf-8")).hexdigest()


def _resume_cache(document_id: str, embedder: Any) -> dict[str, list[float]]:
    cache: dict[str, list[float]] = {}
    model = str(getattr(embedder, "name", "") or "")
    if not model:
        return cache
    try:
        existing = repository_admin.get_document_chunks(document_id, with_vectors=True)
    except Exception:
        logger.exception("Could not load resume cache for %s", document_id)
        return cache
    for chunk in existing or []:
        vector = chunk.get("embedding")
        content = str(chunk.get("content") or "")
        metadata = chunk.get("metadata") if isinstance(chunk.get("metadata"), dict) else {}
        if not content or not isinstance(vector, list) or not vector:
            continue
        if str(metadata.get("embedding_model") or "") != model:
            continue
        cache[_embed_key(model, content)] = [float(value) for value in vector]
    return cache


def embed_passages(
    texts: list[str],
    embedder: Any,
    batch_size: int,
    on_batch: Callable[[int, float], bool] | None = None,
    cache: dict[str, list[float]] | None = None,
) -> list[list[float]]:
    vectors: list[list[float]] = []
    size = max(1, batch_size)
    model = str(getattr(embedder, "name", "") or "")
    resume = cache if cache is not None else {}
    for start in range(0, len(texts), size):
        batch = texts[start:start + size]
        keys = [_embed_key(model, text) for text in batch]
        missing = [(index, text) for index, (text, key) in enumerate(zip(batch, keys)) if key not in resume]
        began = time.perf_counter()
        if missing:
            encoded: list[list[float]] | None = None
            last_problem: Exception | None = None
            for attempt in range(EMBED_RETRIES):
                try:
                    encoded = embed_texts([text for _, text in missing], embedder=embedder)
                    break
                except EmbeddingProblem as problem:
                    if problem.code == "embedding_timeout":
                        raise
                    last_problem = problem
                    logger.warning(
                        "Embedding attempt %d/%d failed (%s): %s",
                        attempt + 1,
                        EMBED_RETRIES,
                        problem.code,
                        problem.message,
                    )
                except Exception as exc:  # pragma: no cover - defensive
                    last_problem = exc
                    logger.exception(
                        "Embedding attempt %d/%d raised an unexpected error",
                        attempt + 1,
                        EMBED_RETRIES,
                    )
                if attempt + 1 < EMBED_RETRIES:
                    time.sleep(EMBED_BACKOFF_SECONDS * (2 ** attempt))
            if encoded is None:
                if isinstance(last_problem, EmbeddingProblem):
                    raise last_problem
                raise EmbeddingProblem(
                    "embedding_failed",
                    "The passages could not be embedded after repeated attempts.",
                ) from last_problem
            if len(encoded) != len(missing):
                raise EmbeddingProblem(
                    "embedding_count_mismatch",
                    f"Expected {len(missing)} vectors but generated {len(encoded)}.",
                )
            for (index, text), vector in zip(missing, encoded):
                resume[keys[index]] = [float(value) for value in vector]
        vectors.extend(list(resume[key]) for key in keys)
        duration = time.perf_counter() - began
        if on_batch is not None and not on_batch(len(batch), duration):
            break
    return vectors


def reap_stale_run(document_id: str) -> dict | None:
    running = repository_admin.get_running_index_run(document_id)
    if running is None or not _is_stale(running):
        return running
    logger.warning(
        "Marking index run %s as stale (no heartbeat for >= %ss)",
        running.get("id"),
        index_stale_seconds(),
    )
    try:
        repository_admin.update_index_run(
            str(running["id"]),
            {
                "status": "failed",
                "error_code": "index_stale",
                "finished_at": _now_iso(),
            },
        )
    except Exception:
        logger.exception("Could not mark stale index run %s", running.get("id"))
        return running
    return None


def _chunk_provenance_problem(payload: list[dict]) -> str | None:
    revisions = {item.get("extraction_revision") for item in payload}
    hashes = {item.get("clean_text_sha256") for item in payload}
    if len(revisions) > 1 or len(hashes) > 1:
        return "inconsistent_chunk_provenance"
    return None


def _execute(
    run_id: str,
    document_id: str,
    document: dict,
    passages: list[dict],
    admin_id: str | None,
    admin_name: str,
) -> None:
    integrity: dict | None = None
    stop_heartbeat = _start_heartbeat(run_id)  # FIX: runs for the whole job, incl. model load
    try:
        embedder = get_embedder()
        repository_admin.update_index_run(
            run_id,
            {
                "embedding_model": str(getattr(embedder, "name", "")),
                "embedding_dim": int(getattr(embedder, "dim", 0) or 0),
                "is_stub": bool(getattr(embedder, "is_stub", False)),
                "heartbeat_at": _now_iso(),
            },
        )
        resume = _resume_cache(document_id, embedder)
        model_name = str(getattr(embedder, "name", "") or "")
        reused = sum(1 for item in passages if _embed_key(model_name, item["content"]) in resume)
        total = len(passages)
        done = 0

        def _after_batch(count: int, duration: float) -> bool:
            nonlocal done
            _record_batch(run_id, count, duration, include_in_rate=done > 0)
            done = min(total, done + count)
            repository_admin.update_index_run(
                run_id,
                {
                    "done": done,
                    "heartbeat_at": _now_iso(),
                },
            )
            current = repository_admin.get_index_run(run_id)
            still_running = current is not None and str(current.get("status") or "") == "running"
            if not still_running:
                # FIX: previously this stopped silently, which hid the real cause of "Failed".
                logger.warning(
                    "Index run %s is no longer running (status=%s, error_code=%s); stopping worker",
                    run_id,
                    (current or {}).get("status"),
                    (current or {}).get("error_code"),
                )
            return still_running

        texts = [item["content"] for item in passages]
        vectors = embed_passages(
            texts,
            embedder,
            index_embedding_batch_size(),
            _after_batch,
            cache=resume,
        )
        if len(vectors) != total or any(
            vector is None or not isinstance(vector, list) or not vector for vector in vectors
        ):
            current = repository_admin.get_index_run(run_id)
            if current is not None and str(current.get("status") or "") != "running":
                logger.warning(
                    "Index run %s ended early with status %s; not saving passages",
                    run_id,
                    current.get("status"),
                )
                return
            raise EmbeddingProblem(
                "embedding_count_mismatch",
                f"Expected {total} vectors but generated {len(vectors)}.",
            )

        current = repository_admin.get_index_run(run_id)
        if current is None or str(current.get("status") or "") != "running":
            logger.warning(
                "Index run %s is no longer running before verification; not saving passages",
                run_id,
            )
            return
        document = dict(document)
        document["chunker_version"] = (
            (current or {}).get("chunker_version")
            or document.get("chunker_version")
            or CHUNKER_VERSION
        )
        document["embedding_model"] = (
            (current or {}).get("embedding_model")
            or document.get("embedding_model")
            or str(getattr(embedder, "name", "") or "")
        )
        repository_admin.update_index_run(
            run_id,
            {
                "phase": "verifying",
                "done": total,
                "heartbeat_at": _now_iso(),
            },
        )
        payload: list[dict] = []
        for passage, vector in zip(passages, vectors):
            item = dict(passage)
            item["embedding"] = vector
            metadata = dict(item.get("metadata") or {})
            metadata["embedding_model"] = model_name
            item["metadata"] = metadata
            payload.append(item)

        result = evaluate_integrity(
            chunks=payload,
            run=current,
            clean_text=document.get("clean_text"),
            embedder=embedder,
            facts=document.get("facts"),
        )
        integrity = integrity_summary(result)
        try:
            repository_admin.replace_index_integrity_checks(
                document_id,
                run_id,
                [
                    {
                        **item,
                        "detail": {
                            **(item.get("detail") or {}),
                            "status": item.get("status"),
                            "message": item.get("message"),
                        },
                    }
                    for item in result.get("checks") or []
                ],
            )
        except Exception:
            logger.exception("Could not save index integrity checks for %s", document_id)
        if not result.get("ok"):
            raise EmbeddingProblem(
                "integrity_failed",
                "Index integrity checks failed: " + ", ".join(result.get("failed") or []) + ".",
            )

        repository_admin.update_index_run(
            run_id,
            {
                "phase": "saving",
                "done": total,
                "heartbeat_at": _now_iso(),
            },
        )

        provenance_problem = _chunk_provenance_problem(payload)
        if provenance_problem:
            raise EmbeddingProblem(
                provenance_problem,
                "The passages mix different extraction revisions. Index the source again.",
            )
        fresh_document = repository_admin.get_source_document(document_id) or {}
        fresh_view = dict(fresh_document)
        for key in (
            "extractor_version", "extraction_revision", "extraction_schema_version",
            "clean_text_sha256", "chunker_version", "embedding_model",
        ):
            fresh_view[key] = document.get(key)
        drift = diff_fingerprint_payloads(
            document_fingerprint_payload(document, payload),
            document_fingerprint_payload(fresh_view, payload),
        )
        if drift:
            raise EmbeddingProblem(
                "document_changed_during_indexing",
                "The document changed while indexing ran. Run indexing again. Changed: "
                + ", ".join(drift) + ".",
            )
        inserted = repository_admin.replace_document_chunks(
            document_id,
            payload,
            status=str(document.get("status") or ""),
        )
        missing = repository_admin.count_missing_embeddings(document_id)
        if inserted != len(payload) or missing:
            raise EmbeddingProblem(
                "embedding_count_mismatch",
                f"Saved {inserted} of {len(payload)} passages with {missing} missing vectors.",
            )
        run_row = repository_admin.get_index_run(run_id) or current or {}
        extraction_row = repository_admin.get_source_extraction(document_id) or {}
        fingerprint, _fp_payload = compute_document_fingerprint(
            document,
            payload,
            extraction=extraction_row or None,
            index_run=run_row,
            clean_text_sha256=run_row.get("clean_text_sha256") or document.get("clean_text_sha256"),
        )
        repository_admin.update_index_run(
            run_id,
            {
                "status": "completed",
                "phase": "completed",
                "chunk_count": inserted,
                "fingerprint": fingerprint,
                "integrity": integrity,
                "warnings": result.get("warnings") or [],
                "resumed_from": reused,
                "finished_at": _now_iso(),
                "heartbeat_at": _now_iso(),
            },
        )
        logger.info("Indexed %d passages for document %s (run %s)", inserted, document_id, run_id)
        write_audit(
            {"user_id": admin_id, "full_name": admin_name} if admin_id else None,
            "document_index_completed",
            "document",
            document_id,
            str(document.get("title") or ""),
            f"Indexed {inserted} passages",
            None,
        )
    except EmbeddingProblem as problem:
        logger.exception("Indexing failed for %s (run %s): %s - %s",
                         document_id, run_id, problem.code, problem.message)
        if _fail_run(run_id, problem.code, integrity):
            write_audit(
                {"user_id": admin_id, "full_name": admin_name} if admin_id else None,
                "document_index_failed", "document", document_id,
                str(document.get("title") or ""), problem.message, None,
            )
    except Exception as exc:
        code = _db_error_code(exc)
        logger.exception("Indexing failed for %s (run %s): %s", document_id, run_id, code)
        if _fail_run(run_id, code):
            write_audit(
                {"user_id": admin_id, "full_name": admin_name} if admin_id else None,
                "document_index_failed", "document", document_id,
                str(document.get("title") or ""),
                ERROR_MESSAGES.get(code, "Indexing failed."), None,
            )
    finally:
        stop_heartbeat.set()  # FIX: always stop the heartbeat thread


def _has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        text = value.strip()
        return bool(text) and not is_placeholder(text)
    if isinstance(value, (list, tuple, set)):
        return any(_has_value(item) for item in value)
    if isinstance(value, dict):
        return any(_has_value(item) for item in value.values())
    return True


def _required_value(document: dict, values: dict, field: str) -> object:
    if field == "service":
        return document.get("service_id") or values.get("service_id")
    if field == "issuing_office":
        return document.get("office_code") or values.get("office_code")
    if field == "source_link":
        return document.get("source_url") or values.get("source_url")
    if field == "valid_from":
        return values.get("valid_from") or document.get("effective_date")
    if field == "valid_until":
        return values.get("valid_until") or document.get("validity_until")
    return values.get(FIELD_TO_METADATA.get(field, field))


def _missing_required_fields(document: dict) -> list[str]:
    values = document.get("service_fields") or {}
    if not isinstance(values, dict):
        values = {}
    field_status = document.get("field_status") or {}
    if not isinstance(field_status, dict):
        field_status = {}
    missing: list[str] = []
    for field in REQUIRED_FIELDS:
        if str(field_status.get(field) or "") == "admin_confirmed_absent":
            continue
        if not _has_value(_required_value(document, values, field)):
            missing.append(field)
    return missing


def _document_facts(document: dict, extraction: dict, clean_text_sha256: str | None) -> dict:
    values = document.get("service_fields") or {}
    if not isinstance(values, dict):
        values = {}
    facts: dict = {}
    for key in (
        "fees",
        "processing_time",
        "requirements",
        "conditions",
        "valid_from",
        "valid_until",
    ):
        value = values.get(key)
        if value not in (None, "", []):
            facts[key] = value
    facts.setdefault("valid_from", document.get("effective_date"))
    facts.setdefault("valid_until", document.get("validity_until"))
    office = document.get("office") or document.get("office_code") or values.get("office_code")
    if office:
        facts["issuing_office"] = office
    source_url = document.get("source_url") or values.get("source_url")
    if source_url:
        facts["source_link"] = source_url
    title = str(document.get("title") or "").strip()
    if title:
        facts["service_name"] = title
    facts["field_status"] = document.get("field_status") or {}
    facts["extraction_revision"] = int(extraction.get("revision") or 1)
    facts["clean_text_sha256"] = clean_text_sha256
    return facts


def _clean_text_sha256(document_id: str, extraction: dict) -> tuple[str | None, str | None]:
    revision = source_metadata.extraction_revision(extraction)
    computed = source_metadata.build_clean(extraction)
    computed_hash = str(computed.get("text_sha256") or "")
    if not str(computed.get("text") or "").strip() or not computed_hash:
        return None, "clean_text_stale"
    try:
        stored = repository_admin.get_document_clean_text(document_id)
    except Exception:
        logger.exception("Could not load stored clean text for %s", document_id)
        stored = None
    if stored is None:
        return None, "clean_text_stale"
    try:
        stored_revision = int(stored.get("extraction_revision") or 0)
    except (TypeError, ValueError):
        stored_revision = 0
    if stored_revision != revision:
        return None, "clean_text_stale"
    if str(stored.get("text_sha256") or "") != computed_hash:
        return None, "clean_text_stale"
    return computed_hash, None


def _start_index(
    document_id: str,
    admin: dict,
    allowed_statuses: set[str],
    invalid_code: str,
    invalid_message: str,
) -> dict:
    document = repository_admin.get_source_document(document_id)
    if document is None:
        raise IndexProblem(404, "not_found", "Document not found.")
    status = str(document.get("status") or "")
    if status not in allowed_statuses:
        raise IndexProblem(409, invalid_code, invalid_message)
    if int(document.get("wizard_step") or 1) < 4:
        raise IndexProblem(409, "metadata_required", "Save the source details before indexing.")

    running = reap_stale_run(document_id)
    if running is not None:
        raise IndexProblem(409, "index_running", "Indexing is already running for this document.")

    extraction = repository_admin.get_source_extraction(document_id)
    if extraction is None:
        raise IndexProblem(422, "extraction_required", "Extract the source text before indexing.")
    if not extraction.get("confirmed_at"):
        raise IndexProblem(
            422,
            "extraction_not_confirmed",
            "Confirm the extraction quality before indexing.",
        )
    clean_text_sha256, clean_problem = _clean_text_sha256(document_id, extraction)
    if clean_problem:
        try:
            source_metadata.ensure_clean_text(document_id, extraction)
        except Exception:
            logger.exception("Clean text rebuild failed for %s", document_id)
        clean_text_sha256, clean_problem = _clean_text_sha256(document_id, extraction)
    if clean_problem:
        raise IndexProblem(422, clean_problem,
            "The cleaned source text is out of date. Rebuild it before indexing.")
    missing_fields = _missing_required_fields(document)
    if missing_fields:
        raise IndexProblem(
            422,
            "metadata_incomplete",
            "Complete or confirm these fields before indexing: " + ", ".join(missing_fields) + ".",
        )
    index_extraction = dict(extraction)
    index_extraction.setdefault("source_format", document.get("source_format") or document.get("doc_type"))
    index_extraction["clean_text_sha256"] = clean_text_sha256
    clean_row = repository_admin.get_document_clean_text(document_id) or {}
    clean_blocks = clean_row.get("blocks") or index_extraction.get("blocks") or []
    facts = _document_facts(document, extraction, clean_text_sha256)
    limit = max_passages()
    passages = build_passages(
        clean_blocks,
        extraction=index_extraction,
        facts=facts,
        passage_limit=limit + 1,
    )
    if not passages:
        raise IndexProblem(422, "no_passages", "No readable passages were found in this source.")
    if len(passages) > limit:
        raise IndexProblem(
            422,
            "too_many_passages",
            f"This source produces more than {limit} passages. Split or shorten it before indexing.",
        )

    source_document = dict(document)
    source_document["extractor_version"] = str(extraction.get("extractor_version") or "") or str(document.get("extractor_version") or "") or None
    source_document["extraction_revision"] = int(extraction.get("revision") or document.get("extraction_revision") or 1)
    source_document["extraction_schema_version"] = int(extraction.get("schema_version") or document.get("extraction_schema_version") or 1)
    source_document["clean_text_sha256"] = clean_text_sha256
    source_document["clean_text"] = {
        "text": str(clean_row.get("text") or ""),
        "blocks": clean_blocks,
    }
    source_document["facts"] = facts
    canonical_extraction = {
        "extractor_version": source_document.get("extractor_version"),
        "revision": source_document.get("extraction_revision"),
        "schema_version": source_document.get("extraction_schema_version"),
    }

    if status == "pending":
        try:
            repository_admin.invalidate_submission_for_reindex(
                document_id,
                str(admin.get("user_id") or "") or None,
                str(admin.get("full_name") or admin.get("name") or "Admin"),
                "Indexing restarted; previous submission invalidated.",
            )
        except Exception:
            logger.exception("Could not invalidate submission for %s", document_id)
        refreshed = repository_admin.get_source_document(document_id) or {}
        if str(refreshed.get("status") or "") != "draft":
            raise IndexProblem(409, "not_a_draft",
                               "This submission could not be returned to draft for re-indexing.")
        source_document["status"] = "draft"

    admin_id = str(admin.get("user_id") or "") or None
    try:
        run = repository_admin.create_index_run(
            {
                "document_id": document_id,
                "status": "running",
                "phase": "embedding",
                "total": len(passages),
                "done": 0,
                "started_by": admin_id,
                "started_at": _now_iso(),
                "heartbeat_at": _now_iso(),
                "embedding_model": embedding_model(),
                "embedding_dim": embedding_dim(),
                "is_stub": embedding_backend() == "stub",
                "chunker_version": CHUNKER_VERSION,
                "clean_text_sha256": clean_text_sha256,
            }
        )
    except repository_admin.IndexRunConflict:
        # The DB already enforces one running run per document. Another request
        # won the race; return that run instead of creating a second one.
        running = repository_admin.get_running_index_run(document_id)
        if running is not None:
            return running
        raise IndexProblem(409, "index_running", "Indexing is already running for this document.")
    if run is None:
        raise IndexProblem(500, "index_start_failed", "Indexing could not be started.")

    logger.info(
        "Starting index run %s for document %s (%d passages)",
        run["id"],
        document_id,
        len(passages),
    )
    thread = threading.Thread(
        target=_execute,
        args=(
            str(run["id"]),
            document_id,
            source_document,
            passages,
            admin_id,
            str(admin.get("full_name") or ""),
        ),
        name=f"connecthub-index-{str(run['id'])[:8]}",
        daemon=True,
    )
    thread.start()
    return run


def start_index(document_id: str, admin: dict) -> dict:
    return _start_index(
        document_id,
        admin,
        {"draft"},
        "not_a_draft",
        "Only draft documents can be indexed.",
    )


def start_review_index(document_id: str, admin: dict) -> dict:
    return _start_index(
        document_id,
        admin,
        {"pending"},
        "not_in_review",
        "Only documents in review can be re-indexed.",
    )


def cancel_index(document_id: str) -> dict:
    running = repository_admin.get_running_index_run(document_id)
    if running is None:
        raise IndexProblem(409, "index_not_running", "Indexing is not running for this document.")
    updated = repository_admin.update_index_run(
        str(running["id"]),
        {
            "status": "cancelled",
            "finished_at": _now_iso(),
        },
    )
    return updated or running


def get_index_state(document_id: str) -> dict | None:
    document = repository_admin.get_source_document(document_id)
    if document is None:
        return None
    running = reap_stale_run(document_id)
    run = running or repository_admin.get_latest_index_run(document_id)
    return {
        "document": document,
        "run": run,
        "passages": repository_admin.count_document_chunks(document_id),
    }


def public_run(run: dict | None, now: datetime | None = None) -> dict | None:
    if not run:
        return None
    total = int(run.get("total") or 0)
    done = int(run.get("done") or 0)
    percent = round((done / total) * 100, 1) if total else 0.0
    rate, eta = _progress_metrics(run)
    integrity = run.get("integrity") if isinstance(run.get("integrity"), dict) else {}
    warnings = run.get("warnings") if isinstance(run.get("warnings"), list) else []
    return {
        "id": str(run.get("id") or ""),
        "status": str(run.get("status") or ""),
        "phase": str(run.get("phase") or "") or None,
        "total": total,
        "done": done,
        "percent": percent,
        "chunk_count": int(run.get("chunk_count") or 0) if run.get("chunk_count") is not None else None,
        "embedding_model": str(run.get("embedding_model") or "") or None,
        "embedding_dim": int(run.get("embedding_dim") or 0) or None,
        "is_stub": bool(run.get("is_stub")),
        "error_code": str(run.get("error_code") or "") or None,
        "error_message": ERROR_MESSAGES.get(str(run.get("error_code") or "")),
        "chunker_version": str(run.get("chunker_version") or "") or None,
        "clean_text_sha256": str(run.get("clean_text_sha256") or "") or None,
        "integrity": integrity,
        "warnings": warnings,
        "resumed_from": int(run.get("resumed_from") or 0) or None,
        "ready": str(run.get("status") or "") == "completed" and bool(integrity.get("ok")),
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at"),
        "elapsed_seconds": round(_elapsed_seconds(run, now or datetime.now(timezone.utc)), 1),
        "passages_per_second": rate,
        "eta_seconds": eta,
        "phase_detail": _phase_detail(run, done, total),
}