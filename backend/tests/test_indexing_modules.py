import math

from app.admin.indexing import chunker, embedder, runner
from app.admin.review.fingerprint import document_fingerprint, fingerprint_document, passages_fingerprint


BLOCKS = [
    {"type": "heading", "page": 1, "text": "Requirements"},
    {"type": "list_item", "page": 1, "text": "Valid government ID"},
    {"type": "list_item", "page": 1, "text": "Completed application form"},
    {"type": "heading", "page": 1, "text": "Fees"},
    {"type": "paragraph", "page": 1, "text": "A processing fee of PHP 500 is collected."},
    {"type": "table", "page": 2, "header": ["Step", "Office"], "rows": [["1", "Licensing"]]},
]


def test_build_passages_keeps_sections_and_hashes():
    passages = chunker.build_passages(BLOCKS)
    assert passages
    assert [item["position"] for item in passages] == list(range(len(passages)))
    assert all(item["content_sha256"] for item in passages)
    assert any(item["section"] == "Requirements" for item in passages)
    assert any("Licensing" in item["content"] for item in passages)
    assert all(item["char_count"] == len(item["content"]) for item in passages)


def test_build_passages_splits_labelled_facts_deterministically():
    blocks = [
        {"type": "heading", "page": 1, "text": "Requirements"},
        {
            "type": "paragraph",
            "page": 1,
            "text": (
                "Sample office: Licensing and Permits Division, Dapitan City. "
                "Sample fee: PHP 500 base fee. "
                "Sample processing time: 3 working days after documents are complete."
            ),
        },
    ]

    first = chunker.build_passages(blocks)
    second = chunker.build_passages(blocks)

    assert [item["content"] for item in first] == [item["content"] for item in second]
    assert [item["content_sha256"] for item in first] == [
        item["content_sha256"] for item in second
    ]
    assert [item["content"] for item in first] == [
        "office for Requirements: Sample office: Licensing and Permits Division, Dapitan City.",
        "fees and charges for Requirements: Sample fee: PHP 500 base fee.",
        "processing time for Requirements: Sample processing time: 3 working days after documents are complete.",
    ]
    assert all(item["section"] == "Requirements" for item in first)
    assert all(item["metadata"].get("labelled_fact") is True for item in first)
    assert all(item["metadata"].get("chunker_version") == chunker.CHUNKER_VERSION for item in first)


def test_build_passages_carries_extraction_source_context():
    extraction = {
        "extractor_version": "schema-v2-quality-v1",
        "revision": 4,
        "schema_version": 2,
        "source_format": "pdf",
        "status": "done",
    }
    passages = chunker.build_passages(BLOCKS, extraction=extraction)
    assert passages
    assert all(item["metadata"]["extractor_version"] == extraction["extractor_version"] for item in passages)
    assert all(item["metadata"]["extraction_revision"] == 4 for item in passages)
    assert all(item["metadata"]["source_format"] == "pdf" for item in passages)


def test_build_passages_deduplicates_content():
    blocks = [
        {"type": "paragraph", "page": 1, "text": "Same text."},
        {"type": "paragraph", "page": 1, "text": "Same text."},
    ]
    passages = chunker.build_passages(blocks)
    assert len(passages) == 1


def test_build_passages_respects_limit():
    blocks = [
        {"type": "list_item", "page": 1, "text": f"Requirement number {index}"}
        for index in range(20)
    ]
    passages = chunker.build_passages(blocks, passage_limit=1)
    assert len(passages) == 1
    assert [item["position"] for item in passages] == [0]


def test_build_passages_records_block_provenance():
    blocks = [
        {"block_id": "b1", "page": 1, "order": 0, "type": "heading", "text": "Fees", "offset_start": 0, "offset_end": 4},
        {
            "block_id": "b2",
            "page": 1,
            "order": 1,
            "type": "paragraph",
            "text": "Bring a valid government identification card.",
            "offset_start": 5,
            "offset_end": 52,
        },
    ]
    extraction = {"revision": 3, "source_format": "pdf", "clean_text_sha256": "clean-hash"}
    passages = chunker.build_passages(blocks, extraction=extraction)

    assert passages
    assert all(item["chunker_version"] == chunker.CHUNKER_VERSION for item in passages)
    assert all(item["extraction_revision"] == 3 for item in passages)
    assert all(item["clean_text_sha256"] == "clean-hash" for item in passages)
    assert all(item["block_ids"] == ["b2"] for item in passages)
    assert all(item["char_start"] == 5 and item["char_end"] == 52 for item in passages)
    assert all(item["token_count"] > 0 for item in passages)
    assert all(isinstance(item["field_keys"], list) for item in passages)
    assert all(item["quality"]["block_count"] == 1 for item in passages)


