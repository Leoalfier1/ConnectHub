import asyncio
import json
import threading
import time
import uuid
from collections import defaultdict

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.indexing import runner
from app.admin.indexing.config import max_passages
from app.admin.indexing.embedder import EmbeddingProblem
from app.admin.indexing.runner import IndexProblem
from app.admin.review.fingerprint import evaluate_index_freshness, normalize_text
from app.admin.security import admin_http_exception, enforce_admin_rate_limit, require_admin

router = APIRouter(prefix="/api/admin", tags=["admin-indexing"])

STREAM_POLL_SECONDS = 1.0
STREAM_KEEPALIVE_SECONDS = 15
STREAM_MAX_SECONDS = 30 * 60
MAX_STREAMS_PER_ADMIN = 3
TERMINAL_STATUSES = {"completed", "failed", "cancelled", "idle"}
_stream_lock = threading.Lock()
_active_streams: dict[str, set[str]] = defaultdict(set)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _problem(problem: IndexProblem):
    return admin_http_exception(problem.status_code, problem.code, problem.message)


def _parse_uuid(value: str) -> str:
    from uuid import UUID

    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise IndexProblem(400, "invalid_id", "Document ID must be a valid UUID.")


def _admin_key(admin: dict) -> str:
    return str(admin.get("user_id") or admin.get("email") or "anonymous")


def _document_title(document_id: str) -> str:
    return normalize_text((repository_admin.get_source_document(document_id) or {}).get("title"))


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


def _state_response(document: dict, run: dict | None, passages: int) -> dict:
    document_id = str(document["id"])
    status = str((run or {}).get("status") or "idle")
    running = status == "running"
    completed = status == "completed"
    document_status = str(document.get("status") or "")
    extraction = repository_admin.get_source_extraction(document_id)

    # While a run is in progress, skip the heavy lookups (chunks, clean text,
    # freshness). They are only meaningful once the run has finished.
    if running:
        stale = False
        stale_components: list[str] = []
        clean_text_stale = False
    else:
        chunks = repository_admin.get_document_chunks(document_id)
        clean = repository_admin.get_document_clean_text(document_id) or {}
        clean_sha = (
            str(clean.get("text_sha256") or document.get("clean_text_sha256") or "") or None
        )
        freshness = evaluate_index_freshness(
            document,
            chunks,
            extraction=extraction,
            index_run=run,
            clean_text_sha256=clean_sha,
        )
        stale = bool(freshness["stale"])
        stale_components = list(freshness["stale_components"])
        clean_text_stale = bool(freshness["clean_text_stale"])

    public = runner.public_run(run)
    integrity = (public or {}).get("integrity") or {}
    failed = [str(key) for key in (integrity.get("failed") or [])]

    if extraction is None:
        reason_code = "extraction_required"
    elif not extraction.get("confirmed_at"):
        reason_code = "extraction_not_confirmed"
    elif run is None:
        reason_code = "index_missing"
    elif running:
        reason_code = "index_running"
    elif status in {"failed", "cancelled"}:
        reason_code = str(run.get("error_code") or "index_failed")
    elif not completed:
        reason_code = "index_missing"
    elif clean_text_stale or stale:
        reason_code = "index_stale"
    elif integrity and not integrity.get("ok", True):
        reason_code = "coverage_failed" if "coverage" in failed else "integrity_failed"
    elif not passages:
        reason_code = "no_passages"
    else:
        reason_code = "ready"

    # Anything the Start button cannot do yet, explained for the UI.
    start_blocker = None
    if extraction is None:
        start_blocker = "extraction_required"
    elif not extraction.get("confirmed_at"):
        start_blocker = "extraction_not_confirmed"
    elif int(document.get("wizard_step") or 1) < 4:
        start_blocker = "metadata_required"

    # Allow Start for any draft (first run, retry, re-run) or a pending
    # document being re-indexed from review. start_index() performs the real
    # validation and returns a readable error if something is missing.
    can_start = (
        not running
        and extraction is not None
        and document_status in {"draft", "pending"}
    )

    warnings: list[str] = []
    if stale:
        warnings.append(
            "The source or extraction changed after indexing. Re-run indexing to refresh passages."
        )
    if clean_text_stale:
        warnings.append("The cleaned source text changed after indexing. Re-run indexing.")
    if completed and integrity and not integrity.get("ok", True):
        warnings.append(
            "Index integrity checks failed" + (f": {', '.join(failed)}." if failed else ".")
        )
    if completed and (run or {}).get("is_stub"):
        warnings.append("Development test vectors in use. Not suitable for real retrieval.")

    return {
        "document_id": document_id,
        "title": normalize_text(document.get("title")),
        "status": status,
        "can_start": can_start,
        "can_reindex": can_start,
        "start_blocker": start_blocker,
        "can_cancel": running,
        "document_status": document_status,
        "stale": stale,
        "stale_components": stale_components,
        "clean_text_stale": clean_text_stale,
        "reason_code": reason_code,
        "fresh": reason_code == "ready",
        "continue_allowed": reason_code == "ready",
        "document_updated_at": document.get("updated_at"),
        "extraction_available": extraction is not None,
        "passages_total": passages,
        "chunker_version": (run or {}).get("chunker_version"),
        "run": public,
        "integrity": integrity,
        "focus": integrity.get("focus") if isinstance(integrity, dict) else None,
        "ready": bool((public or {}).get("ready")),
        "is_stub": bool((run or {}).get("is_stub")),
        "max_passages": max_passages(),
        "warnings": warnings,
    }


