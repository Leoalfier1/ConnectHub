from app.admin.review.checks import evaluate_submission
from app.admin.review.fingerprint import document_fingerprint
from app.admin.review.fields import build_review_fields, normalize_decision_fields


def _document(**overrides):
    document = {
        "id": "22222222-2222-2222-2222-222222222222",
        "title": "Business Permit Applicant Guide",
        "service_id": "33333333-3333-3333-3333-333333333333",
        "doc_category": "applicant_guide",
        "office_code": "L&P",
        "office": "Licensing & Permits Division",
        "source_url": "https://dapitan.gov.ph/guide",
        "effective_date": "2026-01-01",
        "validity_until": "2026-12-31",
        "is_sample": False,
        "status": "draft",
        "service_fields": {
            "service_id": "33333333-3333-3333-3333-333333333333",
            "doc_category": "applicant_guide",
            "office_code": "L&P",
            "document_date": "2026-01-01",
            "valid_from": "2026-01-01",
            "valid_until": "2026-12-31",
            "source_url": "https://dapitan.gov.ph/guide",
            "fees": "PHP 500",
            "processing_time": "3 working days",
            "requirements": ["Valid ID", "Application form"],
            "conditions": "Bring originals.",
        },
    }
    document.update(overrides)
    return document


CHUNKS = [
    {
        "id": "chunk-1",
        "position": 0,
        "page_number": 1,
        "section": "Requirements",
        "content": "Requirements: Valid ID and Application form. Fees PHP 500.",
        "content_sha256": "hash-1",
    },
    {
        "id": "chunk-2",
        "position": 1,
        "page_number": 1,
        "section": "Processing",
        "content": "Processing time is 3 working days.",
        "content_sha256": "hash-2",
    },
]


def _run(document, chunks):
    return {
        "status": "completed",
        "fingerprint": document_fingerprint(document, chunks),
        "embedding_dim": 1024,
        "is_stub": False,
    }


def test_complete_submission_is_not_blocking():
    document = _document()
    checks = evaluate_submission(document, CHUNKS, _run(document, CHUNKS))
    assert checks["blocking"] is False
    assert checks["errors"] == 0


def test_missing_fields_and_index_block_submission():
    document = _document(service_fields={"fees": "PHP 500"})
    checks = evaluate_submission(document, CHUNKS, None)
    assert checks["blocking"] is True
    codes = {item["code"] for item in checks["checks"] if item["status"] == "error"}
    assert "requirements_required" in codes
    assert "index_required" in codes


def test_stale_index_and_sample_warnings():
    document = _document(is_sample=True)
    stale_run = _run(document, CHUNKS)
    stale_run["fingerprint"] = "stale"
    stale_run["is_stub"] = True
    checks = evaluate_submission(document, CHUNKS, stale_run)
    codes = {item["code"] for item in checks["checks"]}
    assert "index_stale" in codes
    assert "sample_source" in codes
    assert "stub_embeddings" in codes


def test_review_fields_prefer_saved_document_fields():
    stored = [
        {
            "field_key": "fees",
            "value": {"amount": "PHP 750", "note": "Updated"},
            "evidence_chunk_id": "chunk-2",
        }
    ]
    fields = build_review_fields(_document(), CHUNKS, stored)
    fees = next(item for item in fields if item["key"] == "fees")
    assert fees["value"]["amount"] == "PHP 750"
    assert fees["evidence_chunk_id"] == "chunk-2"
    assert fees["citation"]["chunk_id"] == "chunk-2"


def test_review_fields_drop_stale_evidence_ids():
    stored = [
        {
            "field_key": "fees",
            "value": {"amount": "PHP 500", "note": ""},
            "evidence_chunk_id": "chunk-old",
        }
    ]
    fields = build_review_fields(_document(), CHUNKS, stored)
    fees = next(item for item in fields if item["key"] == "fees")
    assert fees["evidence_chunk_id"] == "chunk-1"
    assert fees["citation"]["chunk_id"] == "chunk-1"


def test_normalize_decision_fields_validates_evidence():
    normalized = normalize_decision_fields(
        [
            {
                "field_key": "requirements",
                "value": ["Valid ID", "Application form"],
                "evidence_chunk_id": "chunk-1",
            }
        ],
        CHUNKS,
        "33333333-3333-3333-3333-333333333333",
    )
    assert normalized[0]["field_key"] == "requirements"
    assert normalized[0]["evidence_chunk_id"] == "chunk-1"
