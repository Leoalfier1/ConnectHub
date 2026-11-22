import math

from app.admin.indexing import chunker, embedder
from app.admin.review.fingerprint import document_fingerprint, passages_fingerprint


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


def test_stub_embedder_is_deterministic_and_normalized(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "stub")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("EMBEDDING_DIM", "8")
    backend = embedder.get_embedder()
    first = backend.encode(["hello world"])
    second = backend.encode(["hello world"])
    assert first == second
    assert len(first[0]) == 8
    assert math.isclose(math.sqrt(sum(value * value for value in first[0])), 1.0, rel_tol=1e-6)
    assert backend.is_stub is True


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
