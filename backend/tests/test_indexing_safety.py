import pytest

from app.admin import repository_admin
from app.admin.indexing import runner
from app.admin.repository import service as repository_service
from app.admin.review.fingerprint import document_fingerprint
from app.admin.sources.clean_text import build_clean_text

DOC_ID = "22222222-2222-2222-2222-222222222222"
RUN_ID = "33333333-3333-3333-3333-333333333333"

BLOCKS = [{"type": "paragraph", "page": 1, "text": "Valid ID is required."}]


def complete_document(**overrides):
    document = {
        "id": DOC_ID,
        "status": "pending",
        "wizard_step": 5,
        "title": "Guide",
        "service_id": "svc",
        "office_code": "OF",
        "source_url": "https://example.gov.ph",
        "service_fields": {
            "service_id": "svc",
            "office_code": "OF",
            "valid_from": "2026-01-01",
            "valid_until": "2030-12-31",
            "fees": "PHP 100",
            "processing_time": "3 working days",
            "requirements": ["Valid ID"],
            "conditions": "For residents only",
            "source_url": "https://example.gov.ph",
        },
        "field_status": {},
    }
    document.update(overrides)
    return document


def confirmed_extraction(**overrides):
    extraction = {
        "status": "done",
        "confirmed_at": "2026-01-01T00:00:00+00:00",
        "revision": 1,
        "blocks": list(BLOCKS),
    }
    extraction.update(overrides)
    return extraction


def clean_text_row(extraction=None):
    clean = build_clean_text((extraction or confirmed_extraction())["blocks"])
    return {
        "extraction_revision": int((extraction or confirmed_extraction()).get("revision") or 1),
        "text": clean["text"],
        "text_sha256": clean["text_sha256"],
    }


def passage(position, content):
    return {
        "id": f"chunk-{position}",
        "document_id": DOC_ID,
        "content": content,
        "section": "Requirements",
        "page_number": 1,
        "position": position,
        "content_sha256": f"hash-{position}",
        "char_count": len(content),
        "metadata": {},
    }


def install_runner_state(monkeypatch, vectors, inserted, missing):
    updates = []
    saved = []

    class Embedder:
        name = "test-embedder"
        dim = 2
        is_stub = False

    monkeypatch.setattr(runner, "get_embedder", lambda: Embedder())
    monkeypatch.setattr(
        runner,
        "embed_texts",
        lambda texts, embedder: [list(vector) for vector in vectors[: len(texts)]],
    )
    monkeypatch.setattr(
        repository_admin,
        "update_index_run",
        lambda run_id, fields: updates.append(dict(fields)),
    )
    monkeypatch.setattr(
        repository_admin,
        "get_index_run",
        lambda run_id: {"id": run_id, "status": "running"},
    )
    monkeypatch.setattr(
        repository_admin,
        "get_source_extraction",
        lambda document_id: None,
    )
    monkeypatch.setattr(
        repository_admin,
        "replace_document_chunks",
        lambda document_id, chunks, status=None: saved.extend(chunks) or inserted,
    )
    monkeypatch.setattr(
        repository_admin,
        "count_missing_embeddings",
        lambda document_id: missing,
    )
    monkeypatch.setattr(
        repository_admin,
        "replace_index_integrity_checks",
        lambda document_id, run_id, checks: None,
    )
    monkeypatch.setattr(runner, "write_audit", lambda *args, **kwargs: None)
    return updates, saved


def test_vectors_must_match_passage_count_before_saving(monkeypatch):
    updates, saved = install_runner_state(
        monkeypatch,
        vectors=[[0.1, 0.2], [0.3, 0.4]],
        inserted=3,
        missing=0,
    )

    runner._execute(
        RUN_ID,
        DOC_ID,
        {"id": DOC_ID, "title": "Guide"},
        [passage(0, "First"), passage(1, "Second"), passage(2, "Third")],
        None,
        "Ana",
    )

    assert saved == []
    assert any(update.get("error_code") == "embedding_count_mismatch" for update in updates)
    assert not any(update.get("status") == "completed" for update in updates)


