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
    run = _run(document, CHUNKS)
    # run fingerprint must be computed with same canonical builder as checks
    from app.admin.review.fingerprint import compute_document_fingerprint
    fp, _ = compute_document_fingerprint(document, CHUNKS, extraction=None, index_run=run)
    run["fingerprint"] = fp
    checks = evaluate_submission(document, CHUNKS, run)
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


def test_confirmed_absent_fields_do_not_block_submission():
    document = _document(
        service_fields={"fees": "PHP 500"},
        field_status={
            "processing_time": "admin_confirmed_absent",
            "requirements": "admin_confirmed_absent",
            "issuing_office": "admin_confirmed_absent",
            "source_link": "admin_confirmed_absent",
            "valid_until": "admin_confirmed_absent",
        },
    )
    checks = evaluate_submission(document, CHUNKS, _run(document, CHUNKS))
    errors = {item["code"] for item in checks["checks"] if item["status"] == "error"}
    assert "processing_time_required" not in errors
    assert "requirements_required" not in errors
    assert "office_code_required" not in errors
    assert "source_url_required" not in errors
    assert "valid_until_required" not in errors
    assert "processing_time_absent" in {item["code"] for item in checks["checks"]}


def test_placeholder_values_do_not_count_as_present():
    document = _document(
        service_fields={
            "fees": "N/A",
            "processing_time": "none",
            "requirements": ["N/A", "null"],
            "valid_from": "-",
            "valid_until": "null",
        }
    )
    checks = evaluate_submission(document, CHUNKS, _run(document, CHUNKS))
    errors = {item["code"] for item in checks["checks"] if item["status"] == "error"}
    assert "fees_required" in errors
    assert "processing_time_required" in errors
    assert "requirements_required" in errors
    assert "valid_from_required" in errors
    assert "valid_until_required" in errors


def test_normalize_decision_fields_rejects_placeholders():
    for value in ("N/A", "none", "-"):
        try:
            normalize_decision_fields(
                [{"field_key": "processing_time", "value": value, "evidence_chunk_id": None}],
                CHUNKS,
                "33333333-3333-3333-3333-333333333333",
            )
        except Exception as error:
            assert getattr(error, "field", None) == "processing_time"
        else:
            raise AssertionError(f"placeholder {value!r} was accepted")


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

def test_no_stale_failure_when_revision_metadata_matches_latest_extraction():
    from app.admin.review.fingerprint import document_fingerprint, fingerprint_document

    document = {
        "id": "doc-1",
        "title": "Test",
        "extraction_revision": 3,
        "extraction_schema_version": 1,
        "extractor_version": "v2",
        "chunker_version": "v2",
        "clean_text_sha256": "abc",
        "embedding_model": "Xenova/multilingual-e5-small",
        "service_fields": {"field_a": "x"},
        "status": "draft",
    }
    extraction = {"revision": 3, "schema_version": 1, "extractor_version": "v2"}
    chunks = [{"content": "x", "position": 0, "page_number": 1, "content_sha256": "h"}]
    fp = document_fingerprint(fingerprint_document(document, extraction), chunks)
    run = {"status": "completed", "fingerprint": fp, "embedding_dim": 1024, "is_stub": False, "integrity": {"ok": True}}
    result = evaluate_submission(document, chunks, run, extraction=extraction)
    codes = {check["code"] for check in result["checks"]}
    assert "index_stale" not in codes
    assert "index_current" in codes


