from datetime import datetime, timezone
from math import ceil
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.indexing.config import allow_self_approval
from app.admin.repository import service as repository_service
from app.admin.repository.audit import write_publication_audit
from app.admin.indexing.runner import public_run
from app.admin.review.checks import evaluate_submission
from app.admin.review.fields import (
    FieldProblem,
    build_decision_fields,
    build_review_fields,
    normalize_decision_fields,
)
from app.admin.review.fingerprint import normalize_text
from app.admin.review.pagerender import render_page
from app.admin.review.schemas import DecisionRequest, ReviewProblem, SubmitRequest
from app.admin.security import (
    admin_http_exception,
    enforce_admin_rate_limit,
    require_admin,
)
from app.admin.sources import metadata as source_metadata
from app.admin.sources.config import app_now

router = APIRouter(prefix="/api/admin", tags=["admin-review"])

NOTE_MAX = 2000
DECISION_ACTIONS = {
    "approved": ("document_approved", "Approved"),
    "changes_requested": ("document_changes_requested", "Changes requested"),
    "rejected": ("document_rejected", "Rejected"),
}


def _problem(problem: ReviewProblem):
    return admin_http_exception(
        problem.status_code,
        problem.code,
        problem.message,
        fields=problem.fields,
    )


def _parse_uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ReviewProblem(400, "invalid_id", "Document ID must be a valid UUID.")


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


def _clean_note(value: str | None) -> str | None:
    text = normalize_text(value)
    return text[:NOTE_MAX] if text else None


def _rpc_failure(exc: Exception, *, reviewing: bool = False) -> ReviewProblem:
    text = str(getattr(exc, "message", "") or exc)
    lowered = text.casefold()
    if "not_found" in lowered:
        return ReviewProblem(404, "not_found", "Document not found.")
    if "not_a_draft" in lowered:
        return ReviewProblem(409, "not_a_draft", "This document is no longer a draft.")
    if "not_pending" in lowered:
        return ReviewProblem(409, "not_pending", "This document is not waiting for review.")
    if "index_stale" in lowered:
        return ReviewProblem(409, "index_stale", "The document changed after indexing. Run indexing again.")
    if "index_incomplete" in lowered:
        return ReviewProblem(409, "index_incomplete", "Indexing is still running or did not finish. Run indexing again.")
    if "index_required" in lowered:
        return ReviewProblem(409, "index_required", "Run indexing before submitting for review.")
    if "submission_snapshot_missing" in lowered:
        return ReviewProblem(409, "submission_snapshot_missing", "The submitted index snapshot is missing. Re-index and submit again.")
    if "stale" in lowered:
        return ReviewProblem(409, "stale_document", "This document changed elsewhere. Reload and try again.")
    if "invalid_action" in lowered:
        return ReviewProblem(422, "invalid_action", "Choose a valid review decision.")
    if reviewing and "not_publishable" in lowered:
        return ReviewProblem(
            422,
            "checks_failed",
            "Its passages are out of date. Prepare them again.",
        )
    if reviewing and "conflict_in_batch" in lowered:
        return ReviewProblem(
            422,
            "checks_failed",
            repository_service.BLOCKER_MESSAGES["conflict_in_batch"],
        )
    return ReviewProblem(
        503,
        "database_unavailable",
        "The review workflow could not be completed. Please try again.",
    )


def _document_summary(document: dict, checks: dict, index_run: dict | None, submission: dict | None, chunks: list[dict]) -> dict:
    return {
        "document_id": str(document["id"]),
        "title": normalize_text(document.get("title")),
        "status": str(document.get("status") or ""),
        "wizard_step": int(document.get("wizard_step") or 0) or None,
        "updated_at": document.get("updated_at"),
        "doc_type": str(document.get("doc_type") or "pdf"),
        "doc_category": str(document.get("doc_category") or "") or None,
        "is_sample": bool(document.get("is_sample")),
        "passages": len(chunks),
        "page_count": int(document.get("page_count") or 0) or None,
        "checks": checks["checks"],
        "blocking": checks["blocking"],
        "errors": checks["errors"],
        "warnings": checks["warnings"],
        "fingerprint": checks["fingerprint"],
        "index": public_run(index_run),
        "submitted": submission is not None,
        "submitted_at": (submission or {}).get("created_at"),
        "submission_no": (submission or {}).get("submission_no"),
        "can_submit": str(document.get("status") or "") == "draft" and not checks["blocking"],
        "note_max_length": NOTE_MAX,
    }


