import re

from app.services.constants import Language

# TODO: replace this keyword heuristic with LLM-based Service & Requirement Mapping.

TOPIC_ORDER = ["fees", "requirements", "processing_time", "office", "conditions"]

BASE_KEYWORDS = {
    "fees": ["bayad", "fee", "fees", "magkano", "pila ang bayad", "cost", "gasto"],
    "requirements": [
        "requirements",
        "requirement",
        "kinahanglanon",
        "kailangan",
        "kinakailangan",
        "dokumento",
        "documents",
    ],
    "processing_time": [
        "unsa kadugay",
        "gaano katagal",
        "how long",
        "processing time",
        "adlaw",
        "days",
    ],
    "office": ["asa", "saan", "where", "office", "opisina", "tanggapan"],
    "conditions": ["kondisyon", "conditions", "eligibility"],
}

LANGUAGE_KEYWORDS = {
    "ceb": {"fees": ["pila"], "processing_time": ["kadugay"], "office": ["asa"]},
    "fil": {"fees": ["magkano"], "processing_time": ["gaano katagal"], "office": ["saan"]},
    "en": {"fees": ["how much"], "processing_time": ["how long"], "office": ["where"]},
}


def normalize(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold(), flags=re.UNICODE).split())


def detect_requested_topics(question: str, language: Language) -> list[str]:
    normalized = normalize(question)
    tokens = set(normalized.split())
    detected: list[str] = []

    for topic in TOPIC_ORDER:
        keywords = list(BASE_KEYWORDS[topic])
        keywords.extend(LANGUAGE_KEYWORDS.get(language, {}).get(topic, []))
        matched = any(
            keyword in normalized if " " in keyword else keyword in tokens
            for keyword in keywords
        )
        if matched:
            detected.append(topic)

    return detected