def test_extractor_version_mismatch_does_not_false_stale():
    from app.admin.review.fingerprint import document_fingerprint, fingerprint_document

    chunks = [{"content": "hello world", "position": 0, "page_number": 1, "content_sha256": "h1"}]
    extraction = {"revision": 2, "schema_version": 1, "extractor_version": ""}
    fp = document_fingerprint(
        fingerprint_document(
            {"id": "doc-1", "title": "Test", "extractor_version": "", "extraction_revision": 2,
             "extraction_schema_version": 1, "chunker_version": "v2", "clean_text_sha256": "abc",
             "embedding_model": "Xenova/multilingual-e5-small", "service_fields": {"field_a": "x"}, "status": "draft"},
            extraction,
            clean_text_sha256="abc",
            chunker_version="v2",
            embedding_model="Xenova/multilingual-e5-small",
        ),
        chunks,
    )
    stale_doc_row = {
        "id": "doc-1", "title": "Test", "extractor_version": "legacy-extractor",  # stale row value
        "extraction_revision": 2, "extraction_schema_version": 1, "chunker_version": "v2",
        "clean_text_sha256": "abc", "embedding_model": "Xenova/multilingual-e5-small",
        "service_fields": {"field_a": "x"}, "status": "draft",
    }
    run = {"status": "completed", "fingerprint": fp, "embedding_dim": 1024, "is_stub": False, "integrity": {"ok": True}, "chunker_version": "v2", "embedding_model": "Xenova/multilingual-e5-small", "clean_text_sha256": "abc"}
    result = evaluate_submission(stale_doc_row, chunks, run, extraction=extraction)
    codes = {check["code"] for check in result["checks"]}
    assert "index_stale" not in codes
    assert "index_current" in codes


def test_content_change_after_index_is_stale():
    from app.admin.review.fingerprint import document_fingerprint, fingerprint_document

    base = {"id": "doc-1", "title": "Test", "extraction_revision": 1, "extraction_schema_version": 1,
            "extractor_version": "v2", "chunker_version": "v2", "clean_text_sha256": "abc",
            "embedding_model": "Xenova/multilingual-e5-small", "service_fields": {"field_a": "x"}, "status": "draft"}
    extraction = {"revision": 1, "schema_version": 1, "extractor_version": "v2"}
    chunks_a = [{"content": "version A", "position": 0, "page_number": 1, "content_sha256": "ha"}]
    fp_a = document_fingerprint(fingerprint_document(base, extraction), chunks_a)
    run = {"status": "completed", "fingerprint": fp_a, "embedding_dim": 1024, "is_stub": False, "integrity": {"ok": True}}
    chunks_b = [{"content": "version B changed", "position": 0, "page_number": 1, "content_sha256": "hb"}]
    result = evaluate_submission(base, chunks_b, run, extraction=extraction)
    codes = {check["code"] for check in result["checks"]}
    assert "index_stale" in codes


def test_status_change_after_submit_does_not_make_fingerprint_stale():
    from app.admin.review.fingerprint import compute_document_fingerprint

    base = {
        "id": "doc-1",
        "title": "Test",
        "status": "draft",
        "wizard_step": 4,
        "updated_at": "2026-01-01T00:00:00+00:00",
        "extraction_revision": 1,
        "extraction_schema_version": 1,
        "extractor_version": "v2",
        "chunker_version": "labelled-fact-v6",
        "clean_text_sha256": "abc",
        "embedding_model": "BAAI/bge-m3",
        "service_fields": {"field_a": "x"},
        "field_status": {},
    }
    extraction = {"revision": 1, "schema_version": 1, "extractor_version": "v2"}
    chunks = [{"content": "hello world", "position": 0, "page_number": 1, "content_sha256": "h1"}]
    run = {"status": "completed", "fingerprint": "", "chunker_version": "labelled-fact-v6", "embedding_model": "BAAI/bge-m3", "clean_text_sha256": "abc", "embedding_dim": 1024, "is_stub": False, "integrity": {"ok": True}}
    fp_draft, _ = compute_document_fingerprint(base, chunks, extraction=extraction, index_run=run)
    run["fingerprint"] = fp_draft

    # Simulate submit-only writes.
    pending = dict(base)
    pending["status"] = "pending"
    pending["wizard_step"] = 5
    pending["updated_at"] = "2026-01-01T00:10:00+00:00"  # submit/status write
    fp_pending, _ = compute_document_fingerprint(pending, chunks, extraction=extraction, index_run=run)

    assert fp_draft == fp_pending
    result = evaluate_submission(pending, chunks, run, extraction=extraction)
    codes = {check["code"] for check in result["checks"]}
    assert "index_stale" not in codes
    assert "index_current" in codes


