import asyncio
import json

import pytest

from app.sarec import retrieval
from app.services import jobs, pipeline
from app.services.jobs import create_job, get_job
from app.services.pipeline import document_gate_reason
from app.services.limitation_text import build_limitation_texts
from app.services.query_log import log_query
from app.services.referral import DEFAULT_REFERRAL, build_referral
from app.services.topic import detect_requested_topics

SERVICE = {
    "id": "11111111-1111-1111-1111-111111111111",
    "name": "business_permit",
    "name_i18n": {
        "en": "Business Permit",
        "fil": "Permit sa Negosyo",
        "ceb": "Permit sa Negosyo",
    },
    "keywords": ["business permit", "permit"],
    "exclude_keywords": ["renew"],
    "required_fields": ["requirements", "office", "fees", "processing_time", "conditions"],
    "portal_name": "Business Portal",
    "portal_description_i18n": {"en": "Apply online.", "fil": "Mag-apply online.", "ceb": "Mag-apply online."},
    "portal_url": "https://example.test/permit",
    "portal_display_url": "example.test/permit",
    "referral_office_name": "Licensing Office",
    "referral_location": "Dapitan City, Zamboanga del Norte",
    "referral_guidance_i18n": {
        "en": "Ask the Licensing Office about current permit details.",
        "fil": "Magtanong sa Licensing Office tungkol sa kasalukuyang detalye ng permit.",
        "ceb": "Pangutan-a ang Licensing Office bahin sa kasamtangang detalye sa permit.",
    },
    "referral_directory_url": "https://example.test/directory",
    "referral_contact_url": "https://example.test/contact",
}

DOCUMENT = {
    "id": "22222222-2222-2222-2222-222222222222",
    "service_id": SERVICE["id"],
    "title": "Business Permit Requirements",
    "office": "Licensing Office",
    "status": "approved",
    "is_sample": True,
    "effective_date": "2026-01-01",
    "published_at": "2026-01-01",
    "validity_until": None,
    "description": {"en": "Official requirements."},
}

CHUNKS = [
    {"id": "33333333-3333-3333-3333-333333333333", "document_id": DOCUMENT["id"], "section": "Requirements"}
]

FIELDS = [
    {
        "id": "44444444-4444-4444-4444-444444444444",
        "document_id": DOCUMENT["id"],
        "field_key": "requirements",
        "value": {"en": ["Valid ID", "Application form"], "fil": ["Balidong ID"], "ceb": ["Balidong ID"]},
        "evidence_chunk_id": CHUNKS[0]["id"],
    },
    {
        "document_id": DOCUMENT["id"],
        "field_key": "office",
        "value": {"en": {"name": "Licensing Office", "location": "City Hall"}},
        "evidence_chunk_id": CHUNKS[0]["id"],
    },
    {
        "document_id": DOCUMENT["id"],
        "field_key": "fees",
        "value": {"en": {"amount": "PHP 500", "note": "Processing fee"}},
        "evidence_chunk_id": CHUNKS[0]["id"],
    },
    {
        "document_id": DOCUMENT["id"],
        "field_key": "processing_time",
        "value": {"en": "3 working days"},
        "evidence_chunk_id": CHUNKS[0]["id"],
    },
    {
        "document_id": DOCUMENT["id"],
        "field_key": "conditions",
        "value": {"en": "Bring original and photocopy."},
        "evidence_chunk_id": CHUNKS[0]["id"],
    },
]


PASSAGE_CONTENT = (
    "Requirements: Valid ID, Application form. "
    "Office: Licensing Office, City Hall. "
    "Fees: PHP 500, Processing fee. "
    "Processing time: 3 working days. "
    "Conditions: Bring original and photocopy."
)


class FakeFieldEmbedder:
    def embed(self, query):
        return [float(len(query))]


