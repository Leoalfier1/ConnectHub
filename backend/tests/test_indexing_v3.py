import pytest

from app.admin import repository_admin
from app.admin.indexing import chunker, integrity, router as indexing_router
from app.admin.sources import router as sources_router
from app.admin.sources.clean_text import build_clean_text
from app.admin.sources.schemas import AdvanceRequest
from app.admin.sources.router import SourceProblem

DOC_ID = "22222222-2222-2222-2222-222222222222"


def blocks():
    return [
        {"type": "heading", "page": 1, "level": 1, "text": "Business Permit"},
        {"type": "heading", "page": 1, "level": 2, "text": "Requirements"},
        {"type": "list_item", "page": 1, "text": "Valid government ID"},
        {
            "type": "paragraph",
            "page": 1,
            "text": "Fee: PHP 500 is paid at the office. Processing time: 3 working days.",
        },
        {
            "type": "table",
            "page": 2,
            "header": ["Step", "Office"],
            "rows": [["1", "Licensing"], ["2", "Treasury"]],
        },
    ]


def test_facts_passage_is_first_and_skips_placeholders():
    passages = chunker.build_passages(
        blocks(),
        facts={
            "service_name": "Business Permit",
            "fees": "PHP 500",
            "processing_time": "N/A",
            "requirements": ["Valid government ID"],
            "valid_from": "2026-01-01",
            "valid_until": None,
            "extraction_revision": 3,
            "clean_text_sha256": "clean-hash",
        },
    )

    first = passages[0]
    assert first["position"] == 0
    assert first["quality"]["kind"] == "facts"
    assert first["content"].startswith("Document facts | ")
    assert "Service: Business Permit" in first["content"]
    assert "Fees: PHP 500" in first["content"]
    assert "N/A" not in first["content"]
    assert first["char_start"] is None and first["char_end"] is None
    assert first["extraction_revision"] == 3
    assert first["clean_text_sha256"] == "clean-hash"


def test_section_heading_stack_and_table_units():
    passages = chunker.build_passages(blocks(), facts=None)
    assert any(item["section"] == "Business Permit > Requirements" for item in passages)
    table = next(item for item in passages if "Licensing" in item["content"])
    assert table["quality"]["kind"] == "table"
    assert "Step: Office" in table["content"] or "Step | Office" in table["content"]


def test_integrity_passes_for_faithful_passages_with_vectors():
    clean = build_clean_text(blocks())
    passages = chunker.build_passages(clean["blocks"])
    for passage in passages:
        passage["embedding"] = [0.5, 0.5]

    class Embedder:
        dim = 2

    result = integrity.evaluate_integrity(
        chunks=passages,
        clean_text=clean,
        embedder=Embedder(),
    )
    assert result["ok"] is True
    assert result["failed"] == []
    assert result["coverage"] >= 0.99


def test_integrity_flags_invented_text():
    result = integrity.evaluate_integrity(
        chunks=[
            {
                "position": 0,
                "content": "This sentence is not in the source.",
                "content_sha256": "hash",
                "char_start": 0,
                "char_end": 10,
                "quality": {"source_texts": ["This sentence is not in the source."]},
                "embedding": [0.5, 0.5],
            }
        ],
        clean_text={"text": "Valid ID is required.", "blocks": []},
        embedder=type("E", (), {"dim": 2})(),
    )
    assert result["ok"] is False
    assert "no_invention" in result["failed"]


def test_integrity_flags_missing_values():
    result = integrity.evaluate_integrity(
        chunks=[
            {
                "position": 0,
                "content": "Fee information is available at the office.",
                "content_sha256": "hash",
                "char_start": 0,
                "char_end": 40,
                "quality": {"source_texts": ["Fee information is available at the office."]},
                "embedding": [0.5, 0.5],
            }
        ],
        clean_text={"text": "Fee: PHP 500. Valid until 2030-12-31.", "blocks": []},
        embedder=type("E", (), {"dim": 2})(),
    )
    assert "values_preserved" in result["failed"]


