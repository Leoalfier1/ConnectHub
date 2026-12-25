import pytest

from app.schemas.ask import SufficientResult
from app.services.short_answer import build_short_answer, build_short_notice
from app.services.topic import detect_focus_field, detect_focus_fields

SERVICE = {"id": "service-1", "name": "sanitary_permit", "title": "Sanitary Permit"}
SOURCE = {"id": "source-1", "title": "Sanitary Permit Guide", "office": "City Hall", "status": "approved", "is_sample": False, "referenced_fields": []}
ASSESSMENT = [
    {"field": field, "status": "supported", "source_title": SOURCE["title"]}
    for field in ("fees", "requirements", "processing_time", "office", "conditions")
]


def make_result(*, turn_number=2, **overrides):
    answer = {
        "intro": "Approved details.",
        "requirements": ["Valid ID.", "Application form"],
        "office": {"name": "Dapitan City Business Permit Office.", "location": "City Hall."},
        "fees": {"amount": "₱500.00", "note": "Processing fee."},
        "processing_time": "3 working days.",
        "conditions": "Submit original documents.",
    }
    result = {
        "status": "sufficient",
        "question": "What do I need?",
        "detected_language": "en",
        "answer_language": "en",
        "language_fallback": False,
        "service": SERVICE,
        "answer": answer,
        "is_sample": False,
        "sources": [SOURCE],
        "official_portal": None,
        "checking_summary": {"assessment": ASSESSMENT},
        "generated_at": "2026-01-15T09:30:00.000Z",
        "thread_id": "thread-1",
        "turn_number": turn_number,
        "standalone_question": "Sanitary Permit requirements",
        "focus_field": "requirements",
    }
    result.update(overrides)
    return result


EXPECTED = {
    "en": {
        "fees": "The Sanitary Permit fee is ₱500.00 (Processing fee).",
        "processing_time": "Sanitary Permit takes 3 working days.",
        "office": "Go to Dapitan City Business Permit Office, City Hall.",
        "requirements": "You need: Valid ID; Application form.",
        "conditions": "Conditions: Submit original documents.",
    },
    "fil": {
        "fees": "Ang bayad sa Sanitary Permit ay ₱500.00 (Processing fee).",
        "processing_time": "Ang Sanitary Permit ay inaabot ng 3 working days.",
        "office": "Pumunta sa Dapitan City Business Permit Office, City Hall.",
        "requirements": "Kailangan mo ng: Valid ID; Application form.",
        "conditions": "Mga kondisyon: Submit original documents.",
    },
    "ceb": {
        "fees": "Ang bayad sa Sanitary Permit kay ₱500.00 (Processing fee).",
        "processing_time": "Ang Sanitary Permit molungtad og 3 working days.",
        "office": "Adto sa Dapitan City Business Permit Office, City Hall.",
        "requirements": "Kinahanglan nimo: Valid ID; Application form.",
        "conditions": "Mga kondisyon: Submit original documents.",
    },
}


@pytest.mark.parametrize("language", ["en", "fil", "ceb"])
@pytest.mark.parametrize("field", ["fees", "processing_time", "office", "requirements", "conditions"])
def test_build_short_answer_for_topic_and_language(language, field):
    result = make_result()
    short = build_short_answer(result, field, language)

    assert short == {
        "text": EXPECTED[language][field],
        "field": field,
        "fields": [field],
        "source_title": SOURCE["title"],
    }


def test_multiple_topics_produce_one_sentence_each():
    short = build_short_answer(make_result(), ["fees", "processing_time"], "en")

    assert short["fields"] == ["fees", "processing_time"]
    assert short["text"] == (
        "The Sanitary Permit fee is ₱500.00 (Processing fee). "
        "Sanitary Permit takes 3 working days."
    )


def test_bare_service_produces_prompt_without_values():
    short = build_short_answer(make_result(), [], "en")

    assert short["text"] == "What would you like to know about the Sanitary Permit?"
    assert short["fields"] == []


@pytest.mark.parametrize(
    ("field", "answer_key", "value"),
    [
        ("fees", "fees", {"amount": "", "note": "Processing fee."}),
        ("processing_time", "processing_time", ""),
        ("office", "office", {"name": "", "location": "City Hall."}),
        ("requirements", "requirements", []),
        ("conditions", "conditions", ""),
    ],
)
def test_missing_value_falls_back_to_full_card(field, answer_key, value):
    result = make_result()
    result["answer"] = {**result["answer"], answer_key: value}

    assert build_short_answer(result, field, "en") is None


def test_first_question_has_sentence_answer_and_unsupported_field_does_not():
    first = make_result(turn_number=1, focus_field="fees")

    assert build_short_answer(first, "fees", "en")["text"] == EXPECTED["en"]["fees"]
    assert build_short_answer(make_result(), "validity", "en") is None


def test_unsupported_assessment_never_produces_answer_value():
    result = make_result(
        checking_summary={
            "assessment": [
                {"field": "fees", "status": "missing", "source_title": SOURCE["title"]}
            ]
        }
    )

    short = build_short_answer(result, "fees", "en")

    assert short["text"] == "What would you like to know about the Sanitary Permit?"
    assert short["fields"] == []


def test_multiple_topics_have_no_focus_field():
    assert (
        detect_focus_field(
            [
                "How much are the requirements?",
                "Sanitary Permit fees and requirements",
            ],
            "en",
        )
        is None
    )
    assert detect_focus_field(["how much is it?", "Sanitary Permit: and how much is it?"], "en") == "fees"
    assert detect_focus_fields(
        ["How much are the requirements?", "Sanitary Permit fees and requirements"],
        "en",
    ) == ["fees", "requirements"]


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "We could not confirm the fee for Sanitary Permit from approved sources."),
        ("fil", "Hindi namin nakumpirma ang bayad para sa Sanitary Permit mula sa mga aprubadong pinagkukunan."),
        ("ceb", "Wala namo makumpirma ang bayad para sa Sanitary Permit gikan sa giaprobahang mga tinubdan."),
    ],
)
def test_short_notice(language, expected):
    result = make_result(status="insufficient")

    assert build_short_notice(result, "fees", language) == expected
    assert build_short_notice(make_result(turn_number=1), "fees", language) == expected
    assert build_short_notice(result, "validity", language) is None


def test_old_result_shape_still_validates_without_new_fields():
    old = make_result()
    old.pop("focus_field")

    validated = SufficientResult.model_validate(old)
    dumped = validated.model_dump(exclude_none=True)

    assert "short_answer" not in dumped
    assert dumped["answer"] == old["answer"]
    assert dumped["checking_summary"] == old["checking_summary"]