def install_repository(monkeypatch, *, services=None, documents=None, approved_documents=None, fields=None):
    services = [SERVICE] if services is None else services
    documents = [DOCUMENT] if documents is None else documents
    approved_documents = documents if approved_documents is None else approved_documents
    fields = FIELDS if fields is None else fields

    monkeypatch.setattr(pipeline.repository, "get_services", lambda: services)
    monkeypatch.setattr(
        pipeline.repository,
        "get_service_by_id",
        lambda service_id: next(
            (item for item in services if item["id"] == service_id),
            None,
        ),
    )
    monkeypatch.setattr(pipeline.repository, "get_documents_for_service", lambda service_id: documents)
    monkeypatch.setattr(pipeline.repository, "get_approved_documents_for_service", lambda service_id: approved_documents)
    monkeypatch.setattr(pipeline.repository, "get_chunks_for_document", lambda document_id: CHUNKS)
    monkeypatch.setattr(
        pipeline.repository,
        "get_chunks_for_documents",
        lambda document_ids: {
            str(document_id): [dict(chunk) for chunk in CHUNKS] for document_id in document_ids
        },
    )
    monkeypatch.setattr(pipeline.repository, "count_embedded_chunks_for_service", lambda service_id: len(CHUNKS))
    monkeypatch.setattr(
        pipeline.repository,
        "get_document_fields_for_documents",
        lambda document_ids, service_id=None: {
            str(document_id): [dict(field) for field in fields] for document_id in document_ids
        },
    )
    monkeypatch.setattr(
        pipeline.repository,
        "get_document_by_id",
        lambda document_id: next((item for item in documents if item["id"] == document_id), None),
    )

    target_document = documents[0] if documents else DOCUMENT
    monkeypatch.setattr(retrieval, "get_query_embedder", lambda: FakeFieldEmbedder())
    monkeypatch.setattr(
        retrieval.default_repository,
        "search_field_chunks",
        lambda service_id, query_vector, top_k: [
            {
                "id": CHUNKS[0]["id"],
                "document_id": str(target_document["id"]),
                "document_title": str(target_document.get("title", "")),
                "content": PASSAGE_CONTENT,
                "section": "Requirements",
                "page_number": 1,
                "similarity": 0.99,
            }
        ],
    )


async def generate(job):
    await pipeline.understand_question(job)
    current = await get_job(job.id)
    await pipeline.find_service(current)
    current = await get_job(job.id)
    await pipeline.check_evidence(current)
    current = await get_job(job.id)
    await pipeline.prepare_answer(current)
    return (await get_job(job.id)).result


def make_job(question, ui_language="en"):
    return asyncio.run(create_job(question, ui_language, "test-client"))


def test_keyword_matching_selects_service(monkeypatch):
    install_repository(monkeypatch)
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.find_service(job))
    updated = asyncio.run(get_job(job.id))

    assert updated.service.id == SERVICE["id"]
    assert "business permit" in updated.evidence_summary["mapping"]["matched_keywords"]


def test_excluded_keyword_prevents_service_match(monkeypatch):
    install_repository(monkeypatch)
    job = make_job("Business permit renewal fees")

    asyncio.run(pipeline.find_service(job))
    updated = asyncio.run(get_job(job.id))

    assert updated.service is None
    assert updated.evidence_summary["mapping"]["score"] == 0


def test_all_required_fields_supported(monkeypatch):
    install_repository(monkeypatch)
    job = make_job("What are the requirements for a business permit?")

    result = asyncio.run(generate(job))

    assert result["status"] == "sufficient"
    assert result["service"]["id"] == SERVICE["id"]
    assert result["answer"]["requirements"] == ["Valid ID", "Application form"]
    assert result["answer"]["office"]["name"] == "Licensing Office"
    assert result["answer"]["fees"]["amount"] == "PHP 500"
    assert result["sources"][0]["is_sample"] is True
    assert result["official_portal"]["url"] == SERVICE["portal_url"]
    assert all(item["status"] == "supported" for item in result["checking_summary"]["assessment"])
    assert result["checking_summary"]["selective_retrieval"]["reason"] == "no_unresolved_fields"