def test_integrity_warns_when_field_evidence_is_missing():
    result = integrity.evaluate_integrity(
        chunks=[
            {
                "position": 0,
                "content": "Unrelated text without the field.",
                "content_sha256": "hash",
                "char_start": 0,
                "char_end": 30,
                "field_keys": [],
                "quality": {"source_texts": ["Unrelated text without the field."]},
                "embedding": [0.5, 0.5],
            }
        ],
        clean_text={"text": "Unrelated text without the field.", "blocks": []},
        embedder=type("E", (), {"dim": 2})(),
        facts={"fees": "PHP 500"},
    )
    assert "field_evidence" in result["failed"]


def clean_row():
    return {
        "text": "Valid ID is required. Fee: PHP 500.",
        "text_sha256": "clean-sha",
        "extraction_revision": 1,
        "blocks": [{"type": "paragraph", "text": "Valid ID is required. Fee: PHP 500."}],
    }


def extraction_row():
    return {
        "status": "done",
        "confirmed_at": "2026-01-01T00:00:00+00:00",
        "revision": 1,
        "blocks": [{"type": "paragraph", "page": 1, "text": "Valid ID is required. Fee: PHP 500."}],
        "quality": {},
    }


def run_row(**overrides):
    run = {
        "id": "run-1",
        "document_id": DOC_ID,
        "status": "completed",
        "phase": "completed",
        "total": 1,
        "done": 1,
        "chunk_count": 1,
        "embedding_model": "test",
        "embedding_dim": 2,
        "is_stub": False,
        "error_code": None,
        "started_at": "2026-01-01T00:00:00+00:00",
        "finished_at": "2026-01-01T00:01:00+00:00",
        "fingerprint": "fp",
        "chunker_version": chunker.CHUNKER_VERSION,
        "clean_text_sha256": "clean-sha",
        "integrity": {"ok": True, "failed": [], "warnings": [], "coverage": 1.0, "checks": []},
    }
    run.update(overrides)
    return run


