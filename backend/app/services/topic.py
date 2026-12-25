import logging
import os
import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.services.constants import Language

logger = logging.getLogger(__name__)

TOPIC_ORDER = ["fees", "requirements", "processing_time", "office", "conditions"]

BASE_KEYWORDS = {
    "fees": [
        "bayad", "fee", "fees", "magkano", "pila", "pilay", "pila ang bayad", "cost",
        "price", "how much", "gasto", "pay",
    ],
    "requirements": [
        "requirements", "requirement", "kinahanglanon", "kailangan", "kinakailangan",
        "dokumento", "documents", "need", "bring", "dalhin", "dad-on", "dalhon",
    ],
    "processing_time": [
        "unsa kadugay", "gaano katagal", "how long", "processing time", "kadugay",
        "adlaw", "days", "pila ka adlaw", "pila kadugay", "ilang araw",
    ],
    "office": [
        "asa", "aha", "diin", "adto", "moadto", "mo adto", "mo punta", "need mo punta",
        "punta", "saan", "pupunta", "where", "go", "office", "opisina", "tanggapan",
    ],
    "conditions": [
        "kondisyon", "kundisyon", "conditions", "eligibility", "eligible", "who can",
        "sino", "kinsa",
    ],
}

LANGUAGE_KEYWORDS = {
    "ceb": {
        "fees": ["pila", "pilay", "bayad", "gasto", "kuha og"],
        "requirements": ["kinahanglan", "dad-on", "dalhon"],
        "processing_time": ["unsa kadugay", "kadugay", "pila ka adlaw", "pila kadugay"],
        "office": ["asa", "aha", "diin", "adto", "moadto", "punta", "mo punta", "need mo punta", "opisina"],
        "conditions": ["kondisyon", "kinsa"],
    },
    "fil": {
        "fees": ["magkano", "bayad", "presyo"],
        "requirements": ["kailangan", "dalhin"],
        "processing_time": ["gaano katagal", "ilang araw"],
        "office": ["saan", "pupunta", "punta", "tanggapan"],
        "conditions": ["kundisyon", "sino"],
    },
    "en": {
        "fees": ["how much", "cost", "price", "pay"],
        "requirements": ["need", "bring", "documents"],
        "processing_time": ["how long", "days"],
        "office": ["where", "go", "office"],
        "conditions": ["who can", "conditions", "eligible"],
    },
}

TOPIC_DESCRIPTORS = {
    "fees": [
        "What is the fee or cost?",
        "Magkano ang bayad?",
        "Pila ang bayad?",
    ],
    "requirements": [
        "What documents or requirements are needed?",
        "Ano ang mga kailangan?",
        "Unsa ang kinahanglan?",
    ],
    "processing_time": [
        "How long does processing take?",
        "Gaano katagal ang pagproseso?",
        "Unsa kadugay ang pagproseso?",
    ],
    "office": [
        "Where is the office to go?",
        "Saan ang tanggapan?",
        "Asa ang opisina?",
    ],
    "conditions": [
        "Who can apply and what are the conditions?",
        "Sino ang qualified at ano ang kundisyon?",
        "Kinsa ang qualified ug unsa ang kondisyon?",
    ],
}

_DESCRIPTOR_TEXTS = [
    sentence for topic in TOPIC_ORDER for sentence in TOPIC_DESCRIPTORS[topic]
]
_descriptor_vectors: list[list[float]] | None = None
_descriptor_lock = threading.Lock()


@dataclass(frozen=True)
class TopicConfig:
    min_similarity: float = 0.55
    margin: float = 0.05


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def topic_config_from_env() -> TopicConfig:
    return TopicConfig(
        min_similarity=min(1.0, max(0.0, _env_float("SAREC_TOPIC_MIN_SIM", 0.55))),
        margin=min(1.0, max(0.0, _env_float("SAREC_TOPIC_MARGIN", 0.05))),
    )


def normalize(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold(), flags=re.UNICODE).split())


def _edit_distance(left: str, right: str, limit: int) -> bool:
    if left == right:
        return True
    previous = list(range(len(right) + 1))
    for left_index, left_char in enumerate(left, start=1):
        current = [left_index]
        for right_index, right_char in enumerate(right, start=1):
            current.append(
                min(
                    previous[right_index] + 1,
                    current[right_index - 1] + 1,
                    previous[right_index - 1] + (left_char != right_char),
                )
            )
        if min(current) > limit:
            return False
        previous = current
    return previous[-1] <= limit


def _word_matches(token: str, keyword: str) -> bool:
    if token == keyword:
        return True
    if len(keyword) >= 7:
        return _edit_distance(token, keyword, 2)
    if len(keyword) >= 4:
        return _edit_distance(token, keyword, 1)
    return False


def _keyword_matches(normalized: str, tokens: set[str], keyword: str) -> bool:
    phrase = normalize(keyword)
    if not phrase:
        return False
    if " " not in phrase:
        return any(_word_matches(token, phrase) for token in tokens)
    if phrase in normalized:
        return True
    phrase_tokens = phrase.split()
    question_tokens = normalized.split()
    width = len(phrase_tokens)
    return any(
        all(_word_matches(question_tokens[index + offset], phrase_tokens[offset]) for offset in range(width))
        for index in range(len(question_tokens) - width + 1)
    )