def test_check_evidence_records_field_trace(monkeypatch):
    install_repository(monkeypatch)
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.understand_question(job))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.find_service(current))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.check_evidence(current))
    summary = (asyncio.run(get_job(job.id))).evidence_summary

    assert [item["field"] for item in summary["assessment"]] == SERVICE["required_fields"]
    assert all(set(item["checks"]) == {
        "similarity_ok", "type_ok", "corroborated", "validity_ok"
    } for item in summary["assessment"])
    assert all("retrieval_ms" in item and "assessment_ms" in item for item in summary["assessment"])
    assert all(item["queries"] and item["attempts"] for item in summary["assessment"])
    assert all(item["rounds"] == 0 for item in summary["assessment"])
    assert summary["mode"] == "full"
    assert summary["retrieval"]["fields"]["fees"]["attempts"] >= 1
    assert summary["retrieval"]["retrieved_passages"] > 0
    assert summary["timings"]["total_ms"] >= 0
    assert "content" not in json.dumps(summary)
    assert job.question not in json.dumps(summary)


def test_missing_field_is_insufficient(monkeypatch):
    fields = [field for field in FIELDS if field["field_key"] != "conditions"]
    install_repository(monkeypatch, fields=fields)
    job = make_job("What are the requirements for a business permit?")

    result = asyncio.run(generate(job))

    assert result["status"] == "insufficient"
    assert result["reason_code"] == "missing_fields"
    assert result["missing_fields"] == ["conditions"]
    assert result["checking_summary"]["selective_retrieval"]["reason"] == "all_chunks_retrieved"
    assert "answer" not in result


def test_expired_document_is_insufficient(monkeypatch):
    install_repository(monkeypatch, approved_documents=[])
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.find_service(job))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.check_evidence(current))
    updated = asyncio.run(get_job(job.id))

    assert updated.evidence_summary["reason_code"] == "expired_source"
    assert updated.evidence_summary["decision"]["status"] == "insufficient"


@pytest.mark.parametrize(
    ("documents", "expected"),
    [
        ([], "no_approved_documents"),
        ([dict(DOCUMENT, status="draft")], "not_approved"),
        ([dict(DOCUMENT, status="pending")], "not_approved"),
        ([dict(DOCUMENT, status="archived")], "not_approved"),
        ([dict(DOCUMENT, published_at=None)], "not_published"),
        ([dict(DOCUMENT, validity_until="2000-01-01")], "expired_source"),
        ([DOCUMENT], None),
    ],
)
def test_document_gate_reason(documents, expected):
    assert document_gate_reason(documents) == expected


@pytest.mark.parametrize(
    ("documents", "expected"),
    [
        ([], "no_approved_documents"),
        ([dict(DOCUMENT, status="draft")], "not_approved"),
        ([dict(DOCUMENT, published_at=None)], "not_published"),
        ([dict(DOCUMENT, validity_until="2000-01-01")], "expired_source"),
    ],
)
def test_each_document_gate_reason_reaches_result(monkeypatch, documents, expected):
    install_repository(monkeypatch, documents=documents, approved_documents=[])
    job = make_job("What are the requirements for a business permit?")

    result = asyncio.run(generate(job))

    assert result["status"] == "insufficient"
    assert result["reason_code"] == expected
    assert result["checking_summary"]["decision"]["reason_code"] == expected
    assert all(item["reason"] == expected for item in result["checking_summary"]["assessment"])
    texts = result["limitation"]["texts"]
    for language in ("en", "fil", "ceb"):
        assert texts[language]["headline"]
        assert texts[language]["explanation"]
        assert texts[language]["summary"]


