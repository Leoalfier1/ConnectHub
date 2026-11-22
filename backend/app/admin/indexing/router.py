from fastapi import APIRouter, Depends, Request

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.indexing import runner
from app.admin.indexing.config import max_passages
from app.admin.indexing.embedder import EmbeddingProblem
from app.admin.indexing.runner import IndexProblem
from app.admin.review.fingerprint import normalize_text
from app.admin.security import admin_http_exception, enforce_admin_rate_limit, require_admin

router = APIRouter(prefix="/api/admin", tags=["admin-indexing"])


def _problem(problem: IndexProblem):
    return admin_http_exception(problem.status_code, problem.code, problem.message)


def _parse_uuid(value: str) -> str:
    from uuid import UUID

    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise IndexProblem(400, "invalid_id", "Document ID must be a valid UUID.")


def _state_response(document: dict, run: dict | None, passages: int) -> dict:
    status = str((run or {}).get("status") or "idle")
    running = status == "running"
    extraction = repository_admin.get_source_extraction(str(document["id"]))
    completed = status == "completed"
    return {
        "document_id": str(document["id"]),
        "title": normalize_text(document.get("title")),
        "status": status,
        "can_start": str(document.get("status") or "") == "draft" and not running and extraction is not None,
        "can_cancel": running,
        "document_status": str(document.get("status") or ""),
        "document_updated_at": document.get("updated_at"),
        "extraction_available": extraction is not None,
        "passages_total": passages,
        "run": runner.public_run(run),
        "is_stub": bool((run or {}).get("is_stub")),
        "max_passages": max_passages(),
        "warnings": (
            ["Development test vectors in use. Not suitable for real retrieval."]
            if completed and (run or {}).get("is_stub")
            else []
        ),
    }


def _load_state(document_id: str) -> tuple[dict, dict | None, int]:
    document = repository_admin.get_source_document(document_id)
    if document is None:
        raise IndexProblem(404, "not_found", "Document not found.")
    state = runner.get_index_state(document_id)
    if state is None:
        raise IndexProblem(404, "not_found", "Document not found.")
    return state["document"], state["run"], int(state["passages"])


@router.get("/documents/{document_id}/index")
def get_index(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document_id = _parse_uuid(document_id)
        document, run, passages = _load_state(document_id)
        return _state_response(document, run, passages)
    except IndexProblem as problem:
        raise _problem(problem)


@router.post("/documents/{document_id}/index")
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
            normalize_text((repository_admin.get_source_document(document_id) or {}).get("title")),
            "Indexing started",
            request,
        )
        document, latest, passages = _load_state(document_id)
        return _state_response(document, latest or run, passages)
    except IndexProblem as problem:
        raise _problem(problem)
    except EmbeddingProblem as problem:
        raise admin_http_exception(409, problem.code, problem.message)


@router.post("/documents/{document_id}/index/cancel")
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
            normalize_text((repository_admin.get_source_document(document_id) or {}).get("title")),
            "Indexing cancelled",
            request,
        )
        document, latest, passages = _load_state(document_id)
        return _state_response(document, latest or run, passages)
    except IndexProblem as problem:
        raise _problem(problem)
