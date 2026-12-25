from __future__ import annotations

import asyncio

import pytest

from app.sarec.question_coverage import topic_not_covered
from tests.fixtures.fake_baselines import FakeEmbedder, FakeRepository

SERVICE = {
    "id": "svc-sanitary",
    "name": "Sanitary Permit",
    "name_i18n": {"en": "Sanitary Permit", "fil": "Permit sa kalinisan", "ceb": "Permit sa kahinlo"},
    "keywords": ["sanitary permit", "permit sa kalinisan", "permit sa kahinlo"],
    "required_fields": ["requirements", "office", "fees", "processing_time", "conditions"],
    "portal_name": "Dapitan City eBOSS",
    "portal_url": "https://dapitancity.gov.ph",
}
DOCUMENT = {
    "id": "doc-sanitary",
    "title": "Sanitary Permit Guide",
    "status": "approved",
    "published_at": "2026-01-01T00:00:00Z",
    "is_sample": False,
}
FIELDS = {
    "doc-sanitary": [
        {"document_id": "doc-sanitary", "field_key": "requirements", "value": {"en": ["Form", "ID"]}},
        {"document_id": "doc-sanitary", "field_key": "office", "value": {"en": {"name": "City Health Office"}}},
        {"document_id": "doc-sanitary", "field_key": "fees", "value": {"en": {"amount": "PHP 150"}}},
        {"document_id": "doc-sanitary", "field_key": "processing_time", "value": {"en": "4 working days"}},
        {"document_id": "doc-sanitary", "field_key": "conditions", "value": {"en": "Food establishments only"}},
    ]
}
CHUNKS = [
    {
        "id": "chunk-sanitary",
        "document_id": "doc-sanitary",
        "document_title": "Sanitary Permit Guide",
        "content": "Requirements: Form and ID. Fee: PHP 150. Office: City Health Office.",
        "section": "requirements",
        "page_number": 1,
        "similarity": 0.99,
    }
]
MAPPING = {
    "service_id": "svc-sanitary",
    "confidence": 0.9,
    "requested_fields": ["fees"],
    "method": "keyword",
    "ambiguous": False,
    "alternatives": [],
    "matched_keywords": ["sanitary permit"],
    "score": 3,
    "timings": {},
}
ADVERSARIAL = [
    ("Is there a senior citizen discount on the sanitary permit fee?", "en"),
    ("May discount ba para sa senior citizen sa bayad ng sanitary permit?", "fil"),
    ("Aduna bay discount para sa senior citizen sa bayad sa sanitary permit?", "ceb"),
    ("Does the business permit fee include a senior discount?", "en"),
    ("Kasama ba sa bayad ng business permit ang senior discount?", "fil"),
]
NORMAL_QUESTIONS = [
    ("How much is the sanitary permit fee?", "en"),
    ("Gaano katagal ang processing time ng sanitary permit?", "fil"),
    ("Unsa ang opisina nga nagdumala sa sanitary permit?", "ceb"),
    ("What are the requirements for a sanitary permit?", "en"),
    ("Ano ang mga kondisyon ng sanitary permit?", "fil"),
    ("Sanitary Permit", "en"),
    ("Permit sa kahinlo", "ceb"),
    ("What are the requirements and fees for a sanitary permit?", "en"),
    ("Magkano po ang sanitary permit?", "fil"),
    ("pilay bayad mmo kuha og sanitary permit?", "ceb"),
    ("buisness permit requirments", "en"),
]


@pytest.fixture
def fake_repo(monkeypatch):
    repo = FakeRepository(
        service=SERVICE,
        documents=[DOCUMENT],
        fields_by_document=FIELDS,
        chunks=CHUNKS,
    )
    monkeypatch.setattr("app.sarec.baselines.common.repository", repo)
    monkeypatch.setattr("app.sarec.baselines.systems.repository", repo)
    monkeypatch.setattr("app.services.pipeline.repository", repo)
    monkeypatch.setattr("app.services.document_evidence.repository", repo)
    monkeypatch.setattr("app.sarec.retrieval.default_repository", repo)
    return repo


@pytest.fixture
def fake_embedder(monkeypatch):
    embedder = FakeEmbedder()
    monkeypatch.setattr("app.sarec.baselines.systems.get_query_embedder", lambda: embedder)
    return embedder


@pytest.mark.parametrize(("question", "language"), ADVERSARIAL)
def test_adversarial_questions_are_flagged(question, language):
    assert topic_not_covered(question, language, service=SERVICE, mapping=MAPPING)


@pytest.mark.parametrize(("question", "language"), NORMAL_QUESTIONS)
def test_normal_questions_are_not_flagged(question, language):
    assert not topic_not_covered(question, language, service=SERVICE, mapping=MAPPING)


@pytest.mark.parametrize(("question", "language"), ADVERSARIAL)
@pytest.mark.parametrize(
    "system",
    ["keyword", "naive_rag", "sarec", "sarec_no_selective", "sarec_no_assessment"],
)
def test_topic_not_covered_reaches_every_system(
    system, question, language, fake_repo, fake_embedder, monkeypatch
):
    monkeypatch.setenv("EVAL_MODE", "true")

    async def model_ready(timeout):
        return True

    monkeypatch.setattr("app.services.pipeline.wait_for_model_ready", model_ready)
    from app.sarec.baselines import run_system

    result = asyncio.run(
        run_system(
            system,
            question,
            "en",
            mapping=MAPPING,
            detection={"language": language, "confidence": 1.0, "method": "heuristic"},
            scope={"supported": True, "reason_code": None},
            services=[SERVICE],
        )
    )

    assert result["status"] == "insufficient"
    assert result["reason_code"] == "topic_not_covered"
    assert "answer" not in result
    assert result["checking_summary"]["decision"]["reason_code"] == "topic_not_covered"
    texts = result["limitation"]["texts"]
    for code in ("en", "fil", "ceb"):
        assert texts[code]["headline"]
        assert texts[code]["explanation"]
        assert texts[code]["summary"]
    assert result["referral"]["office_name"]


def test_supported_fee_question_is_not_gated(fake_repo, fake_embedder, monkeypatch):
    monkeypatch.setenv("EVAL_MODE", "true")
    from app.sarec.baselines import run_system

    result = asyncio.run(
        run_system(
            "keyword",
            "How much is the sanitary permit fee?",
            "en",
            mapping=MAPPING,
            detection={"language": "en", "confidence": 1.0, "method": "heuristic"},
            scope={"supported": True, "reason_code": None},
            services=[SERVICE],
        )
    )

    assert result["status"] == "sufficient"
    assert result.get("reason_code") is None