def test_run_job_waits_in_checking_until_model_is_ready(monkeypatch):
    jobs._jobs.clear()
    jobs._idempotency.clear()
    install_repository(monkeypatch)
    monkeypatch.setattr(pipeline, "STEP_MIN_MS", 0)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def fake_wait(timeout):
        entered.set()
        await release.wait()
        return True

    monkeypatch.setattr(pipeline, "wait_for_model_ready", fake_wait)
    job = make_job("What are the requirements for a business permit?")

    async def scenario():
        task = asyncio.create_task(pipeline.run_job(job.id))
        await asyncio.wait_for(entered.wait(), 1)
        while True:
            current = await jobs.get_job(job.id)
            if current is not None and current.current_step == 3:
                break
            await asyncio.sleep(0.01)

        assert current is not None
        assert current.status == "running"
        assert current.steps[2].status == "in_progress"
        assert current.error is None

        release.set()
        await asyncio.wait_for(task, 2)
        return await jobs.get_job(job.id)

    final = asyncio.run(scenario())

    assert final is not None
    assert final.status == "completed"
    assert final.error is None


def test_model_wait_timeout_returns_retrieval_unavailable(monkeypatch):
    install_repository(monkeypatch)
    waited: list[int] = []

    async def fake_wait(timeout):
        waited.append(timeout)
        return False

    monkeypatch.setattr(pipeline, "wait_for_model_ready", fake_wait)
    job = make_job("What are the requirements for a business permit?")

    result = asyncio.run(generate(job))
    final = asyncio.run(get_job(job.id))

    assert waited == [180]
    assert result["status"] == "insufficient"
    assert result["reason_code"] == "retrieval_unavailable"
    assert result["checking_summary"]["decision"]["reason_code"] == "retrieval_unavailable"
    assert final.error is None


def test_no_embedded_chunks_short_circuits_retrieval(monkeypatch):
    install_repository(monkeypatch)
    monkeypatch.setattr(pipeline.repository, "count_embedded_chunks_for_service", lambda service_id: 0)

    def forbidden(*args, **kwargs):
        raise AssertionError("retrieval should not run without embedded chunks")

    monkeypatch.setattr(retrieval.default_repository, "search_field_chunks", forbidden)
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.find_service(job))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.check_evidence(current))
    summary = (asyncio.run(get_job(job.id))).evidence_summary

    assert summary["reason_code"] == "no_approved_documents"
    assert summary["retrieval"]["approved_passages"] == 0
    assert summary["selective_retrieval"]["attempted"] is False
    assert summary["timings"]["retrieval_ms"] == 0.0
    assert all(item["reason"] == "no_approved_documents" for item in summary["assessment"])


def test_embedded_chunk_lookup_error_returns_retrieval_unavailable(monkeypatch):
    install_repository(monkeypatch)
    monkeypatch.setattr(pipeline.repository, "count_embedded_chunks_for_service", lambda service_id: None)

    def forbidden(*args, **kwargs):
        raise AssertionError("retrieval should not run when the chunk lookup failed")

    monkeypatch.setattr(retrieval.default_repository, "search_field_chunks", forbidden)
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.find_service(job))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.check_evidence(current))
    summary = (asyncio.run(get_job(job.id))).evidence_summary

    assert summary["reason_code"] == "retrieval_unavailable"
    assert summary["selective_retrieval"]["attempted"] is False
    assert summary["timings"]["retrieval_ms"] == 0.0
    assert all(item["reason"] == "retrieval_unavailable" for item in summary["assessment"])


def test_retrieval_timing_is_wall_clock_not_sum(monkeypatch):
    install_repository(monkeypatch)

    async def fake_retrieve(service, field, question, **kwargs):
        return (
            [
                {
                    "id": CHUNKS[0]["id"],
                    "document_id": DOCUMENT["id"],
                    "content": PASSAGE_CONTENT,
                    "section": "Requirements",
                    "similarity": 0.99,
                }
            ],
            100.0,
            None,
        )

    monkeypatch.setattr(pipeline, "_retrieve_field", fake_retrieve)
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.find_service(job))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.check_evidence(current))
    summary = (asyncio.run(get_job(job.id))).evidence_summary

    reported_ms = sum(float(item["retrieval_ms"]) for item in summary["retrieval"]["fields"].values())
    assert summary["timings"]["retrieval_ms"] < reported_ms
    assert summary["retrieval"]["total_ms"] == summary["timings"]["retrieval_ms"]