def _load_state(document_id: str) -> tuple[dict, dict | None, int]:
    state = runner.get_index_state(document_id)
    if state is None:
        raise IndexProblem(404, "not_found", "Document not found.")
    return state["document"], state["run"], int(state["passages"])


def _snapshot(document_id: str) -> dict:
    document, run, passages = _load_state(document_id)
    return _state_response(document, run, passages)


# ---------------------------------------------------------------------------
# Streaming
# ---------------------------------------------------------------------------


def _sse(event: str, data: dict) -> str:
    payload = json.dumps(data, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def _keepalive() -> str:
    return ": keepalive\nevent: keepalive\ndata: {}\n\n"


def _state_signature(state: dict) -> tuple:
    run = state.get("run") or {}
    return (
        str(state.get("status") or ""),
        str(run.get("phase") or "") or None,
        int(run.get("done") or 0),
        int(run.get("total") or 0),
        int(float(run.get("elapsed_seconds") or 0)),
    )


async def _stream_events(document_id: str, request: Request):
    began = time.monotonic()
    last_keepalive = began
    signature: tuple | None = None
    while True:
        if await request.is_disconnected():
            break
        if time.monotonic() - began >= STREAM_MAX_SECONDS:
            yield _sse("end", {})
            break
        try:
            # Database calls are blocking: run them off the event loop so the
            # rest of the API (including public /ask) stays responsive.
            state = await asyncio.to_thread(_snapshot, document_id)
        except IndexProblem:
            yield _sse("end", {})
            break

        current = _state_signature(state)
        if signature is None or current != signature:
            signature = current
            yield _sse("progress", state)

        if str(state.get("status") or "") in TERMINAL_STATUSES:
            yield _sse("end", {})
            break

        now = time.monotonic()
        if now - last_keepalive >= STREAM_KEEPALIVE_SECONDS:
            yield _keepalive()
            last_keepalive = now
        await asyncio.sleep(STREAM_POLL_SECONDS)


@router.get("/sources/{document_id}/index/stream")
async def stream_index(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> StreamingResponse:
    try:
        document_id = _parse_uuid(document_id)
    except IndexProblem as problem:
        raise _problem(problem)
    key = _admin_key(admin)
    token = uuid.uuid4().hex
    with _stream_lock:
        if len(_active_streams[key]) >= MAX_STREAMS_PER_ADMIN:
            raise admin_http_exception(
                429, "too_many_streams", "Too many streams. Please try again later."
            )
        _active_streams[key].add(token)

    async def events():
        try:
            async for chunk in _stream_events(document_id, request):
                yield chunk
        finally:
            with _stream_lock:
                _active_streams[key].discard(token)
                if not _active_streams[key]:
                    _active_streams.pop(key, None)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ---------------------------------------------------------------------------
# Read endpoints
# ---------------------------------------------------------------------------


@router.get("/documents/{document_id}/index")
@router.get("/sources/{document_id}/index")
@router.get("/review/{document_id}/index")
def get_index(
    document_id: str,
    response: Response,
    admin: dict = Depends(require_admin),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        document_id = _parse_uuid(document_id)
        return _snapshot(document_id)
    except IndexProblem as problem:
        raise _problem(problem)


@router.get("/documents/{document_id}/index/integrity")
@router.get("/sources/{document_id}/index/integrity")
@router.get("/review/{document_id}/index/integrity")
def get_index_integrity(
    document_id: str,
    response: Response,
    admin: dict = Depends(require_admin),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        document_id = _parse_uuid(document_id)
        document = repository_admin.get_source_document(document_id)
        if document is None:
            raise IndexProblem(404, "not_found", "Document not found.")
        run = repository_admin.get_latest_index_run(document_id)
        run_id = str((run or {}).get("id") or "") or None
        checks = repository_admin.get_index_integrity_checks(document_id, run_id)
        clean = repository_admin.get_document_clean_text(document_id) or {}
        current_hash = str(clean.get("text_sha256") or "") or None
        run_hash = str((run or {}).get("clean_text_sha256") or "") or None
        integrity = (run or {}).get("integrity")
        if not isinstance(integrity, dict):
            integrity = {}
        return {
            "document_id": document_id,
            "run_id": run_id,
            "chunker_version": (run or {}).get("chunker_version"),
            "clean_text_sha256": run_hash,
            "current_clean_text_sha256": current_hash,
            "clean_text_stale": bool(run_hash and current_hash and run_hash != current_hash),
            "integrity": integrity,
            "checks": checks,
        }
    except IndexProblem as problem:
        raise _problem(problem)


@router.get("/documents/{document_id}/chunks")
@router.get("/sources/{document_id}/chunks")
@router.get("/review/{document_id}/chunks")
def get_index_chunks(
    document_id: str,
    response: Response,
    q: str = "",
    page: int = 1,
    page_size: int = 20,
    admin: dict = Depends(require_admin),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        document_id = _parse_uuid(document_id)
        document = repository_admin.get_source_document(document_id)
        if document is None:
            raise IndexProblem(404, "not_found", "Document not found.")
        if len(q.strip()) > 100:
            raise IndexProblem(422, "invalid_query", "Search text must be 100 characters or fewer.")
        if page < 1:
            raise IndexProblem(422, "invalid_query", "Page must be 1 or greater.")
        if page_size < 1 or page_size > 50:
            raise IndexProblem(422, "invalid_query", "Page size must be between 1 and 50.")

        # with_vectors=True is needed only to report has_embedding.
        chunks = repository_admin.get_document_chunks(document_id, with_vectors=True)
        needle = q.strip().casefold()
        if needle:
            chunks = [
                chunk
                for chunk in chunks
                if needle in normalize_text(chunk.get("content")).casefold()
                or needle in normalize_text(chunk.get("section")).casefold()
            ]
        total = len(chunks)
        total_pages = max(1, (total + page_size - 1) // page_size)
        start = (page - 1) * page_size
        items = []
        for chunk in chunks[start:start + page_size]:
            content = normalize_text(chunk.get("content"))
            metadata = chunk.get("metadata") if isinstance(chunk.get("metadata"), dict) else {}
            quality = chunk.get("quality") if isinstance(chunk.get("quality"), dict) else {}
            items.append(
                {
                    "id": str(chunk.get("id") or ""),
                    "position": int(chunk.get("position") or 0),
                    "section": str(chunk.get("section") or "") or None,
                    "page_number": int(chunk.get("page_number") or 1),
                    "page_start": metadata.get("page_start"),
                    "page_end": metadata.get("page_end"),
                    "content": content,
                    "char_count": int(chunk.get("char_count") or len(content)),
                    "char_start": chunk.get("char_start"),
                    "char_end": chunk.get("char_end"),
                    "token_count": chunk.get("token_count"),
                    "chunker_version": chunk.get("chunker_version"),
                    "extraction_revision": chunk.get("extraction_revision"),
                    "field_keys": list(chunk.get("field_keys") or []),
                    "kind": quality.get("kind") or metadata.get("kind"),
                    "labelled_fact": bool(quality.get("labelled_fact")),
                    "block_ids": list(chunk.get("block_ids") or []),
                    "has_embedding": bool(chunk.get("embedding")),
                }
            )
        return {
            "document_id": document_id,
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }
    except IndexProblem as problem:
        raise _problem(problem)


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------


@router.post("/documents/{document_id}/index")
@router.post("/sources/{document_id}/index")
def start_index(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        enforce_admin_rate_limit(admin, "index")
        document_id = _parse_uuid(document_id)
        run = runner.start_index(document_id, admin)
        write_audit(
            admin,
            "document_index_started",
            "document",
            document_id,
            _document_title(document_id),
            "Indexing started",
            request,
        )
        document, latest, passages = _load_state(document_id)
        return _state_response(document, latest or run, passages)
    except IndexProblem as problem:
        raise _problem(problem)
    except EmbeddingProblem as problem:
        raise admin_http_exception(409, problem.code, problem.message)


@router.post("/review/{document_id}/reindex")
@router.post("/review/{document_id}/index")
def reindex_review(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        enforce_admin_rate_limit(admin, "index")
        document_id = _parse_uuid(document_id)
        run = runner.start_review_index(document_id, admin)
        write_audit(
            admin,
            "document_index_started",
            "document",
            document_id,
            _document_title(document_id),
            "Indexing restarted from review",
            request,
        )
        document, latest, passages = _load_state(document_id)
        return _state_response(document, latest or run, passages)
    except IndexProblem as problem:
        raise _problem(problem)
    except EmbeddingProblem as problem:
        raise admin_http_exception(409, problem.code, problem.message)


@router.post("/documents/{document_id}/index/cancel")
@router.post("/sources/{document_id}/index/cancel")
@router.post("/review/{document_id}/index/cancel")
def cancel_index(
    document_id: str,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document_id = _parse_uuid(document_id)
        run = runner.cancel_index(document_id)
        write_audit(
            admin,
            "document_index_cancelled",
            "document",
            document_id,
            _document_title(document_id),
            "Indexing cancelled",
            request,
        )
        document, latest, passages = _load_state(document_id)
        return _state_response(document, latest or run, passages)
    except IndexProblem as problem:
        raise _problem(problem)