def test_missing_vectors_after_save_fail_the_run(monkeypatch):
    updates, saved = install_runner_state(
        monkeypatch,
        vectors=[[0.1, 0.2], [0.3, 0.4]],
        inserted=2,
        missing=1,
    )

    runner._execute(
        RUN_ID,
        DOC_ID,
        {"id": DOC_ID, "title": "Guide"},
        [passage(0, "First"), passage(1, "Second")],
        None,
        "Ana",
    )

    assert len(saved) == 2
    assert any(update.get("error_code") == "embedding_count_mismatch" for update in updates)
    assert not any(update.get("status") == "completed" for update in updates)


def test_complete_run_saves_every_vector(monkeypatch):
    updates, saved = install_runner_state(
        monkeypatch,
        vectors=[[0.1, 0.2], [0.3, 0.4]],
        inserted=2,
        missing=0,
    )

    runner._execute(
        RUN_ID,
        DOC_ID,
        {"id": DOC_ID, "title": "Guide"},
        [passage(0, "First"), passage(1, "Second")],
        None,
        "Ana",
    )

    assert [item["embedding"] for item in saved] == [[0.1, 0.2], [0.3, 0.4]]
    completed = next(update for update in updates if update.get("status") == "completed")
    assert completed["chunk_count"] == 2


def test_review_chunks_without_embedding_key_are_not_treated_as_missing(monkeypatch):
    from app.admin.review.fingerprint import compute_document_fingerprint
    document = {
        "id": DOC_ID,
        "title": "SANITARY PERMIT APPLICANT GUIDE",
        "status": "pending",
        "wizard_step": 5,
        "validity_until": "2030-12-31",
        "service_fields": {},
        "field_status": {},
    }
    chunks = [passage(0, "Valid government ID is required.")]
    run = {
        "id": RUN_ID,
        "status": "completed",
        "fingerprint": "",
        "is_stub": False,
        "chunker_version": "labelled-fact-v6",
        "embedding_model": "Xenova/multilingual-e5-small",
    }
    run["fingerprint"], _ = compute_document_fingerprint(document, chunks, extraction=None, index_run=run)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(repository_admin, "get_live_repository_version", lambda: None)
    monkeypatch.setattr(repository_admin, "get_repository_counts", lambda today: {"sources": 0, "passages": 0})
    monkeypatch.setattr(repository_admin, "get_repository_plan_documents", lambda: ([], []))
    monkeypatch.setattr(repository_admin, "get_source_extraction", lambda document_id: None)
    monkeypatch.setattr(repository_admin, "get_document_clean_text", lambda document_id: None)
    monkeypatch.setattr(repository_admin, "get_repository_chunks", lambda ids: ({DOC_ID: chunks}, set()))
    monkeypatch.setattr(repository_admin, "get_repository_index_runs", lambda ids: {DOC_ID: run})

    assert repository_service.approval_blockers(document, chunks, run) == []


def test_start_review_index_invalidates_submission_then_starts(monkeypatch):
    document = complete_document(status="pending")
    created = []
    invalidated = {}

    class FakeThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    def _get_doc(document_id):
        return dict(document)

    def _invalidate(document_id, admin_id, admin_name, note=None):
        invalidated["id"] = document_id
        document["status"] = "draft"
        return {"status": "draft", "invalidated": True}

    monkeypatch.setattr(repository_admin, "get_source_document", _get_doc)
    monkeypatch.setattr(repository_admin, "get_running_index_run", lambda document_id: None)
    monkeypatch.setattr(repository_admin, "get_source_extraction", lambda document_id: confirmed_extraction())
    monkeypatch.setattr(repository_admin, "get_document_clean_text", lambda document_id: clean_text_row())
    monkeypatch.setattr(repository_admin, "invalidate_submission_for_reindex", _invalidate)
    monkeypatch.setattr(
        repository_admin,
        "create_index_run",
        lambda fields: created.append(dict(fields)) or {"id": RUN_ID, **fields},
    )
    monkeypatch.setattr(runner.threading, "Thread", FakeThread)

    run = runner.start_review_index(DOC_ID, {"user_id": None, "full_name": "Ana"})

    assert run["id"] == RUN_ID
    assert invalidated["id"] == DOC_ID
    assert document["status"] == "draft"  # invalidated before reindex
    assert created[0]["document_id"] == DOC_ID
    assert created[0]["clean_text_sha256"] == clean_text_row()["text_sha256"]