def test_structured_document_fields_without_language_keys_are_preserved():
    office = {"name": "City Health Office", "location": "Dapitan City"}
    fees = {"amount": "₱150", "note": ""}

    assert pipeline._english_candidate(office) == office
    assert pipeline._english_candidate(fees) == fees
    assert pipeline._english_candidate({"en": "Business Permit"}) == "Business Permit"


def test_language_fallback_uses_stored_fallback_value(monkeypatch):
    fallback_fields = []
    for field in FIELDS:
        item = dict(field)
        value = field["value"]
        if isinstance(value, dict) and "en" in value:
            item["value"] = {"en": value["en"]}
        else:
            item["value"] = value
        fallback_fields.append(item)
    install_repository(monkeypatch, fields=fallback_fields)
    job = make_job("Unsa ang requirements sa business permit?", "en")

    result = asyncio.run(generate(job))

    assert result["status"] == "sufficient"
    assert result["detected_language"] == "ceb"
    assert result["answer_language"] == "ceb"
    assert result["language_fallback"] is True
    assert result["answer"]["requirements"] == ["Valid ID", "Application form"]


@pytest.mark.parametrize(
    ("question", "language", "expected"),
    [
        ("Pila ang bayad sa pag-renew sa PWD ID?", "ceb", ["fees"]),
        ("Unsa ang requirements sa business permit?", "ceb", ["requirements"]),
        ("What can I ask?", "en", []),
        ("How much are the requirements and fees?", "en", ["fees", "requirements"]),
    ],
)
def test_topic_detection(question, language, expected):
    assert detect_requested_topics(question, language) == expected


def test_limitation_text_exact_strings_all_languages():
    texts = build_limitation_texts(
        "no_approved_documents",
        ["fees"],
        "PWD ID renewal",
    )

    assert texts["ceb"]["headline"] == "Walay tubag nga ihatag kay kulang ang ebidensya."
    assert texts["ceb"]["explanation"] == (
        "Wala namo makumpirma ang kasamtangang bayad sa PWD ID renewal "
        "gikan sa giaprobahang mga tinubdan. Dili kami motagna."
    )
    assert texts["ceb"]["summary"] == (
        "Walay tubag nga ihatag. Dili namo makumpirma ang kasamtangang bayad "
        "sa PWD ID renewal gikan sa giaprobahang mga tinubdan."
    )
    assert texts["fil"]["headline"] == "Walang maibibigay na sagot dahil kulang ang ebidensya."
    assert texts["fil"]["explanation"] == (
        "Hindi namin nakumpirma ang kasalukuyang bayad sa PWD ID renewal "
        "mula sa mga aprubadong pinagkukunan. Hindi kami maghuhula."
    )
    assert texts["fil"]["summary"] == (
        "Walang ibinibigay na sagot. Hindi namin nakumpirma ang kasalukuyang "
        "bayad sa PWD ID renewal mula sa mga aprubadong pinagkukunan."
    )
    assert texts["en"]["headline"] == "No answer is provided because the evidence is not enough."
    assert texts["en"]["explanation"] == (
        "We could not verify the current fee for PWD ID renewal from approved sources. "
        "We do not guess."
    )
    assert texts["en"]["summary"] == (
        "No answer is provided. We could not verify the current fee for PWD ID renewal "
        "from approved sources."
    )


@pytest.mark.parametrize(
    ("reason_code", "needle"),
    [
        ("no_approved_documents", "approved sources"),
        ("not_approved", "not been approved"),
        ("not_published", "not been published"),
        ("missing_fields", "approved sources"),
        ("expired_source", "validity period"),
        ("no_service_match", "approved government service"),
        ("topic_not_covered", "not covered by approved sources"),
    ],
)
def test_each_reason_code_maps_to_limitation_text(reason_code, needle):
    texts = build_limitation_texts(reason_code, ["fees"], "Business Permit")
    for language in ("en", "fil", "ceb"):
        assert texts[language]["headline"]
        assert texts[language]["summary"]
        if language == "en":
            assert needle in texts[language]["explanation"]