def test_extraction_revision_bump_after_index_is_stale_even_with_same_text():
    from app.admin.review.fingerprint import compute_document_fingerprint

    base = {
        "id": "doc-1", "title": "Test", "status": "draft", "wizard_step": 4,
        "extraction_revision": 1, "extraction_schema_version": 1, "extractor_version": "v2",
        "chunker_version": "labelled-fact-v6", "clean_text_sha256": "abc",
        "embedding_model": "BAAI/bge-m3", "service_fields": {"fees": "100"}, "field_status": {},
    }
    indexed_extraction = {"revision": 1, "schema_version": 1, "extractor_version": "v2"}
    chunks = [{
        "content": "hello world", "position": 0, "page_number": 1,
        "content_sha256": "h1", "extraction_revision": 1,
        "metadata": {"extractor_version": "v2", "extraction_schema_version": 1},
    }]
    run = {"status": "completed", "fingerprint": "", "chunker_version": "labelled-fact-v6",
           "embedding_model": "BAAI/bge-m3", "clean_text_sha256": "abc",
           "embedding_dim": 1024, "is_stub": False, "integrity": {"ok": True}}
    fp, _ = compute_document_fingerprint(base, chunks, extraction=indexed_extraction, index_run=run)
    run["fingerprint"] = fp

    reconfirmed = {"revision": 2, "schema_version": 1, "extractor_version": "v2"}
    result = evaluate_submission(base, chunks, run, extraction=reconfirmed, clean_text_sha256="abc")

    codes = {check["code"] for check in result["checks"]}
    assert "index_stale" in codes
    assert "extraction:extraction_revision" in result["stale_components"]


def test_clean_text_change_after_index_is_stale():
    from app.admin.review.fingerprint import compute_document_fingerprint

    base = {
        "id": "doc-1", "title": "Test", "status": "draft", "wizard_step": 4,
        "extraction_revision": 1, "extraction_schema_version": 1, "extractor_version": "v2",
        "chunker_version": "labelled-fact-v6", "clean_text_sha256": "old-hash",
        "embedding_model": "BAAI/bge-m3", "service_fields": {"fees": "100"}, "field_status": {},
    }
    extraction = {"revision": 1, "schema_version": 1, "extractor_version": "v2"}
    chunks = [{"content": "hello world", "position": 0, "page_number": 1,
               "content_sha256": "h1", "extraction_revision": 1}]
    run = {"status": "completed", "fingerprint": "", "chunker_version": "labelled-fact-v6",
           "embedding_model": "BAAI/bge-m3", "clean_text_sha256": "old-hash",
           "embedding_dim": 1024, "is_stub": False, "integrity": {"ok": True}}
    fp, _ = compute_document_fingerprint(base, chunks, extraction=extraction, index_run=run,
                                         clean_text_sha256="old-hash")
    run["fingerprint"] = fp

    result = evaluate_submission(base, chunks, run, extraction=extraction, clean_text_sha256="new-hash")

    codes = {check["code"] for check in result["checks"]}
    assert "index_stale" in codes
    assert "clean_text:sha256" in result["stale_components"]


def test_real_content_change_after_submit_is_stale():
    from app.admin.review.fingerprint import compute_document_fingerprint

    base = {
        "id": "doc-1", "title": "Test", "status": "draft", "wizard_step": 4,
        "extraction_revision": 1, "extraction_schema_version": 1, "extractor_version": "v2",
        "chunker_version": "labelled-fact-v6", "clean_text_sha256": "abc",
        "embedding_model": "BAAI/bge-m3", "service_fields": {"fees": "100"}, "field_status": {},
    }
    extraction = {"revision": 1, "schema_version": 1, "extractor_version": "v2"}
    chunks = [{"content": "hello world", "position": 0, "page_number": 1, "content_sha256": "h1"}]
    run = {"status": "completed", "fingerprint": "", "chunker_version": "labelled-fact-v6", "embedding_model": "BAAI/bge-m3", "clean_text_sha256": "abc", "embedding_dim": 1024, "is_stub": False, "integrity": {"ok": True}}
    fp, _ = compute_document_fingerprint(base, chunks, extraction=extraction, index_run=run)
    run["fingerprint"] = fp

    changed = dict(base)
    changed["status"] = "pending"
    changed["wizard_step"] = 5
    changed["service_fields"] = {"fees": "200"}
    result = evaluate_submission(changed, chunks, run, extraction=extraction)
    codes = {check["code"] for check in result["checks"]}
    assert "index_stale" in codes