def test_start_index_requires_confirmed_extraction(monkeypatch):
    document = complete_document(status="draft")
    monkeypatch.setattr(repository_admin, "get_source_document", lambda document_id: dict(document))
    monkeypatch.setattr(repository_admin, "get_running_index_run", lambda document_id: None)
    monkeypatch.setattr(
        repository_admin,
        "get_source_extraction",
        lambda document_id: confirmed_extraction(confirmed_at=None),
    )

    with pytest.raises(runner.IndexProblem) as problem:
        runner.start_index(DOC_ID, {"user_id": None, "full_name": "Ana"})

    assert problem.value.code == "extraction_not_confirmed"


def test_start_index_requires_fresh_clean_text(monkeypatch):
    document = complete_document(status="draft")
    monkeypatch.setattr(repository_admin, "get_source_document", lambda document_id: dict(document))
    monkeypatch.setattr(repository_admin, "get_running_index_run", lambda document_id: None)
    monkeypatch.setattr(
        repository_admin,
        "get_source_extraction",
        lambda document_id: confirmed_extraction(),
    )
    monkeypatch.setattr(repository_admin, "get_document_clean_text", lambda document_id: None)

    with pytest.raises(runner.IndexProblem) as problem:
        runner.start_index(DOC_ID, {"user_id": None, "full_name": "Ana"})

    assert problem.value.code == "clean_text_stale"


def test_start_index_requires_complete_metadata(monkeypatch):
    document = complete_document(status="draft")
    document["service_fields"] = {
        key: value for key, value in document["service_fields"].items() if key != "fees"
    }
    monkeypatch.setattr(repository_admin, "get_source_document", lambda document_id: dict(document))
    monkeypatch.setattr(repository_admin, "get_running_index_run", lambda document_id: None)
    monkeypatch.setattr(
        repository_admin,
        "get_source_extraction",
        lambda document_id: confirmed_extraction(),
    )
    monkeypatch.setattr(
        repository_admin,
        "get_document_clean_text",
        lambda document_id: clean_text_row(),
    )

    with pytest.raises(runner.IndexProblem) as problem:
        runner.start_index(DOC_ID, {"user_id": None, "full_name": "Ana"})

    assert problem.value.code == "metadata_incomplete"
    assert "fees" in problem.value.message


def test_replace_chunks_rpc_routes_by_status():
    assert repository_admin.replace_chunks_rpc("draft") == "admin_replace_chunks"
    assert repository_admin.replace_chunks_rpc("pending") == "admin_replace_chunks_review"
    assert repository_admin.replace_chunks_rpc("approved") == "admin_replace_chunks_published"
    with pytest.raises(ValueError):
        repository_admin.replace_chunks_rpc("archived")


def test_replace_document_chunks_calls_status_specific_rpc(monkeypatch):
    calls = []

    class Response:
        data = 2

    class Rpc:
        def __init__(self, name, params):
            self.name = name
            self.params = params

        def execute(self):
            calls.append((self.name, self.params))
            return Response()

    class FakeSupabase:
        def rpc(self, name, params):
            return Rpc(name, params)

    monkeypatch.setattr(repository_admin, "supabase", FakeSupabase())
    chunks = [{"content": "x", "embedding": [0.1, 0.2]}]
    inserted = repository_admin.replace_document_chunks(DOC_ID, chunks, status="pending")

    assert inserted == 2
    assert calls == [
        ("admin_replace_chunks_review", {"p_document_id": DOC_ID, "p_chunks": chunks})
    ]


