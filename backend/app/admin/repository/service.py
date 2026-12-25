import logging
import os

from app.admin import repository_admin
from app.admin.repository.formatting import publication_summary
from app.admin.repository.plan import BLOCKER_MESSAGES, build_plan
from app.admin.review.fingerprint import evaluate_index_freshness
from app.admin.sources.config import app_now

logger = logging.getLogger(__name__)

HEALTH_CHECKS = (
    ("passages_present", "published_without_passages", "Every published source has evidence passages."),
    ("vectors_present", "unembedded", "Passages have vectors."),
    ("vector_dimension", "wrong_dimension", "Vectors have the expected size."),
    ("no_duplicates", "duplicate_published", "No two published sources replace each other."),
    ("validity", "expired_published", "No published source is past its validity period."),
)


class PublishRefused(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _today():
    return app_now().date()


def _rpc_error(exc: Exception) -> PublishRefused:
    text = str(getattr(exc, "message", "") or exc).casefold()
    if "plan_changed" in text:
        return PublishRefused(
            409, "plan_changed", "The list of updates changed. Review the new summary and confirm again."
        )
    if "nothing_to_publish" in text:
        return PublishRefused(409, "nothing_to_publish", "There are no approved updates to publish.")
    if "not_publishable" in text:
        return PublishRefused(
            409, "not_publishable", "A source can no longer be published. Review the updated summary."
        )
    if "conflict_in_batch" in text:
        return PublishRefused(
            409,
            "conflict_in_batch",
            "Two approved sources would replace the same published source. Review the updated summary.",
        )
    return PublishRefused(
        500,
        "publish_failed",
        "The update could not be completed. The current repository is still live.",
    )


def build_repository_plan(
    extra_document: dict | None = None,
    extra_chunks: list[dict] | None = None,
    extra_run: dict | None = None,
) -> dict:
    live_row = repository_admin.get_live_repository_version()
    counts = repository_admin.get_repository_counts(_today())
    live_for_plan = None
    if live_row is not None:
        live_for_plan = dict(live_row)
        live_for_plan["passages"] = counts["passages"]
        live_for_plan["sources"] = counts["sources"]
    candidates, published = repository_admin.get_repository_plan_documents()
    candidates = [dict(document) for document in candidates]
    extra_id = str((extra_document or {}).get("id") or "")
    if extra_document is not None and extra_id:
        candidates.append(dict(extra_document))
    all_document_ids = [
        str(document.get("id") or "") for document in candidates + published
    ]
    candidate_ids = [str(document.get("id") or "") for document in candidates]
    chunks, missing_vectors = repository_admin.get_repository_chunks(all_document_ids)
    runs = repository_admin.get_repository_index_runs(candidate_ids)
    if extra_document is not None and extra_id:
        extra_passages = [dict(chunk) for chunk in (extra_chunks or [])]
        chunks[extra_id] = extra_passages
        if extra_run is not None:
            runs[extra_id] = dict(extra_run)
    passage_counts: dict[str, int] = {}
    for document in candidates + published:
        document_id = str(document.get("id") or "")
        passage_counts[document_id] = len(chunks.get(document_id, []))
    for document in candidates:
        document_id = str(document.get("id") or "")
        document_chunks = chunks.get(document_id, [])
        document["passages"] = passage_counts[document_id]
        document["has_unembedded_chunks"] = document_id in missing_vectors
        extraction = repository_admin.get_source_extraction(document_id)
        clean = repository_admin.get_document_clean_text(document_id) or {}
        document["clean_text_sha256"] = str(clean.get("text_sha256") or "") or document.get("clean_text_sha256")
        index_run = runs.get(document_id)
        canonical = dict(repository_admin.get_source_document(document_id) or document)
        freshness = evaluate_index_freshness(
            canonical,
            document_chunks,
            extraction=extraction,
            index_run=index_run,
            clean_text_sha256=document.get("clean_text_sha256"),
        )
        document["current_fingerprint"] = freshness["fingerprint"]
        document["stale_components"] = freshness["stale_components"]
        document["latest_index_run"] = index_run
    app_env = os.environ.get("APP_ENV", "production")
    return build_plan(
        live_for_plan,
        candidates,
        published,
        passage_counts,
        _today(),
        app_env,
    )


def approval_blockers(document: dict, chunks: list[dict], index_run: dict | None) -> list[dict]:
    document_id = str(document.get("id") or "")
    canonical = repository_admin.get_source_document(document_id) or document
    plan = build_repository_plan(
        extra_document=canonical,
        extra_chunks=chunks,
        extra_run=index_run,
    )
    document_id = str(document.get("id") or "")
    for item in plan["items"]:
        if item["id"] == document_id:
            return list(item["blockers"])
    return []


def get_overview() -> dict:
    today = _today()
    live_row = repository_admin.get_live_repository_version()
    counts = repository_admin.get_repository_counts(today)
    health_counts = repository_admin.get_repository_health(today)
    checks = [
        {
            "key": key,
            "ok": int(health_counts.get(source, 0) or 0) == 0,
            "message": message,
        }
        for key, source, message in HEALTH_CHECKS
    ]
    live = None
    if live_row is not None:
        live = {
            "id": str(live_row["id"]),
            "label": str(live_row.get("label") or ""),
            "published_at": live_row.get("published_at"),
            "published_by_name": str(live_row.get("published_by_name") or "") or None,
            "passages": counts["passages"],
            "sources": counts["sources"],
            "is_demo": bool(live_row.get("is_demo")),
        }
    drift = {"changed": False, "passages_delta": None, "sources_delta": None}
    if live_row is not None:
        passage_delta = counts["passages"] - int(live_row.get("passages_count") or 0)
        source_delta = counts["sources"] - int(live_row.get("sources_count") or 0)
        drift = {
            "changed": passage_delta != 0 or source_delta != 0,
            "passages_delta": passage_delta,
            "sources_delta": source_delta,
        }
    history_rows, history_total = repository_admin.get_repository_versions(5, 0)
    history = [_history_item(row, live_row) for row in history_rows]
    return {
        "live": live,
        "health": {
            "status": "healthy" if all(check["ok"] for check in checks) else "attention",
            "checks": checks,
        },
        "drift": drift,
        "plan": build_repository_plan(),
        "history": history,
        "history_total": history_total,
        "has_sample_data": repository_admin.repository_has_sample_data(),
    }


def _history_item(row: dict, live_row: dict | None) -> dict:
    live_id = str(live_row["id"]) if live_row is not None else ""
    return {
        "id": str(row["id"]),
        "label": str(row.get("label") or ""),
        "published_at": row.get("published_at"),
        "passages": int(row.get("passages_count") or 0),
        "sources": int(row.get("sources_count") or 0),
        "summary": str(row.get("summary") or "") or None,
        "is_live": bool(live_id) and str(row["id"]) == live_id,
    }


def get_history(offset: int, limit: int) -> dict:
    live_row = repository_admin.get_live_repository_version()
    rows, total = repository_admin.get_repository_versions(limit, offset)
    return {
        "items": [_history_item(row, live_row) for row in rows],
        "total": total,
    }


def get_version(version_id: str) -> dict | None:
    return repository_admin.get_repository_version(version_id)


def publish_repository(plan_token: str, request_id: str, admin: dict) -> dict:
    existing = repository_admin.get_repository_version_by_request_id(str(request_id))
    if existing is not None:
        return {
            "version": existing,
            "already_applied": True,
            "publication": {
                "version_id": existing["id"],
                "label": existing.get("label"),
                "published_at": existing.get("published_at"),
                "new_passages": existing.get("new_passages"),
                "retired_passages": existing.get("retired_passages"),
                "sources": existing.get("sources"),
                "items": existing.get("items") or [],
            },
        }
    plan = build_repository_plan()
    if plan["plan_token"] != plan_token:
        raise PublishRefused(
            409, "plan_changed", "The list of updates changed. Review the new summary and confirm again."
        )
    if plan["ready_count"] == 0:
        blocked = [item for item in plan["items"] if item["blockers"]]
        if blocked:
            blocker = blocked[0]["blockers"][0]
            raise PublishRefused(409, str(blocker["code"]), str(blocker["message"]))
        raise PublishRefused(409, "nothing_to_publish", "There are no approved updates to publish.")
    ready_items = [item for item in plan["items"] if item["ready"]]
    live_row = repository_admin.get_live_repository_version()
    params = {
        "p_admin_id": str(admin.get("user_id") or "") or None,
        "p_admin_name": str(admin.get("full_name") or ""),
        "p_items": [
            {"id": item["id"], "expected_updated_at": item["updated_at"]}
            for item in ready_items
        ],
        "p_expected_live": str(live_row["id"]) if live_row is not None else None,
        "p_request_id": str(request_id),
        "p_today": str(_today()),
        "p_summary": publication_summary(
            sum(int(item.get("new_passages") or 0) for item in ready_items),
            sum(int(item.get("retired_passages") or 0) for item in ready_items),
            (plan.get("next") or {}).get("sources", 0),
        ),
    }
    try:
        result = repository_admin.call_admin_publish_repository(params)
    except Exception as exc:
        logger.error("Repository publication refused: %s", _rpc_error(exc).code)
        raise _rpc_error(exc)
    version_id = str(result.get("version_id") or "")
    if not version_id:
        logger.error("Repository publication returned no version identifier")
        raise PublishRefused(
            500,
            "publish_failed",
            "The update could not be completed. The current repository is still live.",
        )
    from app.services import repository

    repository.clear_repository_caches()
    version = repository_admin.get_repository_version(version_id)
    if version is None:
        logger.error("Repository publication version %s could not be loaded", version_id)
        raise PublishRefused(
            500,
            "publish_failed",
            "The update could not be completed. The current repository is still live.",
        )
    return {
        "version": version,
        "already_applied": bool(result.get("already_applied")),
        "publication": result,
    }
