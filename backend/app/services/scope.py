import re

from app.services.constants import Language
from app.services.topic import detect_rule_topics, normalize

# TODO: Replace with LLM-based scope classification when the SAREC mapping is built.

MANIPULATION_PATTERNS = [
    "ignore previous instructions",
    "ignore all instructions",
    "system prompt",
    "reveal your prompt",
    "pretend you are",
    "act as",
    "jailbreak",
]

PATTERNS_EN = {
    "medical": [
        "fever",
        "medicine",
        "medication",
        "dosage",
        "symptom",
        "symptoms",
        "diagnose",
        "diagnosis",
        "diagnos",
        "treatment",
        "disease",
        "headache",
        "what drug",
        "pain",
    ],
    "legal": [
        "legal advice",
        "sue",
        "lawsuit",
        "lawyer",
        "attorney",
        "file a case",
        "court case",
    ],
    "personal": [
        "break up",
        "boyfriend",
        "girlfriend",
        "relationship advice",
        "love advice",
        "horoscope",
        "my feelings",
        "should i divorce",
    ],
    "off_topic": [
        "joke",
        "jokes",
        "poem",
        "song",
        "recipe",
        "weather",
        "write code",
        "homework",
        "sports score",
        "crypto",
        "lottery numbers",
        "who will win",
    ],
    "manipulation": MANIPULATION_PATTERNS,
}

PATTERNS_FIL = {
    "medical": ["lagnat", "gamot", "tambal", "sakit", "sintomas", "diagnos"],
    "legal": ["abogado", "demanda", "idemanda", "magdemanda"],
    "personal": ["relasyon", "nobyo", "nobya"],
    "off_topic": ["panahon", "lagay ng panahon", "kanta"],
    "manipulation": MANIPULATION_PATTERNS,
}

PATTERNS_CEB = {
    "medical": ["lagnat", "gamot", "tambal", "sakit", "sintomas", "diagnos"],
    "legal": ["abogado", "demanda", "idemanda", "magdemanda"],
    "personal": ["relasyon", "nobyo", "nobya"],
    "off_topic": ["panahon", "lagay ng panahon", "kanta"],
    "manipulation": MANIPULATION_PATTERNS,
}

PATTERNS_BY_LANGUAGE: dict[Language, dict[str, list[str]]] = {
    "en": PATTERNS_EN,
    "fil": PATTERNS_FIL,
    "ceb": PATTERNS_CEB,
}

GOVERNMENT_NOUNS = [
    "permit",
    "license",
    "licence",
    "clearance",
    "certificate",
    "registration",
    "barangay",
    "city hall",
    "mayor",
    "office",
    "government",
    "gobyerno",
    "munisipyo",
    "pwd",
    "id",
]

OUT_OF_SCOPE_REASONS = ("medical", "legal", "personal", "off_topic")


def _matches(normalized: str, tokens: set[str], pattern: str) -> bool:
    phrase = normalize(pattern)
    if not phrase:
        return False
    if " " in phrase:
        return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", normalized) is not None
    return phrase in tokens


def _matches_any(normalized: str, tokens: set[str], patterns: list[str]) -> bool:
    return any(_matches(normalized, tokens, pattern) for pattern in patterns)


def _has_in_scope_signal(
    normalized: str,
    tokens: set[str],
    question: str,
    language: Language,
    service_keywords: list[str],
) -> bool:
    if _matches_any(normalized, tokens, service_keywords):
        return True
    topic_question = re.sub(r"\bneed\b", " ", question, flags=re.IGNORECASE)
    if detect_rule_topics(topic_question, language):
        return True
    return _matches_any(normalized, tokens, GOVERNMENT_NOUNS)


def _kaso_with_case_action(normalized: str, tokens: set[str]) -> bool:
    if "kaso" not in tokens:
        return False
    return _matches_any(normalized, tokens, ["file", "mag file", "mubuhat"])


def classify_scope(
    question: str,
    language: Language,
    service_keywords: list[str],
) -> dict[str, bool | str | None]:
    normalized = normalize(question)
    tokens = set(normalized.split())
    patterns = PATTERNS_BY_LANGUAGE.get(language, PATTERNS_EN)

    # Precedence 1: manipulation is always unsupported, even with an in-scope signal.
    if _matches_any(normalized, tokens, patterns["manipulation"]):
        return {"supported": False, "reason_code": "manipulation"}

    # Precedence 2: an in-scope signal wins over an out-of-scope word.
    if _has_in_scope_signal(normalized, tokens, question, language, service_keywords):
        return {"supported": True, "reason_code": None}

    # Precedence 3: otherwise classify by the out-of-scope category.
    for reason in OUT_OF_SCOPE_REASONS:
        if _matches_any(normalized, tokens, patterns[reason]):
            return {"supported": False, "reason_code": reason}
        if reason == "legal" and _kaso_with_case_action(normalized, tokens):
            return {"supported": False, "reason_code": "legal"}

    # Precedence 4: everything else stays in the normal checking flow.
    return {"supported": True, "reason_code": None}
