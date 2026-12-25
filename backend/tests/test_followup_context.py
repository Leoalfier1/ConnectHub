import asyncio
import json
from types import SimpleNamespace

from app.sarec import followup
from app.services import jobs, pipeline, threads
from app.services.jobs import create_job, get_job
from app.services.language import detect_followup_language
from app.services.topic import detect_requested_topics

SANITARY_ID = "11111111-1111-1111-1111-111111111111"
PWD_ID = "22222222-2222-2222-2222-222222222222"

SANITARY = {
    "id": SANITARY_ID,
    "name": "Sanitary Permit",
    "name_i18n": {"en": "Sanitary Permit", "fil": "Sanitary Permit", "ceb": "Sanitary Permit"},
    "keywords": ["sanitary permit", "sanitary"],
    "referral_office_name": "City Health Office",
    "referral_directory_url": "https://example.test/directory",
    "referral_contact_url": "https://example.test/contact",
}

PWD = {
    "id": PWD_ID,
    "name": "PWD ID",
    "name_i18n": {"en": "PWD ID", "fil": "PWD ID", "ceb": "PWD ID"},
    "keywords": ["pwd id", "pwd"],
}

SERVICES = [SANITARY, PWD]


class FakeLanguageModel:
    def predict(self, text, k=3):
        return ["__label__fil"], [0.99]


class NoLLM:
    def complete(self, prompt, schema, timeout_ms=None):
        raise RuntimeError("offline")


def _matched_turn():
    return SimpleNamespace(
        question="What are the requirements for a sanitary permit?",
        standalone_question="What are the requirements for a sanitary permit?",
        service_id=SANITARY_ID,
        service_title="Sanitary Permit",
        decision="sufficient",
    )


def test_fuzzy_topic_keywords_cover_typos_mixed_language_and_cebuano_office_words():
    assert detect_requested_topics("wher is the office?", "en") == ["office"]
    assert detect_requested_topics("pila?", "ceb") == ["fees"]
    assert detect_requested_topics("how long?", "en") == ["processing_time"]
    assert detect_requested_topics("asa ko pwede moadto?", "ceb") == ["office"]
    assert detect_requested_topics("aha ko pwede mo adto?", "ceb") == ["office"]


def test_short_followup_language_uses_previous_cebuano_turn():
    detected = detect_followup_language("aha ko pwede mo adto?", "en", "ceb", FakeLanguageModel())
    assert detected["language"] == "ceb"
    assert detected["method"] == "previous_turn"


def test_carry_context_reuses_previous_service_for_topic_only_followups():
    previous = _matched_turn()
    for question, language in (
        ("asa ko pwede moadto?", "ceb"),
        ("aha ko pwede mo adto?", "ceb"),
        ("pila?", "ceb"),
        ("how long?", "en"),
        ("unsa pa?", "ceb"),
    ):
        carried = followup.carry_context(
            question,
            [previous],
            language,
            services=SERVICES,
        )
        assert carried is not None, question
        assert carried[0]["id"] == SANITARY_ID
        assert "Sanitary Permit" in carried[1]


def test_carry_context_rejects_different_named_service_and_unsupported_previous_turn():
    previous = _matched_turn()
    assert followup.carry_context(
        "How much is a PWD ID?",
        [previous],
        "en",
        services=SERVICES,
    ) is None

    unsupported = SimpleNamespace(
        question="tell me a joke",
        standalone_question="tell me a joke",
        service_id=None,
        service_title=None,
        decision="unsupported",
    )
    assert followup.carry_context(
        "pila?",
        [previous, unsupported],
        "ceb",
        services=SERVICES,
    ) is None


def test_carry_context_expires_after_three_turns_without_a_match():
    history = [
        _matched_turn(),
        SimpleNamespace(question="pila?", service_id=None, service_title=None, decision="insufficient"),
        SimpleNamespace(question="unsa pa?", service_id=None, service_title=None, decision="insufficient"),
        SimpleNamespace(question="how long?", service_id=None, service_title=None, decision="insufficient"),
    ]
    assert followup.carry_context("pila?", history, "ceb", services=SERVICES) is None


def test_pipeline_carries_previous_service_when_mapping_finds_none(monkeypatch):
    jobs._jobs.clear()
    threads._threads.clear()
    calls = []

    def fake_map(question, language, services):
        calls.append(question)
        if "sanitary permit" in question.casefold():
            return {
                "service_id": SANITARY_ID,
                "confidence": 0.9,
                "method": "keyword",
                "matched_keywords": ["sanitary permit"],
                "requested_fields": ["office"],
            }
        return {
            "service_id": None,
            "confidence": 0.0,
            "method": "none",
            "matched_keywords": [],
            "requested_fields": ["office"],
        }

    monkeypatch.setattr(pipeline.repository, "get_services", lambda: SERVICES)
    monkeypatch.setattr(pipeline, "map_question", fake_map)

    thread = threads.create_thread("ceb")
    previous_turn = threads.add_turn(
        thread.id,
        question="What are the requirements for a sanitary permit?",
        standalone_question="What are the requirements for a sanitary permit?",
        service_title="Sanitary Permit",
        decision="sufficient",
    )
    assert previous_turn is not None
    threads.complete_turn(
        thread.id,
        turn_id=previous_turn.turn_id,
        service_id=SANITARY_ID,
        service_title="Sanitary Permit",
        decision="sufficient",
    )
    job = asyncio.run(
        create_job(
            "asa ko pwede moadto?",
            "ceb",
            "test-client",
            thread_id=thread.id,
            turn_number=2,
            is_followup=True,
            focus_field="office",
        )
    )
    asyncio.run(jobs.set_detected_language(job.id, "ceb"))
    current = asyncio.run(get_job(job.id))

    asyncio.run(pipeline.find_service(current))
    updated = asyncio.run(get_job(job.id))

    assert len(calls) == 2
    assert updated.service is not None
    assert updated.service.id == SANITARY_ID
    assert updated.context_carried is True
    assert "Sanitary Permit" in (updated.standalone_question or "")
    assert updated.evidence_summary["mapping"]["context_carried"] is True


def test_carried_limitation_keeps_compact_referral_and_no_evidence_values():
    jobs._jobs.clear()
    job = asyncio.run(
        create_job(
            "pila?",
            "ceb",
            "test-client",
            turn_number=2,
            is_followup=True,
            focus_field="fees",
        )
    )
    summary = {
        "service": SANITARY,
        "decision": {"status": "insufficient", "reason_code": "missing_fields"},
        "missing_fields": ["fees"],
        "assessment": [],
        "fields": {},
        "sources": [],
        "mapping": {},
        "retrieval": {},
        "selective_retrieval": {},
        "timings": {},
    }
    asyncio.run(jobs.set_evidence_summary(job.id, summary))
    asyncio.run(jobs.set_context_carried(job.id, True))
    current = asyncio.run(get_job(job.id))

    asyncio.run(pipeline.prepare_answer(current))
    result = asyncio.run(get_job(job.id)).result
    payload = json.dumps(result)

    assert result["status"] == "insufficient"
    assert result["context_carried"] is True
    assert "bayad" in result["short_notice"]
    assert result["compact_referral"]["office_name"] == "City Health Office"
    assert [link["key"] for link in result["compact_referral"]["links"]] == ["directory", "contact"]
    assert '"answer":' not in payload
    assert "₱150" not in payload
