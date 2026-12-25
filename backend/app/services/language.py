import logging
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Protocol, TypedDict

from app.services.constants import Language

logger = logging.getLogger(__name__)

CEBUANO_KEYWORDS = (
    "unsa", "asa", "pila", "pilay", "unsaon", "kinahanglan", "naa", "nako",
    "bag-ong", "kadugay", "adlaw", "karon", "mahimo", "adto", "moadto", "og", "ug",
    "mmo", "mo", "ko", "kuha", "punta", "aha", "gyud", "bayad", "pwede", "dili",
    "ngano", "diin", "dad-on", "dalhon", "opisina", "ang", "sa",
)
FILIPINO_KEYWORDS = (
    "ano", "paano", "magkano", "saan", "kailangan", "ako", "bagong", "gaano",
    "katagal", "araw", "ngayon", "pwede", "maaari", "po", "ba", "pumunta", "pupunta",
    "naman", "yung", "ang", "ng", "sa", "bayad",
)
ENGLISH_KEYWORDS = (
    "what", "how", "where", "when", "why", "who", "which", "is", "are", "was", "were",
    "do", "does", "did", "can", "could", "will", "would", "the", "a", "an", "and", "or",
    "of", "for", "to", "in", "on", "at", "with", "my", "i", "please", "need", "about",
    "much", "bring", "pay", "go", "get", "take", "long", "tell", "me", "joke", "jokes",
)
CONTENT_STOPWORDS = frozenset({
    "permit", "permits", "sanitary", "clearance", "clearances", "id", "pwd", "barangay",
    "requirements", "requirement", "fee", "fees", "form", "forms", "office", "offices",
    "opisina", "tanggapan", "business", "building", "tricycle", "health", "city", "hall",
    "document", "documents", "valid", "identification", "processing", "sample", "guide",
})
ENGLISH_FUNCTION_WORDS = frozenset({
    "what", "how", "where", "when", "why", "who", "which", "is", "are", "was", "were",
    "do", "does", "did", "can", "could", "will", "would", "the", "a", "an", "and", "or",
    "of", "for", "to", "in", "on", "at", "with", "my", "i", "please", "need", "about",
    "much", "tell", "me",
})
SHARED_MARKERS = frozenset({"ang", "sa", "bayad", "pwede", "punta"})
WORD_PATTERN = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*", re.UNICODE)
MARKER_SETS: dict[Language, frozenset[str]] = {
    "ceb": frozenset(CEBUANO_KEYWORDS),
    "fil": frozenset(FILIPINO_KEYWORDS),
    "en": frozenset(ENGLISH_KEYWORDS),
}
LABEL_TO_LANGUAGE = {
    "ceb": "ceb", "tl": "fil", "fil": "fil", "en": "en",
    "__label__ceb": "ceb", "__label__tl": "fil", "__label__fil": "fil", "__label__en": "en",
}
LANGUAGE_ORDER: tuple[Language, ...] = ("ceb", "fil", "en")
PHILIPPINE_LANGUAGES: tuple[Language, ...] = ("ceb", "fil")
MODEL_K = 3


def _char_ngrams(token: str) -> set[str]:
    if len(token) < 3:
        return {token}
    padded = f"^{token}$"
    grams: set[str] = set()
    for size in (3, 4):
        grams.update(padded[index:index + size] for index in range(len(padded) - size + 1))
    return grams


NGRAM_PROFILES: dict[Language, Counter[str]] = {
    language: Counter(
        gram
        for word in words
        if word not in SHARED_MARKERS
        for gram in _char_ngrams(word)
    )
    for language, words in MARKER_SETS.items()
}


class LanguageModel(Protocol):
    def predict(self, text: str, k: int = MODEL_K) -> tuple[list[str], list[float]]: ...


class LanguageDetection(TypedDict):
    language: Language
    confidence: float
    method: str