def _matches_topics(normalized: str, tokens: set[str], keywords_by_topic: dict[str, list[str]]) -> list[str]:
    detected: list[str] = []
    for topic in TOPIC_ORDER:
        keywords = keywords_by_topic.get(topic, [])
        if any(_keyword_matches(normalized, tokens, keyword) for keyword in keywords):
            detected.append(topic)
    return detected


def _filtered_base_keywords(language: Language) -> dict[str, list[str]]:
    filtered: dict[str, list[str]] = {}
    for topic, keywords in BASE_KEYWORDS.items():
        own = set(LANGUAGE_KEYWORDS.get(language, {}).get(topic, []))
        other_specific = {
            keyword
            for other_language, mapping in LANGUAGE_KEYWORDS.items()
            if other_language != language
            for keyword in mapping.get(topic, [])
        }
        filtered[topic] = [
            keyword for keyword in keywords if keyword in own or keyword not in other_specific
        ]
    return filtered


def _rule_topics(question: str, language: Language) -> list[str]:
    normalized = normalize(question)
    tokens = set(normalized.split())
    detected = _matches_topics(normalized, tokens, LANGUAGE_KEYWORDS.get(language, {}))
    for topic in _matches_topics(normalized, tokens, _filtered_base_keywords(language)):
        if topic not in detected:
            detected.append(topic)
    return [topic for topic in TOPIC_ORDER if topic in detected]


class TopicEmbedder(Protocol):
    def embed(self, query: str) -> list[float]: ...

    def embed_many(self, queries: list[str]) -> list[list[float]]: ...


def _get_embedder():
    from app.services.query_embedder import get_query_embedder

    return get_query_embedder()


def _encode_many(texts: list[str], embedder: TopicEmbedder) -> list[list[float]]:
    batch = getattr(embedder, "embed_many", None)
    if callable(batch):
        vectors = [list(vector) for vector in batch(list(texts))]
    else:
        vectors = [list(embedder.embed(text)) for text in texts]
    if len(vectors) != len(texts):
        raise RuntimeError("embedding batch size mismatch")
    return vectors


def warm_topic_descriptors(embedder: TopicEmbedder | None = None) -> int:
    global _descriptor_vectors
    with _descriptor_lock:
        if _descriptor_vectors is not None:
            return len(TOPIC_ORDER)
        active = embedder or _get_embedder()
        vectors = _encode_many(_DESCRIPTOR_TEXTS, active)
        _descriptor_vectors = vectors
        return len(TOPIC_ORDER)


def reset_topic_descriptor_cache() -> None:
    global _descriptor_vectors
    with _descriptor_lock:
        _descriptor_vectors = None


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sum(a * a for a in left) ** 0.5
    right_norm = sum(b * b for b in right) ** 0.5
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def _embedding_topic(question: str, embedder: TopicEmbedder | None) -> str | None:
    text = normalize(question)
    if not text:
        return None
    config = topic_config_from_env()
    if embedder is None:
        from app.services.query_embedder import warmup_enabled

        if not warmup_enabled():
            return None
    active = embedder or _get_embedder()
    try:
        warm_topic_descriptors(active)
        with _descriptor_lock:
            descriptors = [list(vector) for vector in (_descriptor_vectors or [])]
        question_vector = list(active.embed(text))
    except Exception as exc:
        logger.warning("Topic embedding fallback unavailable: %s", type(exc).__name__)
        return None
    if len(descriptors) != len(_DESCRIPTOR_TEXTS) or not question_vector:
        return None
    scores: dict[str, float] = {}
    offset = 0
    for topic in TOPIC_ORDER:
        topic_vectors = descriptors[offset:offset + len(TOPIC_DESCRIPTORS[topic])]
        scores[topic] = max(
            (_cosine(question_vector, vector) for vector in topic_vectors),
            default=0.0,
        )
        offset += len(TOPIC_DESCRIPTORS[topic])
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if not ranked:
        return None
    best_topic, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    if best_score < config.min_similarity:
        return None
    if best_score - second_score < config.margin:
        return None
    return best_topic


def detect_rule_topics(question: str, language: Language) -> list[str]:
    return _rule_topics(question, language)


def detect_requested_topics(
    question: str,
    language: Language,
    embedder: TopicEmbedder | None = None,
) -> list[str]:
    detected = _rule_topics(question, language)
    if detected:
        return detected
    fallback = _embedding_topic(question, embedder)
    return [fallback] if fallback else []


def detect_focus_fields(
    questions: Sequence[str],
    language: Language,
    embedder: TopicEmbedder | None = None,
) -> list[str]:
    detected: list[str] = []
    for question in questions:
        for topic in _rule_topics(question, language):
            if topic not in detected:
                detected.append(topic)
    if detected:
        return [topic for topic in TOPIC_ORDER if topic in detected]
    fallback = _embedding_topic(questions[-1] if questions else "", embedder)
    return [fallback] if fallback else []


def detect_focus_field(questions: Sequence[str], language: Language) -> str | None:
    fields = detect_focus_fields(questions, language)
    return fields[0] if len(fields) == 1 else None