def test_referral_falls_back_to_default():
    referral = build_referral(None)

    assert referral["is_default"] is True
    assert referral["office_name"] == DEFAULT_REFERRAL["office_name"]
    assert referral["guidance"]["en"] == DEFAULT_REFERRAL["guidance"]["en"]
    assert [link["key"] for link in referral["links"]] == ["directory", "contact"]


def test_referral_drops_invalid_urls():
    referral = build_referral(
        {
            "referral_office_name": "Test Office",
            "referral_directory_url": "ftp://example.test",
            "referral_contact_url": "javascript:alert(1)",
            "referral_guidance_i18n": {"en": "Ask Test Office."},
        }
    )

    assert referral["is_default"] is False
    assert referral["office_name"] == "Test Office"
    assert referral["links"] == []
    assert referral["guidance"]["fil"] == DEFAULT_REFERRAL["guidance"]["fil"]


def test_insufficient_result_has_limitation_fields_without_supported_values(monkeypatch):
    fields = [field for field in FIELDS if field["field_key"] != "conditions"]
    install_repository(monkeypatch, fields=fields)
    job = make_job("What are the requirements for a business permit?")

    result = asyncio.run(generate(job))
    payload = json.dumps(result)

    assert result["status"] == "insufficient"
    assert result["answer_language"] == "en"
    assert result["requested_topics"] == ["requirements"]
    assert result["limitation"]["texts"]["en"]["headline"] == (
        "No answer is provided because the evidence is not enough."
    )
    assert result["referral"]["office_name"] == "Licensing Office"
    assert "Valid ID" not in payload
    assert "PHP 500" not in payload
    assert "3 working days" not in payload
    assert "Bring original and photocopy." not in payload


def test_no_service_match_uses_default_referral(monkeypatch):
    install_repository(monkeypatch, services=[])
    job = make_job("What can I ask?")

    result = asyncio.run(generate(job))

    assert result["status"] == "insufficient"
    assert result["reason_code"] == "no_service_match"
    assert result["requested_topics"] == []
    assert result["service"] is None
    assert result["referral"]["is_default"] is True
    assert result["referral"]["office_name"] == DEFAULT_REFERRAL["office_name"]


def test_language_detection_is_recorded_in_checking_summary(monkeypatch):
    install_repository(monkeypatch)
    detection = {"language": "fil", "confidence": 0.91, "method": "fasttext"}
    monkeypatch.setattr(pipeline, "detect_language", lambda question, ui_language="en": detection)
    job = make_job("Ano ang requirements sa business permit?")

    result = asyncio.run(generate(job))

    assert result["detected_language"] == "fil"
    assert result["answer_language"] == "fil"
    assert result["checking_summary"]["detection"] == detection


def test_mapping_metadata_is_recorded_without_raw_question(monkeypatch):
    install_repository(monkeypatch)
    question = "Unsa ang requirements sa business permit?"
    mapped = {
        "service_id": SERVICE["id"],
        "confidence": 0.91,
        "requested_fields": ["requirements"],
        "method": "llm",
        "ambiguous": False,
        "alternatives": ["alternative-service"],
        "matched_keywords": [],
        "score": 0,
    }
    monkeypatch.setattr(pipeline, "map_question", lambda q, lang, services: mapped)
    job = make_job(question)

    asyncio.run(pipeline.find_service(job))
    updated = asyncio.run(get_job(job.id))
    summary = updated.evidence_summary["mapping"]

    assert summary["method"] == "llm"
    assert summary["confidence"] == 0.91
    assert summary["requested_fields"] == ["requirements"]
    assert summary["alternatives"] == ["alternative-service"]
    assert question not in json.dumps(summary)