@dataclass(frozen=True)
class DetectionConfig:
    min_confidence: float = 0.65
    short_words: int = 3
    conversation_short_words: int = 6
    ceb_fil_margin: float = 0.20
    marker_bonus: float = 0.15
    strong_markers: int = 2
    marker_confidence_ceiling: float = 0.95


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def detection_config_from_env() -> DetectionConfig:
    return DetectionConfig(
        min_confidence=min(1.0, max(0.0, _env_float("LANGUAGE_MIN_CONFIDENCE", 0.65))),
        short_words=max(1, _env_int("LANGUAGE_SHORT_WORDS", 3)),
        conversation_short_words=max(
            1, _env_int("LANGUAGE_CONVERSATION_SHORT_WORDS", 6)
        ),
        ceb_fil_margin=min(1.0, max(0.0, _env_float("LANGUAGE_CEB_FIL_MARGIN", 0.20))),
        marker_bonus=min(1.0, max(0.0, _env_float("LANGUAGE_MARKER_BONUS", 0.15))),
        strong_markers=max(1, _env_int("LANGUAGE_STRONG_MARKERS", 2)),
        marker_confidence_ceiling=min(
            1.0, max(0.0, _env_float("LANGUAGE_MARKER_CONFIDENCE_CEILING", 0.95))
        ),
    )


def normalize_text(text: object) -> str:
    if not isinstance(text, str):
        return ""
    return " ".join(WORD_PATTERN.findall(unicodedata.normalize("NFKC", text).casefold()))


def content_tokens(normalized: str) -> list[str]:
    return [token for token in normalized.split() if token not in CONTENT_STOPWORDS]


def _marker_hits_from_tokens(tokens: list[str]) -> dict[Language, int]:
    return {
        language: sum(1 for token in tokens if token in MARKER_SETS[language])
        for language in LANGUAGE_ORDER
    }


def marker_hits(normalized: str) -> dict[Language, int]:
    return _marker_hits_from_tokens(content_tokens(normalized))


def _exclusive_marker_counts(tokens: list[str]) -> dict[Language, int]:
    counts: dict[Language, int] = {language: 0 for language in LANGUAGE_ORDER}
    for token in tokens:
        if token in ENGLISH_FUNCTION_WORDS:
            continue
        owners = [language for language in LANGUAGE_ORDER if token in MARKER_SETS[language]]
        if len(owners) == 1:
            counts[owners[0]] += 1
    return counts


def char_ngram_scores(tokens: list[str]) -> dict[Language, float]:
    unknown = [
        token
        for token in tokens
        if not any(token in MARKER_SETS[language] for language in LANGUAGE_ORDER)
    ]
    if not unknown:
        return {language: 0.0 for language in LANGUAGE_ORDER}
    counts: dict[Language, int] = {language: 0 for language in LANGUAGE_ORDER}
    for token in unknown:
        grams = _char_ngrams(token)
        for language in LANGUAGE_ORDER:
            counts[language] += sum(1 for gram in grams if NGRAM_PROFILES[language].get(gram))
    return {
        language: min(0.25, counts[language] / 24.0)
        for language in LANGUAGE_ORDER
    }


def _fallback_language(
    previous_language: Language | str | None,
    model_language: Language | str | None,
    ui_language: Language | str,
) -> Language:
    for candidate in (previous_language, model_language, ui_language, "en"):
        if candidate in LANGUAGE_ORDER:
            return candidate
    return "en"


def resolve_content(
    normalized: str,
    ui_language: Language,
    config: DetectionConfig,
    *,
    previous_language: Language | None = None,
    model_language: Language | str | None = None,
) -> LanguageDetection | None:
    tokens = content_tokens(normalized)
    if not tokens:
        return None
    hits = _marker_hits_from_tokens(tokens)
    ngrams = char_ngram_scores(tokens)
    scores = {
        language: hits[language] + ngrams[language]
        for language in LANGUAGE_ORDER
    }
    strongest = max(scores.values(), default=0.0)
    if strongest <= 0:
        return None
    contenders = [
        language for language in LANGUAGE_ORDER if scores[language] >= strongest - 0.25
    ]
    exclusive = _exclusive_marker_counts(tokens)
    shared_present = any(token in SHARED_MARKERS for token in tokens)
    if "en" in contenders and exclusive["en"] == 0:
        if exclusive["ceb"] + exclusive["fil"] > 0:
            contenders.remove("en")
        elif shared_present:
            contenders = ["ceb"]
    if "ceb" in contenders and "fil" in contenders:
        if exclusive["ceb"] > exclusive["fil"]:
            contenders = ["ceb"]
        elif exclusive["fil"] > exclusive["ceb"]:
            contenders = ["fil"]
        elif previous_language in ("ceb", "fil"):
            contenders = [previous_language]
        elif ui_language in ("ceb", "fil"):
            contenders = [ui_language]
        else:
            contenders = ["ceb"]
    if len(contenders) > 1:
        if previous_language in contenders:
            contenders = [previous_language]
        elif ui_language in contenders:
            contenders = [ui_language]
    if not contenders:
        chosen = _fallback_language(previous_language, model_language, ui_language)
        return _detection(chosen, 0.5, "fallback")
    chosen = contenders[0]
    confidence = min(0.9, 0.5 + config.marker_bonus * strongest)
    method = "content+ngram" if any(ngrams.values()) else "content"
    return _detection(chosen, confidence, method)


