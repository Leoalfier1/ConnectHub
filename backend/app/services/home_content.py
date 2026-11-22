from app.services.constants import MAX_QUESTION_LENGTH

SUGGESTED_QUESTIONS = {
    "en": [
        {"id": "business-permit-requirements", "text": "Business permit requirements"},
        {"id": "pwd-id-renewal-fees", "text": "PWD ID renewal fees"},
        {"id": "what-can-i-ask", "text": "What can I ask?"},
    ],
    "fil": [
        {"id": "business-permit-requirements", "text": "Mga kinakailangan sa business permit"},
        {"id": "pwd-id-renewal-fees", "text": "Mga bayarin sa pag-renew ng PWD ID"},
        {"id": "what-can-i-ask", "text": "Ano ang maaari kong tanong?"},
    ],
    "ceb": [
        {"id": "business-permit-requirements", "text": "Mga kinahanglanon sa business permit"},
        {"id": "pwd-id-renewal-fees", "text": "Mga bayad sa pagbag-o sa PWD ID"},
        {"id": "what-can-i-ask", "text": "Unsay akong mapangutana?"},
    ],
}


def get_suggested_questions(language: str) -> list[dict[str, str]]:
    questions = SUGGESTED_QUESTIONS.get(language, SUGGESTED_QUESTIONS["en"])
    return [dict(question) for question in questions]


def get_max_question_length() -> int:
    return MAX_QUESTION_LENGTH