def document_row():
    return {
        "id": DOC_ID,
        "title": "Business Permit Guide",
        "status": "draft",
        "wizard_step": 4,
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


def fake_freshness(fingerprint):
    def _freshness(document, chunks, *, extraction=None, index_run=None, clean_text_sha256=None):
        run = index_run or {}
        stored = str(run.get("fingerprint") or "")
        stale = bool(run) and stored != fingerprint
        return {
            "fingerprint": fingerprint,
            "index_fingerprint": stored or None,
            "fresh": bool(run) and not stale,
            "stale": stale,
            "stale_components": ["metadata:title"] if stale else [],
            "clean_text_stale": False,
            "expected_payload": {},
            "index_payload": {},
        }

    return _freshness


def install_state(monkeypatch, *, extraction=None, run=None, chunks=None, clean=None, fingerprint="fp"):
    monkeypatch.setattr(repository_admin, "get_source_extraction", lambda document_id: extraction)
    monkeypatch.setattr(repository_admin, "get_document_chunks", lambda document_id: chunks or [])
    monkeypatch.setattr(repository_admin, "get_document_clean_text", lambda document_id: clean or clean_row())
    monkeypatch.setattr(indexing_router, "evaluate_index_freshness", fake_freshness(fingerprint))
    return document_row(), run


@pytest.mark.parametrize(
    ("extraction", "run", "fingerprint", "expected"),
    [
        (None, None, "fp", "extraction_required"),
        (dict(extraction_row(), confirmed_at=None), None, "fp", "extraction_not_confirmed"),
        (extraction_row(), None, "fp", "index_missing"),
        (extraction_row(), run_row(status="running", phase="embedding"), "fp", "index_running"),
        (extraction_row(), run_row(status="failed", error_code="index_failed"), "fp", "index_failed"),
        (extraction_row(), run_row(), "other", "index_stale"),
        (
            extraction_row(),
            run_row(integrity={"ok": False, "failed": ["coverage"], "warnings": [], "checks": []}),
            "fp",
            "coverage_failed",
        ),
    ],
)
def test_state_reason_codes(monkeypatch, extraction, run, fingerprint, expected):
    document, run_value = install_state(
        monkeypatch,
        extraction=extraction,
        run=run,
        chunks=[{"position": 0, "content_sha256": "h", "char_start": 0, "char_end": 10}],
        fingerprint=fingerprint,
    )
    state = indexing_router._state_response(document, run_value, 1)
    assert state["reason_code"] == expected
    assert state["fresh"] is False


def test_state_reason_ready_when_index_is_fresh(monkeypatch):
    document, run = install_state(
        monkeypatch,
        extraction=extraction_row(),
        run=run_row(),
        chunks=[{"position": 0, "content_sha256": "h", "char_start": 0, "char_end": 10}],
        fingerprint="fp",
    )
    state = indexing_router._state_response(document, run, 1)
    assert state["reason_code"] == "ready"
    assert state["fresh"] is True
    assert state["continue_allowed"] is True
    assert state["chunker_version"] == chunker.CHUNKER_VERSION


def advance_payload():
    return AdvanceRequest(from_step=4)


def install_advance(monkeypatch, *, chunks, run, integrity=None, fingerprint="fp"):
    document = dict(document_row(), status="draft", wizard_step=4)
    monkeypatch.setattr(sources_router, "_require_draft", lambda document_id: dict(document))
    monkeypatch.setattr(sources_router, "_problem_exception", lambda problem: problem)
    monkeypatch.setattr(sources_router, "evaluate_index_freshness", fake_freshness(fingerprint))
    monkeypatch.setattr(repository_admin, "get_document_clean_text", lambda document_id: clean_row())
    monkeypatch.setattr(
        repository_admin, "get_source_extraction", lambda document_id: extraction_row()
    )
    monkeypatch.setattr(
        sources_router, "_extraction_status", lambda document_id, extraction: {"status": "done"}
    )
    monkeypatch.setattr(repository_admin, "get_document_chunks", lambda document_id: chunks)
    monkeypatch.setattr(
        repository_admin,
        "get_latest_index_run",
        lambda document_id: dict(run) if run else None,
    )
    monkeypatch.setattr(
        repository_admin, "update_source_document", lambda document_id, fields: dict(document, **fields)
    )


def test_advance_from_indexing_requires_completed_run(monkeypatch):
    install_advance(monkeypatch, chunks=[], run=None)
    with pytest.raises(SourceProblem) as problem:
        sources_router.advance_source(DOC_ID, advance_payload(), {"user_id": None, "full_name": "Ana"})
    assert problem.value.code == "index_not_ready"


def test_advance_from_indexing_rejects_stale_index(monkeypatch):
    install_advance(
        monkeypatch,
        chunks=[{"position": 0, "content_sha256": "h"}],
        run=run_row(fingerprint="old"),
        fingerprint="fp",
    )
    with pytest.raises(SourceProblem) as problem:
        sources_router.advance_source(DOC_ID, advance_payload(), {"user_id": None, "full_name": "Ana"})
    assert problem.value.code == "index_not_ready"


def test_advance_from_indexing_rejects_failed_integrity(monkeypatch):
    install_advance(
        monkeypatch,
        chunks=[{"position": 0, "content_sha256": "h"}],
        run=run_row(
            integrity={"ok": False, "failed": ["coverage"], "warnings": [], "checks": []}
        ),
        fingerprint="fp",
    )
    with pytest.raises(SourceProblem) as problem:
        sources_router.advance_source(DOC_ID, advance_payload(), {"user_id": None, "full_name": "Ana"})
    assert problem.value.code == "integrity_failed"