def test_no_selective_mode_skips_followup_rounds(monkeypatch):
    monkeypatch.setenv("SAREC_MODE", "no_selective")
    fields = [field for field in FIELDS if field["field_key"] != "conditions"]
    install_repository(monkeypatch, fields=fields)
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.understand_question(job))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.find_service(current))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.check_evidence(current))
    summary = (asyncio.run(get_job(job.id))).evidence_summary

    assert summary["mode"] == "no_selective"
    assert summary["selective_retrieval"]["needed"] is True
    assert summary["selective_retrieval"]["attempted"] is False
    assert summary["selective_retrieval"]["reason"] == "disabled_by_mode"
    assert summary["decision"]["reason_code"] == "missing_fields"
    assert all(item["rounds"] == 0 for item in summary["assessment"])


def test_no_assessment_mode_uses_candidate_presence_in_development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SAREC_MODE", "no_assessment")
    install_repository(monkeypatch)
    job = make_job("What are the requirements for a business permit?")

    result = asyncio.run(generate(job))

    assert result["status"] == "sufficient"
    assert result["checking_summary"]["mode"] == "no_assessment"
    assert all(item["assessment_skipped"] is True for item in result["checking_summary"]["assessment"])
    assert all(
        all(value is True for value in item["checks"].values())
        for item in result["checking_summary"]["assessment"]
    )


def test_no_assessment_mode_still_respects_public_gate(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SAREC_MODE", "no_assessment")
    install_repository(monkeypatch, approved_documents=[])
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.find_service(job))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.check_evidence(current))
    summary = (asyncio.run(get_job(job.id))).evidence_summary

    assert summary["decision"]["status"] == "insufficient"
    assert summary["decision"]["reason_code"] == "expired_source"
    assert summary["fields"] == {}


def test_decision_trace_has_real_values_without_question_or_passages(monkeypatch):
    install_repository(monkeypatch)
    question = "What are the requirements for a business permit?"
    job = make_job(question)
    result = asyncio.run(generate(job))
    final = asyncio.run(get_job(job.id))
    trace = pipeline._decision_trace(final)

    assert result["status"] == "sufficient"
    assert trace["decision"] == "sufficient"
    assert trace["mode"] == "full"
    assert trace["reason_code"] == "ok" or trace["reason_code"] is None
    assert trace["service_id"] == SERVICE["id"]
    assert trace["logged_decision"] == "answered"
    assert trace["answered_with_context"] is False
    assert trace["decision_counts"]["answered"] == 1
    assert trace["decision_counts"]["answered_with_context"] == 0
    assert trace["field_reasons"]["fees"] == "ok"
    assert trace["assessment"][0]["retrieval_ms"] >= 0
    assert trace["timings"]["total_ms"] >= 0
    for key in pipeline.CHECK_TIMING_KEYS:
        assert key in trace["timings"]
    assert trace["timings"]["rpc_calls"] >= 0
    assert not ({"question", "question_text", "raw_question", "query", "query_text"} & set(trace))
    assert question not in json.dumps(trace)
    assert "content" not in json.dumps(trace)


def test_run_job_logs_trace_and_sarec_mode(monkeypatch):
    install_repository(monkeypatch)
    monkeypatch.setattr(pipeline, "STEP_MIN_MS", 0)
    logs: list[tuple[tuple, dict]] = []
    monkeypatch.setattr(pipeline, "log_query", lambda *args, **kwargs: logs.append((args, kwargs)))
    job = make_job("What are the requirements for a business permit?")

    asyncio.run(pipeline.run_job(job.id))

    assert len(logs) == 1
    args, kwargs = logs[0]
    assert args[3] == "answered"
    assert kwargs["sarec_mode"] == "full"
    assert kwargs["trace"]["decision"] == "sufficient"
    assert job.question not in json.dumps(kwargs["trace"])