def test_build_passages_links_labelled_facts_to_fields():
    blocks = [
        {"type": "heading", "page": 1, "text": "Fees"},
        {"type": "paragraph", "page": 1, "text": "Sample fee: PHP 500 base fee."},
    ]
    passages = chunker.build_passages(blocks)
    assert passages
    assert all("fees" in item["field_keys"] for item in passages)
    assert all(item["quality"]["kind"] == "fact" for item in passages)


def test_build_passages_adds_overlap_between_text_chunks(monkeypatch):
    monkeypatch.setattr(chunker, "passage_target_chars", lambda: 40)
    monkeypatch.setattr(chunker, "passage_max_chars", lambda: 80)
    monkeypatch.setattr(chunker, "overlap_chars", lambda: 15)
    blocks = [
        {"type": "paragraph", "page": 1, "text": "Alpha beta gamma delta epsilon zeta eta."},
        {"type": "paragraph", "page": 1, "text": "Theta iota kappa lambda mu nu xi omicron."},
    ]

    passages = chunker.build_passages(blocks)

    assert len(passages) == 2
    assert "epsilon" in passages[1]["content"] or "eta." in passages[1]["content"]
    assert passages[1]["content"].endswith("omicron.")


def test_coverage_ratio_reports_gaps():
    passages = [
        {"char_start": 0, "char_end": 10},
        {"char_start": 20, "char_end": 30},
    ]
    assert chunker.coverage_ratio(passages, 40) == 0.5
    assert chunker.coverage_ratio([], 0) == 1.0


def test_stub_embedder_is_deterministic_and_normalized(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "stub")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("EMBEDDING_DIM", "8")
    backend = embedder.get_embedder()
    first = backend.encode(["hello world"])
    second = backend.encode(["hello world"])
    assert first == second
    assert backend.dim == 8
    assert len(first[0]) == 8
    assert math.isclose(math.sqrt(sum(value * value for value in first[0])), 1.0, rel_tol=1e-6)
    assert backend.is_stub is True


def test_passage_vectors_are_identical_for_batch_sizes(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "stub")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("EMBEDDING_DIM", "8")
    backend = embedder.get_embedder()
    texts = [f"Passage {index} about business permits." for index in range(18)]

    baseline = runner.embed_passages(texts, backend, 1)
    assert len(baseline) == len(texts)
    for batch_size in (4, 8):
        assert runner.embed_passages(texts, backend, batch_size) == baseline


def test_index_embedding_batch_size_is_capped_at_four(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "8")
    assert runner.index_embedding_batch_size() == 4
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "2")
    assert runner.index_embedding_batch_size() == 2


def test_fingerprint_matches_metadata_and_passages():
    document = {
        "title": "Guide",
        "service_id": "service",
        "doc_category": "applicant_guide",
        "office_code": "L&P",
        "source_url": "https://example.gov.ph",
        "effective_date": "2026-01-01",
        "validity_until": None,
        "service_fields": {"fees": "PHP 100"},
    }
    chunks = [
        {"position": 0, "page_number": 1, "section": "A", "content": "First", "content_sha256": "one"},
        {"position": 1, "page_number": 2, "section": "B", "content": "Second", "content_sha256": "two"},
    ]
    fingerprint = document_fingerprint(document, chunks)
    assert fingerprint == document_fingerprint(document, list(reversed(chunks)))
    changed = dict(document)
    changed["title"] = "Other guide"
    assert fingerprint != document_fingerprint(changed, chunks)
    assert passages_fingerprint(chunks) == passages_fingerprint(list(reversed(chunks)))


def test_fingerprint_includes_extractor_version_and_revision():
    document = {"title": "Guide"}
    extraction = {
        "extractor_version": "schema-v2-quality-v1",
        "revision": 2,
        "schema_version": 2,
    }
    chunks = [{"position": 0, "page_number": 1, "content": "Text", "content_sha256": "one"}]
    baseline = document_fingerprint(fingerprint_document(document, extraction), chunks)
    changed_revision = dict(extraction, revision=3)
    changed_extractor = dict(extraction, extractor_version="older")
    assert baseline != document_fingerprint(fingerprint_document(document, changed_revision), chunks)
    assert baseline != document_fingerprint(fingerprint_document(document, changed_extractor), chunks)