def _supported_ui_language(ui_language: object) -> Language:
    return ui_language if ui_language in LANGUAGE_ORDER else "en"


def _detection(language: Language, confidence: float, method: str) -> LanguageDetection:
    bounded = min(1.0, max(0.0, confidence))
    return {"language": language, "confidence": round(bounded, 4), "method": method}


def resolve_from_markers(
    normalized: str,
    ui_language: Language,
    config: DetectionConfig,
    *,
    method: str = "markers",
    previous_language: Language | None = None,
) -> LanguageDetection:
    content = resolve_content(
        normalized,
        ui_language,
        config,
        previous_language=previous_language,
    )
    if content is None:
        return _detection(ui_language, 0.0, "ui_language")
    return _detection(content["language"], content["confidence"], method)


def _map_label(label: object) -> Language | None:
    text = str(label or "").strip()
    if text.startswith("__label__"):
        text = text[len("__label__"):]
    return LABEL_TO_LANGUAGE.get(text.casefold())


def resolve_detection(
    labels: list[str],
    probabilities: list[float],
    normalized: str,
    ui_language: Language,
    config: DetectionConfig,
    *,
    previous_language: Language | None = None,
) -> LanguageDetection:
    mapped: list[tuple[Language, float]] = []
    for label, probability in zip(labels, probabilities):
        language = _map_label(label)
        if language is None:
            continue
        try:
            score = min(1.0, max(0.0, float(probability)))
        except (TypeError, ValueError):
            continue
        mapped.append((language, score))

    if not mapped:
        return resolve_from_markers(
            normalized,
            ui_language,
            config,
            method="markers",
            previous_language=previous_language,
        )

    model_scores: dict[Language, float] = {}
    for language, score in mapped:
        model_scores[language] = max(model_scores.get(language, 0.0), score)
    top_language, top_probability = max(mapped, key=lambda item: item[1])
    hits = marker_hits(normalized)

    if len(normalized.split()) < config.short_words or top_probability < config.min_confidence:
        return resolve_from_markers(
            normalized,
            ui_language,
            config,
            method="markers",
            previous_language=previous_language,
        )

    def marker_confidence(language: Language) -> float:
        return max(model_scores.get(language, 0.0), min(0.9, 0.5 + config.marker_bonus * hits[language]))

    if top_probability < config.marker_confidence_ceiling:
        if top_language in PHILIPPINE_LANGUAGES:
            competitor: Language = "fil" if top_language == "ceb" else "ceb"
            if hits[competitor] > 0 and hits[top_language] == 0:
                return _detection(competitor, marker_confidence(competitor), "fasttext+markers")
        elif top_language == "en":
            philippine_markers = [
                language
                for language in PHILIPPINE_LANGUAGES
                if hits[language] > 0 and hits["en"] == 0
            ]
            if philippine_markers:
                chosen = max(
                    philippine_markers,
                    key=lambda language: (hits[language], model_scores.get(language, 0.0), language == ui_language),
                )
                return _detection(chosen, marker_confidence(chosen), "fasttext+markers")

    if top_language in PHILIPPINE_LANGUAGES:
        competitor = "fil" if top_language == "ceb" else "ceb"
        gap = top_probability - model_scores.get(competitor, 0.0)
        if gap < config.ceb_fil_margin and hits[competitor] > hits[top_language]:
            return _detection(competitor, marker_confidence(competitor), "fasttext+markers")
        if (
            gap < config.ceb_fil_margin
            and hits[competitor] == hits[top_language]
            and hits[top_language] > 0
            and ui_language in (top_language, competitor)
        ):
            return _detection(ui_language, marker_confidence(ui_language), "fasttext+markers")
    else:
        philippine = [
            language
            for language in PHILIPPINE_LANGUAGES
            if hits[language] >= config.strong_markers and hits["en"] == 0
        ]
        if philippine:
            chosen = max(
                philippine,
                key=lambda language: (hits[language], model_scores.get(language, 0.0), language == ui_language),
            )
            return _detection(chosen, marker_confidence(chosen), "fasttext+markers")

    detection = _detection(top_language, top_probability, "fasttext")
    return _apply_content_override(
        detection,
        normalized,
        ui_language,
        config,
        previous_language=previous_language,
    )


