from __future__ import annotations

import json
import os

from app.services import topic as topic_utils

TOPIC_NOT_COVERED_REASON = "topic_not_covered"
SUPPORTED_TOPICS = frozenset(topic_utils.TOPIC_ORDER)

DEFAULT_UNSUPPORTED_ASK_TERMS = {
    "en": [
        "discount",
        "senior citizen discount",
        "senior discount",
        "pwd discount",
        "exemption",
        "exempt",
        "refund",
        "penalty",
        "appeal",
        "deadline",
        "schedule",
        "online",
        "hotline",
        "status",
        "tracking",
        "free service",
        "free of charge",
    ],
    "fil": [
        "discount",
        "diskwento",
        "senior",
        "senior citizen",
        "pwd discount",
        "exemption",
        "exempt",
        "refund",
        "penalty",
        "appeal",
        "deadline",
        "schedule",
        "online",
        "hotline",
        "status",
        "tracking",
        "libre",
        "walay bayad",
    ],
    "ceb": [
        "discount",
        "diskwento",
        "senior",
        "senior citizen",
        "pwd discount",
        "exemption",
        "exempt",
        "refund",
        "penalty",
        "appeal",
        "deadline",
        "schedule",
        "online",
        "hotline",
        "status",
        "tracking",
        "libre",
        "walay bayad",
    ],
}

DEFAULT_ATTRIBUTE_QUESTION_WORDS = {
    "en": ["is there", "are there", "can i", "could i", "may i", "does", "do i"],
    "fil": ["may", "meron ba", "may ba", "mayroon ba", "pwede ba", "puwede ba"],
    "ceb": ["aduna", "naa ba", "anaa ba", "mahimo ba", "pwede ba"],
}


def _language(language: str | None) -> str:
    value = str(language or "").strip().casefold()
    return value if value in DEFAULT_UNSUPPORTED_ASK_TERMS else "en"


def _env_mapping(name: str) -> dict | None:
    raw = os.getenv(name)
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _terms_for_language(language: str) -> list[str]:
    merged = dict(DEFAULT_UNSUPPORTED_ASK_TERMS)
    configured = _env_mapping("SAREC_UNSUPPORTED_ASK_LEXICON")
    if configured is None:
        configured = _env_mapping("SAREC_TOPIC_NOT_COVERED_LEXICON")
    if isinstance(configured, dict):
        for key, value in configured.items():
            if key in merged and isinstance(value, list):
                merged[key] = [str(item) for item in value if str(item).strip()]
    return merged[language]


def _attribute_words(language: str) -> list[str]:
    defaults = dict(DEFAULT_ATTRIBUTE_QUESTION_WORDS)
    configured = _env_mapping("SAREC_UNSUPPORTED_ASK_QUESTION_WORDS")
    if isinstance(configured, dict):
        for key, value in configured.items():
            if key in defaults and isinstance(value, list):
                defaults[key] = [str(item) for item in value if str(item).strip()]
    return defaults[language]


def _service_terms(service: dict | None) -> set[str]:
    if not isinstance(service, dict):
        return set()
    values: list[str] = []
    for key in ("name", "short_name"):
        value = service.get(key)
        if value:
            values.append(str(value))
    names = service.get("name_i18n")
    if isinstance(names, dict):
        values.extend(str(value) for value in names.values() if value)
    keywords = service.get("keywords")
    if isinstance(keywords, list):
        values.extend(str(value) for value in keywords if value)
    return {topic_utils.normalize(value) for value in values if topic_utils.normalize(value)}


def _contains_term(normalized: str, tokens: set[str], term: str) -> bool:
    phrase = topic_utils.normalize(term)
    if not phrase:
        return False
    if " " in phrase:
        return phrase in normalized
    return phrase in tokens


def _requested_topics(question: str, language: str, mapping: dict | None) -> set[str]:
    topics: set[str] = set()
    if isinstance(mapping, dict):
        fields = mapping.get("requested_fields")
        if isinstance(fields, list):
            topics.update(str(field) for field in fields)
    topics.update(topic_utils.detect_rule_topics(question, language))
    return topics & SUPPORTED_TOPICS


def topic_not_covered(
    question: str,
    language: str | None,
    *,
    service: dict | None = None,
    mapping: dict | None = None,
) -> bool:
    text = topic_utils.normalize(str(question or ""))
    if not text:
        return False
    resolved_language = _language(language)
    tokens = set(text.split())
    service_terms = _service_terms(service)

    for term in _terms_for_language(resolved_language):
        if not _contains_term(text, tokens, term):
            continue
        normalized_term = topic_utils.normalize(term)
        if normalized_term in service_terms:
            continue
        return True

    if _requested_topics(str(question or ""), resolved_language, mapping):
        return False
    return any(_contains_term(text, tokens, word) for word in _attribute_words(resolved_language))
