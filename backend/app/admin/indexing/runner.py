import logging
import threading
from datetime import datetime, timezone

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.indexing.chunker import build_passages
from app.admin.indexing.config import embedding_batch_size, index_stale_seconds
from app.admin.indexing.embedder import EmbeddingProblem, get_embedder
from app.admin.review.fingerprint import document_fingerprint

logger = logging.getLogger(__name__)


class IndexProblem(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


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


def reap_stale_run(document_id: str) -> dict | None:
    running = repository_admin.get_running_index_run(document_id)
    if running is None or not _is_stale(running):
        return running
    try:
        repository_admin.update_index_run(
            str(running["id"]),
            {
                "status": "failed",
                "error_code": "index_stale",
                "finished_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    except Exception:
        logger.exception("Could not mark stale index run %s", running.get("id"))
        return running
    return None


def _execute(
    run_id: str,
    document_id: str,
    document: dict,
    passages: list[dict],
    admin_id: str | None,
    admin_name: str,
) -> None:
    try:
        embedder = get_embedder()
        batch_size = embedding_batch_size()
        done = 0
        vectors: list[list[float]] = []
        total = len(passages)
        repository_admin.update_index_run(
            run_id,
            {
                "phase": "embedding",
                "total": total,
                "done": 0,
                "embedding_model": str(getattr(embedder, "name", "")),
                "embedding_dim": int(getattr(embedder, "dim", 0) or 0),
                "is_stub": bool(getattr(embedder, "is_stub", False)),
            },
        )
        for start in range(0, total, batch_size):
            current = repository_admin.get_index_run(run_id)
            if current is None or str(current.get("status") or "") != "running":
                return
            batch = passages[start:start + batch_size]
            vectors.extend(embedder.encode([item["content"] for item in batch]))
            done += len(batch)
            repository_admin.update_index_run(
                run_id,
                {
                    "done": done,
                    "heartbeat_at": datetime.now(timezone.utc).isoformat(),
                },
            )

        current = repository_admin.get_index_run(run_id)
        if current is None or str(current.get("status") or "") != "running":
            return
        repository_admin.update_index_run(
            run_id,
            {
                "phase": "saving",
                "done": total,
                "heartbeat_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        payload: list[dict] = []
        for passage, vector in zip(passages, vectors):
            item = dict(passage)
            item["embedding"] = vector
            payload.append(item)

        inserted = repository_admin.replace_document_chunks(document_id, payload)
        fingerprint = document_fingerprint(document, payload)
        repository_admin.update_index_run(
            run_id,
            {
                "status": "completed",
                "phase": "completed",
                "chunk_count": inserted,
                "fingerprint": fingerprint,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "heartbeat_at": datetime.now(timezone.utc).isoformat(),
            },
        )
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
        repository_admin.update_index_run(
            run_id,
            {
                "status": "failed",
                "error_code": problem.code,
                "finished_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        write_audit(
            {"user_id": admin_id, "full_name": admin_name} if admin_id else None,
            "document_index_failed",
            "document",
            document_id,
            str(document.get("title") or ""),
            problem.message,
            None,
        )
    except Exception:
        logger.exception("Indexing failed for document %s", document_id)
        try:
            repository_admin.update_index_run(
                run_id,
                {
                    "status": "failed",
                    "error_code": "index_failed",
                    "finished_at": datetime.now(timezone.utc).isoformat(),
                },
            )
        except Exception:
            logger.exception("Could not record index failure for %s", document_id)
        write_audit(
            {"user_id": admin_id, "full_name": admin_name} if admin_id else None,
            "document_index_failed",
            "document",
            document_id,
            str(document.get("title") or ""),
            "Indexing failed.",
            None,
        )


def start_index(document_id: str, admin: dict) -> dict:
    document = repository_admin.get_source_document(document_id)
    if document is None:
        raise IndexProblem(404, "not_found", "Document not found.")
    if str(document.get("status") or "") != "draft":
        raise IndexProblem(409, "not_a_draft", "Only draft documents can be indexed.")
    if int(document.get("wizard_step") or 1) < 4:
        raise IndexProblem(409, "metadata_required", "Save the source details before indexing.")

    running = reap_stale_run(document_id)
    if running is not None:
        raise IndexProblem(409, "index_running", "Indexing is already running for this document.")

    extraction = repository_admin.get_source_extraction(document_id)
    if extraction is None:
        raise IndexProblem(422, "extraction_required", "Extract the source text before indexing.")
    passages = build_passages(extraction.get("blocks") or [])
    if not passages:
        raise IndexProblem(422, "no_passages", "No readable passages were found in this source.")

    embedder = get_embedder()
    admin_id = str(admin.get("user_id") or "") or None
    run = repository_admin.create_index_run(
        {
            "document_id": document_id,
            "status": "running",
            "phase": "embedding",
            "total": len(passages),
            "done": 0,
            "started_by": admin_id,
            "embedding_model": str(getattr(embedder, "name", "")),
            "embedding_dim": int(getattr(embedder, "dim", 0) or 0),
            "is_stub": bool(getattr(embedder, "is_stub", False)),
        }
    )
    if run is None:
        raise IndexProblem(500, "index_start_failed", "Indexing could not be started.")

    thread = threading.Thread(
        target=_execute,
        args=(
            str(run["id"]),
            document_id,
            document,
            passages,
            admin_id,
            str(admin.get("full_name") or ""),
        ),
        daemon=True,
    )
    thread.start()
    return run


def cancel_index(document_id: str) -> dict:
    running = repository_admin.get_running_index_run(document_id)
    if running is None:
        raise IndexProblem(409, "index_not_running", "Indexing is not running for this document.")
    updated = repository_admin.update_index_run(
        str(running["id"]),
        {
            "status": "cancelled",
            "finished_at": datetime.now(timezone.utc).isoformat(),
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


def public_run(run: dict | None) -> dict | None:
    if not run:
        return None
    total = int(run.get("total") or 0)
    done = int(run.get("done") or 0)
    percent = round((done / total) * 100, 1) if total else 0.0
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
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at"),
    }
