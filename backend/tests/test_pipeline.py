import asyncio
import json

import pytest

from app.services import pipeline
from app.services.jobs import create_job, get_job
from app.services.limitation_text import build_limitation_texts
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
    monkeypatch.setattr(pipeline.repository, "get_document_fields", lambda document_id: fields)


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


def test_missing_field_is_insufficient(monkeypatch):
    fields = [field for field in FIELDS if field["field_key"] != "conditions"]
    install_repository(monkeypatch, fields=fields)
    job = make_job("What are the requirements for a business permit?")

    result = asyncio.run(generate(job))

    assert result["status"] == "insufficient"
    assert result["reason_code"] == "missing_fields"
    assert result["missing_fields"] == ["conditions"]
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
        ("missing_fields", "approved sources"),
        ("expired_source", "validity period"),
        ("no_service_match", "approved government service"),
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