def _blocker_text(item: dict) -> str:
    components = [str(value) for value in (item.get("components") or [])]
    if not components:
        return str(item.get("message") or "")
    return f"{item.get('message')} Affected: {', '.join(components)}."


def _evaluate_document(
    document_id: str,
    document: dict,
    chunks: list[dict],
    index_run: dict | None,
) -> dict:
    clean = repository_admin.get_document_clean_text(document_id) or {}
    canonical = repository_admin.get_source_document(document_id) or document
    return evaluate_submission(
      canonical,
      chunks,
      index_run,
      repository_admin.get_source_extraction(document_id),
      clean_text_sha256=str(clean.get("text_sha256") or "") or None,
    )


@router.get("/documents/{document_id}/submission")
def get_submission(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document_id = _parse_uuid(document_id)
        document = repository_admin.get_source_document(document_id)
        if document is None:
            raise ReviewProblem(404, "not_found", "Document not found.")
        chunks = repository_admin.get_document_chunks(document_id)
        index_run = repository_admin.get_latest_index_run(document_id)
        checks = _evaluate_document(document_id, document, chunks, index_run)
        submission = repository_admin.get_latest_submission(document_id)
        return _document_summary(document, checks, index_run, submission, chunks)
    except ReviewProblem as problem:
        raise _problem(problem)


@router.post("/documents/{document_id}/submit")
def submit_for_review(
    document_id: str,
    payload: SubmitRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document_id = _parse_uuid(document_id)
        document = repository_admin.get_source_document(document_id)
        if document is None:
            raise ReviewProblem(404, "not_found", "Document not found.")
        if str(document.get("status") or "") != "draft":
            raise ReviewProblem(409, "not_a_draft", "This document is no longer a draft.")
        if int(document.get("wizard_step") or 0) < 4:
            raise ReviewProblem(409, "metadata_required", "Save the source details before submitting.")

        expected = _parse_datetime(payload.expected_updated_at)
        current = _parse_datetime(document.get("updated_at"))
        if expected is None or current is None or expected != current:
            raise ReviewProblem(
                409,
                "stale_document",
                "This document changed elsewhere. Reload and try again.",
            )

        chunks = repository_admin.get_document_chunks(document_id)
        index_run = repository_admin.get_latest_index_run(document_id)
        checks = _evaluate_document(document_id, document, chunks, index_run)
        if checks["blocking"]:
            fields = {
                item["code"]: item["message"]
                for item in checks["checks"]
                if item["status"] == "error"
            }
            raise ReviewProblem(
                422,
                "submission_blocked",
                "Fix the blocking checks before submitting for review.",
                fields,
            )

        note = _clean_note(payload.note)
        run = index_run or {}
        index_run_id = str(run.get("id") or "") or None
        if str(run.get("status") or "") != "completed" or not index_run_id:
            raise ReviewProblem(422, "submission_blocked", "Fix the blocking checks before submitting for review.", fields={
                item["code"]: item["message"] for item in checks["checks"] if item["status"] == "error"
            })
        try:
            result = repository_admin.submit_document_for_review(
                document_id,
                str(admin.get("user_id") or "") or None,
                str(admin.get("full_name") or ""),
                note,
                checks["fingerprint"],
                current.isoformat(),
                index_run_id=index_run_id,
            )
        except Exception as exc:
            raise _rpc_failure(exc)

        submission_no = int(result.get("submission_no") or 0)
        write_audit(
            admin,
            "document_submitted",
            "document",
            document_id,
            normalize_text(document.get("title")),
            f"Submitted for review (submission {submission_no})",
            request,
        )
        updated = repository_admin.get_source_document(document_id) or document
        latest_submission = repository_admin.get_latest_submission(document_id)
        fresh_checks = _evaluate_document(document_id, updated, chunks, index_run)
        response = _document_summary(updated, fresh_checks, index_run, latest_submission, chunks)
        response["submitted_at"] = result.get("submitted_at") or response.get("submitted_at")
        response["submission_no"] = submission_no
        response["status"] = "pending"
        response["can_submit"] = False
        return response
    except ReviewProblem as problem:
        raise _problem(problem)


@router.get("/review/queue")
def review_queue(
    q: str = "",
    page: int = 1,
    page_size: int = 8,
    admin: dict = Depends(require_admin),
) -> dict:
    query = q.strip()
    if len(query) > 100:
        raise admin_http_exception(422, "invalid_query", "Search text must be 100 characters or fewer.")
    if page < 1:
        raise admin_http_exception(422, "invalid_query", "Page must be 1 or greater.")
    if page_size < 1 or page_size > 50:
        raise admin_http_exception(422, "invalid_query", "Page size must be between 1 and 50.")

    documents = repository_admin.list_pending_review_documents()
    lookups = repository_admin.get_document_lookups()
    services = {str(row["id"]): str(row.get("short_name") or row.get("name") or "") for row in lookups["services"]}
    submissions = repository_admin.get_submissions_for_documents([str(row["id"]) for row in documents])
    latest: dict[str, dict] = {}
    for row in submissions:
        key = str(row.get("document_id") or "")
        if key and key not in latest:
            latest[key] = row

    items: list[dict] = []
    needle = query.casefold()
    for document in documents:
        service_name = services.get(str(document.get("service_id") or ""), "")
        haystack = " ".join(
            [
                normalize_text(document.get("title")),
                normalize_text(document.get("office")),
                normalize_text(document.get("office_code")),
                service_name,
            ]
        ).casefold()
        if needle and needle not in haystack:
            continue
        submission = latest.get(str(document["id"])) or {}
        submitted_at = submission.get("created_at") or document.get("updated_at")
        waiting_days = None
        submitted_dt = _parse_datetime(submitted_at)
        if submitted_dt is not None:
            now = app_now()
            waiting_days = max(0, (now.date() - submitted_dt.astimezone(now.tzinfo).date()).days)
        items.append(
            {
                "id": str(document["id"]),
                "title": normalize_text(document.get("title")),
                "service_name": service_name,
                "office_code": str(document.get("office_code") or ""),
                "office_name": normalize_text(document.get("office")),
                "doc_category": str(document.get("doc_category") or "") or None,
                "is_sample": bool(document.get("is_sample")),
                "submitted_at": submitted_at,
                "submission_no": submission.get("submission_no"),
                "waiting_days": waiting_days,
            }
        )

    total = len(items)
    total_pages = max(1, ceil(total / page_size))
    start = (page - 1) * page_size
    return {
        "items": items[start:start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def _review_document(document_id: str) -> dict:
    document = repository_admin.get_review_document(document_id)
    if document is None:
        raise ReviewProblem(404, "not_found", "Document not found.")
    if str(document.get("status") or "") != "pending":
        raise ReviewProblem(409, "not_pending", "This document is not waiting for review.")
    return document


def _ocr_summary(document_id: str) -> dict | None:
    try:
        extraction = repository_admin.get_source_extraction(document_id)
    except Exception:
        return None
    if not extraction or not extraction.get("ocr_used"):
        return None
    verified_by = str(extraction.get("ocr_verified_by") or "") or None
    verified_by_name = verified_by
    if verified_by:
        try:
            profile = repository_admin.get_admin_profile(verified_by)
            if profile:
                verified_by_name = str(profile.get("full_name") or profile.get("email") or verified_by)
        except Exception:
            pass
    return {
        "used": True,
        "confidence": extraction.get("ocr_confidence"),
        "engine": extraction.get("ocr_engine"),
        "verified": bool(extraction.get("ocr_verified_at")),
        "verified_at": extraction.get("ocr_verified_at"),
        "verified_by": verified_by,
        "verified_by_name": verified_by_name,
        "low_confidence_pages": extraction.get("low_confidence_pages") or [],
    }


def _extraction_summary(document_id: str) -> dict | None:
    try:
        extraction = repository_admin.get_source_extraction(document_id)
        revisions = repository_admin.list_extraction_revisions(document_id)
    except Exception:
        return None
    if not extraction:
        return None
    report = extraction.get("quality") or {}
    confirmed_by_name = str(report.get("confirmed_by_name") or "") or None
    if not confirmed_by_name and extraction.get("confirmed_by"):
        try:
            profile = repository_admin.get_admin_profile(str(extraction["confirmed_by"]))
            if profile:
                confirmed_by_name = str(profile.get("full_name") or profile.get("email") or "")
        except Exception:
            pass
    return {
        "revision": int(extraction.get("revision") or 1),
        "edited": bool(extraction.get("edited")),
        "edited_by": str((revisions[0] if revisions else {}).get("changed_by_name") or "") or None,
        "edited_at": (revisions[0] if revisions else {}).get("created_at"),
        "confirmed_by": str(extraction.get("confirmed_by") or "") or None,
        "confirmed_by_name": confirmed_by_name,
        "confirmed_at": extraction.get("confirmed_at"),
        "needs_confirmation": bool(extraction.get("needs_confirmation") or report.get("needs_confirmation")),
        "quality_score": extraction.get("quality_score"),
        "issues": extraction.get("issues") or [],
        "extractor_version": str(extraction.get("extractor_version") or "") or None,
    }


@router.get("/review/{document_id}")
def review_detail(document_id: str, admin: dict = Depends(require_admin)) -> dict:
    try:
        document_id = _parse_uuid(document_id)
        document = _review_document(document_id)
        ocr = _ocr_summary(document_id)
        extraction_summary = _extraction_summary(document_id)
        extraction = repository_admin.get_source_extraction(document_id)
        chunks = repository_admin.get_document_chunks(document_id)
        index_run = repository_admin.get_latest_index_run(document_id)
        checks = _evaluate_document(document_id, document, chunks, index_run)
        approval_blockers = repository_service.approval_blockers(document, chunks, index_run)
        stored_fields = repository_admin.get_admin_document_fields(document_id)
        fields = build_review_fields(document, chunks, stored_fields)
        field_status = dict(document.get("field_status") or {})
        revision = source_metadata.extraction_revision(extraction)
        stored_suggestions = source_metadata.stored_suggestions(document_id, revision)
        reviews = repository_admin.get_document_reviews(document_id)
        submission = next((row for row in reviews if row.get("action") == "submitted"), None)
        service = repository_admin.get_service_record(str(document.get("service_id") or "")) if document.get("service_id") else None
        creator = str(document.get("created_by") or "")
        same_actor = bool(creator) and creator == str(admin.get("user_id") or "")
        return {
            "document": {
                "id": str(document["id"]),
                "title": normalize_text(document.get("title")),
                "doc_type": str(document.get("doc_type") or "pdf"),
                "source_format": str(document.get("source_format") or document.get("doc_type") or "pdf"),
                "mime_type": str(document.get("mime_type") or ""),
            "ocr": ocr,
            "extraction": extraction_summary,
            "status": str(document.get("status") or ""),

                "service_id": str(document.get("service_id") or "") or None,
                "service_name": str((service or {}).get("name") or ""),
                "office_code": str(document.get("office_code") or ""),
                "office_name": normalize_text(document.get("office")),
                "doc_category": str(document.get("doc_category") or "") or None,
                "document_date": str(document.get("document_date") or "")[:10] or None,
                "effective_date": str(document.get("effective_date") or "")[:10] or None,
                "validity_until": str(document.get("validity_until") or "")[:10] or None,
                "source_url": str(document.get("source_url") or "") or None,
                "is_sample": bool(document.get("is_sample")),
                "page_count": int(document.get("page_count") or 0) or None,
                "has_original_file": bool(document.get("file_path")),
                "created_by": creator or None,
                "created_at": document.get("created_at"),
                "updated_at": document.get("updated_at"),
            },
            "submission": {
                "submission_no": (submission or {}).get("submission_no"),
                "submitted_at": (submission or {}).get("created_at"),
                "actor_name": (submission or {}).get("actor_name"),
                "note": (submission or {}).get("note"),
            } if submission else None,
            "index": public_run(index_run),
            "chunker_version": (index_run or {}).get("chunker_version"),
            "integrity": (index_run or {}).get("integrity") or {},
            "field_evidence": {
                str(item.get("key") or ""): {
                    "evidence_chunk_id": item.get("evidence_chunk_id"),
                    "citation": item.get("citation"),
                    "status": item.get("status"),
                }
                for item in fields
            },
            "checks": checks["checks"],
            "blocking": checks["blocking"],
            "approval_blockers": approval_blockers,
            "errors": checks["errors"],
            "warnings": checks["warnings"],
            "fingerprint": checks["fingerprint"],
            "fields": fields,
            "field_status": field_status,
            "field_suggestions": source_metadata.stored_suggestion_api(stored_suggestions, field_status),
            "suggestions_stale": source_metadata.suggestions_stale(document, extraction),
            "passages_total": len(chunks),
            "history": [
                {
                    "id": str(row.get("id") or ""),
                    "action": str(row.get("action") or ""),
                    "submission_no": int(row.get("submission_no") or 0),
                    "actor_name": str(row.get("actor_name") or ""),
                    "note": str(row.get("note") or "") or None,
                    "created_at": row.get("created_at"),
                }
                for row in reviews
            ],
            "self_approval": {
                "same_actor": same_actor,
                "allowed": allow_self_approval() or not same_actor,
            },
        }
    except ReviewProblem as problem:
        raise _problem(problem)


@router.get("/review/{document_id}/passages")
def review_passages(
    document_id: str,
    q: str = "",
    page: int = 1,
    page_size: int = 20,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        document_id = _parse_uuid(document_id)
        _review_document(document_id)
        if len(q.strip()) > 100:
            raise ReviewProblem(422, "invalid_query", "Search text must be 100 characters or fewer.")
        if page < 1:
            raise ReviewProblem(422, "invalid_query", "Page must be 1 or greater.")
        if page_size < 1 or page_size > 50:
            raise ReviewProblem(422, "invalid_query", "Page size must be between 1 and 50.")
        chunks = repository_admin.get_document_chunks(document_id)
        needle = q.strip().casefold()
        if needle:
            chunks = [
                chunk
                for chunk in chunks
                if needle in normalize_text(chunk.get("content")).casefold()
                or needle in normalize_text(chunk.get("section")).casefold()
            ]
        total = len(chunks)
        total_pages = max(1, ceil(total / page_size))
        start = (page - 1) * page_size
        items = []
        for chunk in chunks[start:start + page_size]:
            content = normalize_text(chunk.get("content"))
            items.append(
                {
                    "id": str(chunk.get("id") or ""),
                    "position": int(chunk.get("position") or 0),
                    "section": str(chunk.get("section") or "") or None,
                    "page_number": int(chunk.get("page_number") or 1),
                    "content": content,
                    "char_count": int(chunk.get("char_count") or len(content)),
                    "chunker_version": chunk.get("chunker_version"),
                    "field_keys": list(chunk.get("field_keys") or []),
                    "kind": (chunk.get("quality") or {}).get("kind") if isinstance(chunk.get("quality"), dict) else None,
                    "char_start": chunk.get("char_start"),
                    "char_end": chunk.get("char_end"),
                }
            )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }
    except ReviewProblem as problem:
        raise _problem(problem)


@router.get("/review/{document_id}/page/{page_number}")
def review_page(
    document_id: str,
    page_number: int,
    admin: dict = Depends(require_admin),
):
    try:
        enforce_admin_rate_limit(admin, "page")
        document_id = _parse_uuid(document_id)
        document = _review_document(document_id)
        image = render_page(str(document.get("file_path") or "") or None, page_number)
        return Response(
            content=image,
            media_type="image/png",
            headers={
                "Content-Disposition": f'inline; filename="page-{page_number}.png"',
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "sandbox",
                "Cache-Control": "no-store",
            },
        )
    except ReviewProblem as problem:
        raise _problem(problem)


@router.post("/review/{document_id}/decide")
def decide_review(
    document_id: str,
    payload: DecisionRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    try:
        enforce_admin_rate_limit(admin, "decision")
        document_id = _parse_uuid(document_id)
        document = _review_document(document_id)

        expected = _parse_datetime(payload.expected_updated_at)
        current = _parse_datetime(document.get("updated_at"))
        if expected is None or current is None or expected != current:
            raise ReviewProblem(409, "stale_document", "This document changed elsewhere. Reload and try again.")

        note = _clean_note(payload.note)
        if payload.action in {"changes_requested", "rejected"} and (note is None or len(note) < 5):
            raise ReviewProblem(422, "note_required", "Add a note explaining this decision.")

        ocr = _ocr_summary(document_id)
        if payload.action == "approved" and ocr and not ocr["verified"]:
            raise ReviewProblem(
                422,
                "ocr_not_verified",
                "Confirm that the OCR text matches the pages before approving this document.",
                {"ocr_verified": "Confirm that the OCR text matches the pages before approving."},
            )

        chunks = repository_admin.get_document_chunks(document_id)
        index_run = repository_admin.get_latest_index_run(document_id)
        checks = _evaluate_document(document_id, document, chunks, index_run)
        if payload.action == "approved":
            blockers = repository_service.approval_blockers(document, chunks, index_run)
            if blockers:
                fields = {item["code"]: item["message"] for item in blockers}
                raise ReviewProblem(
                    422,
                    "checks_failed",
                    "; ".join(_blocker_text(item) for item in blockers),
                    fields,
                )
        if payload.action == "approved" and checks["blocking"]:
            fields = {
                item["code"]: item["message"]
                for item in checks["checks"]
                if item["status"] == "error"
            }
            raise ReviewProblem(
                422,
                "review_blocked",
                "Fix the blocking checks before approving this document.",
                fields,
            )

        same_actor = str(document.get("created_by") or "") == str(admin.get("user_id") or "")
        if payload.action == "approved" and same_actor and not allow_self_approval():
            raise ReviewProblem(
                403,
                "self_approval_disabled",
                "You cannot approve your own submission in this environment.",
            )

        raw_fields = [item.model_dump() for item in payload.fields] if payload.fields else None
        if payload.action == "approved":
            stored_fields = repository_admin.get_admin_document_fields(document_id)
            effective_fields = build_decision_fields(
                document,
                chunks,
                stored_fields,
                raw_fields,
            )
        else:
            effective_fields = raw_fields
        try:
            decision_fields = normalize_decision_fields(
                effective_fields,
                chunks,
                str(document.get("service_id") or "") or None,
            )
        except FieldProblem as problem:
            raise ReviewProblem(422, "validation_failed", problem.message, {problem.field: problem.message} if problem.field else None)

        try:
            result = repository_admin.decide_document_review(
                document_id,
                payload.action,
                str(admin.get("user_id") or "") or None,
                str(admin.get("full_name") or ""),
                note,
                current.isoformat(),
                decision_fields,
            )
        except Exception as exc:
            raise _rpc_failure(exc, reviewing=True)

        action, label = DECISION_ACTIONS[payload.action]
        write_audit(
            admin,
            action,
            "document",
            document_id,
            normalize_text(document.get("title")),
            f"{label} (submission {int(result.get('submission_no') or 0)})",
            request,
        )
        published = payload.action == "approved" and bool(result.get("published"))
        if published:
            from app.services import repository

            repository.clear_repository_caches()
            publication = dict(result.get("publication") or {})
            version = {
                "id": str(publication.get("version_id") or ""),
                "label": str(publication.get("label") or result.get("version_label") or ""),
                "new_passages": publication.get("new_passages"),
                "retired_passages": publication.get("retired_passages"),
                "sources": publication.get("sources"),
                "items": publication.get("items") or [],
            }
            write_publication_audit(admin, publication, version, request)
        return {
            "status": str(result.get("status") or ""),
            "submission_no": int(result.get("submission_no") or 0),
            "published": published,
            "version_label": str(result.get("version_label") or "") if published else None,
            "published_at": result.get("published_at") if published else None,
            "message": f"Document {label.lower()}.",
        }
    except ReviewProblem as problem:
        raise _problem(problem)
