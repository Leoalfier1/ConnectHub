import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.sarec.followup import _fallback_rewrite
from app.services.short_answer import build_short_answer
from app.services.topic import detect_focus_field

SERVICE = {
    "id": "sanitary-permit",
    "name": "sanitary_permit",
    "title": "Sanitary Permit",
    "name_i18n": {"en": "Sanitary Permit", "fil": "Sanitary Permit", "ceb": "Sanitary Permit"},
    "keywords": ["sanitary permit", "permit", "sanitary"],
}

SOURCE = {"id": "sample-guide", "title": "Sanitary Permit Guide (Sample)"}

ANSWER = {
    "intro": "The approved sample guide lists the details below.",
    "requirements": [
        "completed sanitary permit form",
        "sample food safety seminar certificate",
        "valid identification",
    ],
    "office": {"name": "City Health Office", "location": "Dapitan City"},
    "fees": {"amount": "₱150 sample fee", "note": "All figures are fictional."},
    "processing_time": "4 working days, sample",
    "conditions": "food establishments only; renewal follows a different checklist",
}

ASSESSMENT = [
    {"field": field, "status": "supported", "source_title": SOURCE["title"]}
    for field in ("fees", "requirements", "processing_time", "office", "conditions")
]

FIRST_QUESTION = "what are the requirements for a sanitary permit?"
FOLLOWUPS = [
    ("en", "how much is it?"),
    ("en", "how long does it take?"),
    ("en", "where do I go?"),
    ("en", "what are the conditions?"),
    ("ceb", "pila ang bayad?"),
    ("fil", "magkano po?"),
]


def standalone(question: str, language: str, previous: str) -> str:
    recent = [
        {
            "question": previous,
            "standalone_question": previous,
            "service_title": SERVICE["title"],
        }
    ]
    return _fallback_rewrite(question, recent, language, [SERVICE], SERVICE["keywords"])


def result_for(question: str, standalone_question: str, language: str, turn_number: int) -> dict:
    return {
        "status": "sufficient",
        "question": question,
        "detected_language": language,
        "answer_language": language,
        "service": SERVICE,
        "answer": ANSWER,
        "sources": [SOURCE],
        "checking_summary": {"assessment": ASSESSMENT},
        "turn_number": turn_number,
        "standalone_question": standalone_question,
    }


def print_turn(
    question: str,
    standalone_question: str,
    focus_field: str | None,
    short_answer: dict | None,
    decision: str,
) -> None:
    print(f"question: {question}")
    print(f"standalone_question: {standalone_question}")
    print(f"focus_field: {focus_field or 'none'}")
    print(f"short_answer: {short_answer['text'] if short_answer else 'none'}")
    print(f"decision: {decision}")
    print("-" * 72)


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    first_standalone = FIRST_QUESTION
    first_focus = detect_focus_field([FIRST_QUESTION, first_standalone], "en")
    first_result = result_for(FIRST_QUESTION, first_standalone, "en", 1)
    first_short = build_short_answer(first_result, first_focus, "en")
    print_turn(
        FIRST_QUESTION,
        first_standalone,
        first_focus,
        first_short,
        "full card (first question)",
    )

    previous = first_standalone
    for index, (language, question) in enumerate(FOLLOWUPS, start=2):
        rewritten = standalone(question, language, previous)
        focus = detect_focus_field([question, rewritten], language)
        result = result_for(question, rewritten, language, index)
        short = build_short_answer(result, focus, language)
        print_turn(
            question,
            rewritten,
            focus,
            short,
            "short answer" if short else "full card",
        )
        previous = rewritten
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