def _apply_content_override(
    detection: LanguageDetection,
    normalized: str,
    ui_language: Language,
    config: DetectionConfig,
    *,
    previous_language: Language | None = None,
) -> LanguageDetection:
    content = resolve_content(
        normalized,
        ui_language,
        config,
        previous_language=previous_language,
        model_language=detection["language"],
    )
    if content is None or content["language"] == detection["language"]:
        return detection
    tokens = content_tokens(normalized)
    exclusive = _exclusive_marker_counts(tokens)
    strength = max(exclusive.values(), default=0)
    shared_marker = any(token in SHARED_MARKERS for token in tokens)
    code_switched = (
        detection["language"] == "en"
        and content["language"] in PHILIPPINE_LANGUAGES
        and shared_marker
        and strength == 0
    )
    if detection["confidence"] >= config.marker_confidence_ceiling and strength < 2 and not code_switched:
        return detection
    if strength < 1 and detection["confidence"] >= config.min_confidence and not code_switched:
        return detection
    method = (
        "fasttext+markers"
        if detection["method"] == "fasttext" and strength >= 1
        else content["method"]
    )
    return _detection(
        content["language"],
        max(detection["confidence"], content["confidence"]),
        method,
    )


def _apply_previous_language(
    detection: LanguageDetection,
    normalized: str,
    previous_language: Language | None,
    config: DetectionConfig,
) -> LanguageDetection:
    if previous_language not in LANGUAGE_ORDER:
        return detection
    previous = previous_language
    word_count = len(normalized.split())
    tokens = content_tokens(normalized)
    exclusive = _exclusive_marker_counts(tokens)
    strength = max(exclusive.values(), default=0)
    english_function_hits = sum(token in ENGLISH_FUNCTION_WORDS for token in tokens)
    if word_count <= config.conversation_short_words and strength < 2 and english_function_hits < 2:
        return _detection(
            previous,
            max(detection["confidence"], 0.65),
            "previous_turn",
        )
    return detection


def get_model() -> LanguageModel | None:
    from app.services import language_model

    return language_model.get_model()


def detect_language(
    text: str,
    ui_language: Language | str = "en",
    model: LanguageModel | None = None,
    *,
    previous_language: Language | str | None = None,
) -> LanguageDetection:
    normalized = normalize_text(text)
    ui = _supported_ui_language(ui_language)
    previous = _supported_ui_language(previous_language) if previous_language else None
    config = detection_config_from_env()
    if not normalized:
        detection = _detection(ui, 0.0, "ui_language")
        return _apply_previous_language(detection, normalized, previous, config)

    if model is None:
        try:
            model = get_model()
        except Exception:
            logger.warning("Language model could not be initialized; using marker heuristic")
            model = None
    if model is None:
        detection = resolve_from_markers(
            normalized,
            ui,
            config,
            method="heuristic",
            previous_language=previous,
        )
        return _apply_previous_language(detection, normalized, previous, config)

    try:
        labels, probabilities = model.predict(normalized, k=MODEL_K)
        label_list = list(labels)
        probability_list = list(probabilities)
    except Exception:
        logger.warning("Language model prediction failed; using marker heuristic")
        detection = resolve_from_markers(
            normalized,
            ui,
            config,
            method="heuristic",
            previous_language=previous,
        )
        return _apply_previous_language(detection, normalized, previous, config)

    detection = resolve_detection(
        label_list,
        probability_list,
        normalized,
        ui,
        config,
        previous_language=previous,
    )
    return _apply_previous_language(detection, normalized, previous, config)


def detect_followup_language(
    text: str,
    ui_language: Language | str,
    previous_language: Language | str,
    model: LanguageModel | None = None,
) -> LanguageDetection:
    detection = detect_language(
        text,
        ui_language,
        model,
        previous_language=previous_language,
    )
    if detection["language"] == previous_language:
        return _detection(
            previous_language,
            detection["confidence"],
            "previous_turn",
        )
    return detection