def test_replace_document_chunks_reads_status_when_omitted(monkeypatch):
    calls = []

    class Response:
        data = 1

    class Rpc:
        def __init__(self, name):
            self.name = name

        def execute(self):
            calls.append(self.name)
            return Response()

    class FakeSupabase:
        def rpc(self, name, params):
            return Rpc(name)

    monkeypatch.setattr(repository_admin, "supabase", FakeSupabase())
    monkeypatch.setattr(
        repository_admin,
        "get_source_document",
        lambda document_id: {"id": document_id, "status": "approved"},
    )

    assert repository_admin.replace_document_chunks(DOC_ID, [{"embedding": [1.0]}]) == 1
    assert calls == ["admin_replace_chunks_published"]


def test_replace_document_chunks_rejects_unreplaceable_status(monkeypatch):
    monkeypatch.setattr(
        repository_admin,
        "get_source_document",
        lambda document_id: {"id": document_id, "status": "archived"},
    )

    with pytest.raises(ValueError):
        repository_admin.replace_document_chunks(DOC_ID, [{"embedding": [1.0]}])


def test_chunk_provenance_mismatch_is_rejected():
    payload = [
        {"extraction_revision": 1, "clean_text_sha256": "a"},
        {"extraction_revision": 2, "clean_text_sha256": "a"},
    ]

    assert runner._chunk_provenance_problem(payload) == "inconsistent_chunk_provenance"
    assert runner._chunk_provenance_problem([{"extraction_revision": 1}]) is None


def test_mixed_extraction_revisions_block_save(monkeypatch):
    updates, saved = install_runner_state(
        monkeypatch,
        vectors=[[0.1, 0.2], [0.3, 0.4]],
        inserted=2,
        missing=0,
    )
    first = passage(0, "First")
    first["extraction_revision"] = 1
    first["clean_text_sha256"] = "clean-hash"
    second = passage(1, "Second")
    second["extraction_revision"] = 2
    second["clean_text_sha256"] = "clean-hash"

    runner._execute(
        RUN_ID,
        DOC_ID,
        {"id": DOC_ID, "title": "Guide"},
        [first, second],
        None,
        "Ana",
    )

    assert saved == []
    assert any(update.get("error_code") == "inconsistent_chunk_provenance" for update in updates)


def test_start_index_returns_existing_run_on_concurrent_create(monkeypatch):
    document = complete_document(status="draft")
    existing = {"id": RUN_ID, "status": "running"}
    calls = {"count": 0}

    def _running(document_id):
        calls["count"] += 1
        return None if calls["count"] == 1 else existing

    def _conflict(fields):
        raise repository_admin.IndexRunConflict()

    monkeypatch.setattr(repository_admin, "get_source_document", lambda document_id: dict(document))
    monkeypatch.setattr(repository_admin, "get_running_index_run", _running)
    monkeypatch.setattr(repository_admin, "get_source_extraction", lambda document_id: confirmed_extraction())
    monkeypatch.setattr(repository_admin, "get_document_clean_text", lambda document_id: clean_text_row())
    monkeypatch.setattr(repository_admin, "create_index_run", _conflict)

    run = runner.start_index(DOC_ID, {"user_id": None, "full_name": "Ana"})

    assert run["id"] == RUN_ID
    assert calls["count"] >= 2


def test_create_index_run_maps_unique_violation_to_conflict(monkeypatch):
    class Duplicate(Exception):
        code = "23505"

    class Table:
        def insert(self, record):
            return self

        def select(self, columns):
            return self

        def execute(self):
            raise Duplicate("duplicate key value violates unique constraint")

    class FakeSupabase:
        def table(self, name):
            return Table()

    monkeypatch.setattr(repository_admin, "supabase", FakeSupabase())

    with pytest.raises(repository_admin.IndexRunConflict):
        repository_admin.create_index_run({"document_id": DOC_ID})


def test_review_reindex_rejects_non_pending_documents(monkeypatch):
    monkeypatch.setattr(
        repository_admin,
        "get_source_document",
        lambda document_id: {"id": document_id, "status": "draft", "wizard_step": 5},
    )

    with pytest.raises(runner.IndexProblem) as problem:
        runner.start_review_index(DOC_ID, {"user_id": None, "full_name": "Ana"})

    assert problem.value.code == "not_in_review"