def test_followup_pipeline_uses_standalone_question_for_evidence(monkeypatch):
    install_repository(monkeypatch)
    captured = []

    def fake_map_question(question, language, services):
        captured.append(("map", question))
        return {"service_id": SERVICE["id"], "matched_keywords": ["business permit"]}

    monkeypatch.setattr(pipeline, "map_question", fake_map_question)
    monkeypatch.setattr(
        pipeline,
        "build_field_queries",
        lambda service, field, question: captured.append(("queries", question)) or [question],
    )
    monkeypatch.setattr(
        pipeline,
        "embed_field_queries",
        lambda service, fields, question: captured.append(("embed", question))
        or {field: [[]] for field in fields},
    )

    job = asyncio.run(
        create_job(
            "how much is it?",
            "en",
            "test-client",
            standalone_question="Business Permit fees and payment amount",
        )
    )
    asyncio.run(pipeline.find_service(job))
    current = asyncio.run(get_job(job.id))
    asyncio.run(pipeline.check_evidence(current))

    assert captured
    assert all(question == "Business Permit fees and payment amount" for _, question in captured)
    assert all(question != "how much is it?" for _, question in captured)


def test_result_contract_adds_thread_metadata_and_focus_field(monkeypatch):
    install_repository(monkeypatch)
    job = asyncio.run(
        create_job(
            "What are the requirements for a business permit?",
            "en",
            "test-client",
            standalone_question="Business Permit requirements",
            thread_id="thread-1",
            turn_number=2,
            is_followup=True,
            focus_field="requirements",
        )
    )

    result = asyncio.run(generate(job))

    assert result["status"] == "sufficient"
    assert result["question"] == "What are the requirements for a business permit?"
    assert result["standalone_question"] == "Business Permit requirements"
    assert result["thread_id"] == "thread-1"
    assert result["turn_number"] == 2
    assert result["focus_field"] == "requirements"
    assert result["short_answer"]["field"] == "requirements"
    assert result["short_answer"]["text"] == "You need: Valid ID; Application form."


def test_run_job_logs_without_question_and_updates_thread_turn(monkeypatch):
    install_repository(monkeypatch)
    monkeypatch.setattr(pipeline, "STEP_MIN_MS", 0)
    logs = []
    completed = []
    monkeypatch.setattr(pipeline, "log_query", lambda *args, **kwargs: logs.append((args, kwargs)))
    monkeypatch.setattr(
        pipeline.threads,
        "complete_turn",
        lambda thread_id, **kwargs: completed.append((thread_id, kwargs)) or True,
    )
    job = asyncio.run(
        create_job(
            "What are the requirements for a business permit?",
            "en",
            "test-client",
            thread_id="thread-1",
            turn_number=2,
            is_followup=True,
        )
    )

    asyncio.run(pipeline.run_job(job.id))

    assert len(logs) == 1
    args, kwargs = logs[0]
    assert args[0] is None
    assert kwargs["thread_turn"] == 2
    assert kwargs["is_followup"] is True
    assert len(completed) == 1
    assert completed[0][0] == "thread-1"
    assert completed[0][1]["service_title"] == "Business Permit"
    assert completed[0][1]["decision"] == "sufficient"


def test_query_log_writes_trace_and_mode(monkeypatch):
    captured: dict = {}

    class FakeInsert:
        def __init__(self, payload: dict) -> None:
            captured["payload"] = payload

        def execute(self) -> None:
            return None

    class FakeTable:
        def insert(self, payload: dict) -> FakeInsert:
            return FakeInsert(payload)

    monkeypatch.setattr(log_query.__globals__["supabase"], "table", lambda name: FakeTable())
    trace = {"decision": "answered", "mode": "full"}

    log_query(None, "en", 12, "answered", None, SERVICE["id"], trace=trace, sarec_mode="full")

    assert captured["payload"]["trace"] == trace
    assert captured["payload"]["sarec_mode"] == "full"
    assert captured["payload"]["question"] is None
