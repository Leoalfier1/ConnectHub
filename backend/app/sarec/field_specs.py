from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable

from app.sarec import fields

FIELD_ORDER = ("requirements", "office", "fees", "processing_time", "conditions")

QUERY_TEMPLATES: dict[str, tuple[str, ...]] = {
    "requirements": (
        "{service_en} requirements",
        "requirements for {service_en}",
        "documents needed for {service_en}",
        "what to bring for {service_en}",
    ),
    "office": (
        "office for {service_en}",
        "office handling {service_en}",
        "where to apply for {service_en}",
        "address for {service_en}",
        "which office handles {service_en}",
        "where is the {service_en} office",
        "office address for {service_en}",
        "office handling applications for {service_en}",
    ),
    "fees": (
        "fees and charges for {service_en}",
        "how much is {service_en}",
        "cost of {service_en}",
        "payment for {service_en}",
        "service fee for {service_en}",
        "fees for {service_en}",
        "charges for {service_en}",
        "how much does {service_en} cost",
        "what is the cost of {service_en}",
        "what are the fees for {service_en}",
    ),
    "processing_time": (
        "processing time for {service_en}",
        "how long does {service_en} take",
        "turnaround time for {service_en}",
        "release time for {service_en}",
        "processing duration for {service_en}",
        "how long to process {service_en}",
        "when is {service_en} released",
        "service duration for {service_en}",
    ),
    "conditions": (
        "conditions for {service_en}",
        "eligibility for {service_en}",
        "qualifications for {service_en}",
        "who can apply for {service_en}",
    ),
}

DEFAULT_TAU = {
    "requirements": 0.62,
    "office": 0.60,
    "fees": 0.70,
    "processing_time": 0.66,
    "conditions": 0.58,
}
DEFAULT_COVERAGE = 0.75
DEFAULT_ASSESS_TOPK = 5
DEFAULT_MAX_ROUNDS = 2
DEFAULT_TOPK_ROUND2 = 15
DEFAULT_MODE = "full"
VALID_MODES = frozenset({"full", "no_selective", "no_assessment"})
NON_PRODUCTION_ENV = frozenset({"dev", "development", "eval", "evaluation", "test", "testing"})
MIN_THRESHOLD = 0.0
MAX_THRESHOLD = 1.0

MIN_TEXT_CHARS = 8
REQUIREMENT_MIN_TOKENS = 4
_CURRENCY_RE = re.compile(
    r"(?:\bphp\s*\d[\d,]*(?:\.\d+)?)|(?:₱\s*\d[\d,]*(?:\.\d+)?)|(?:\bfree\b)",
    re.IGNORECASE,
)
_NUMBER_WORD_PATTERN = (
    r"(?:\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)"
)
_DURATION_RE = re.compile(
    rf"\b{_NUMBER_WORD_PATTERN}\s*(?:[-/]\s*{_NUMBER_WORD_PATTERN}\s*)?"
    r"(?:(?:working|business)\s*)?"
    r"(?:minutes?|hours?|days?|weeks?|months?|years?)\b",
    re.IGNORECASE,
)
_OFFICE_RE = re.compile(
    r"\b(?:office|opisina|tanggapan|bureau|agency|department|division|center|centre|hall|licensing|registry)\b",
    re.IGNORECASE,
)
_LIST_RE = re.compile(r"(?:^|\n)\s*(?:[-*•]|\d+[.)]|[a-z][.)])\s+\S", re.IGNORECASE | re.MULTILINE)
_CONNECTOR_RE = re.compile(r"(?:,|;|\band\b|\bplus\b|\balso\b)", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class FieldSpec:
    field: str
    primary_query: str
    synonyms: tuple[str, ...]
    validator: Callable[[str], bool]
    tau: float
    coverage: float


_DASH_RE = re.compile(r"[\u2010-\u2015]")
_PIPE_RE = re.compile(r"\s*\|\s*")
_CURRENCY_SYMBOL_RE = re.compile(r"₱\s*")
_PHP_RE = re.compile(r"\bphp\s*", re.IGNORECASE)
_FIELD_LABELS: dict[str, tuple[str, ...]] = {
    "requirements": ("requirements", "requirement", "documents", "clearance", "identification"),
    "office": ("office", "opisina", "tanggapan", "address", "location", "licensing", "division"),
    "fees": ("fee", "fees", "amount", "cost", "payment", "bayad", "pila", "magkano"),
    "processing_time": ("processing time", "turnaround", "release time", "duration", "kadugay", "gaano katagal"),
    "conditions": ("condition", "conditions", "eligibility", "qualification", "sole proprietorship", "renewal"),
}


def normalize_evidence_text(text: object) -> str:
    value = str(text or "").replace("\xa0", " ")
    value = _DASH_RE.sub("-", value)
    value = _PIPE_RE.sub(" | ", value)
    return _SPACE_RE.sub(" ", value).strip()


def normalize_currency_text(text: object) -> str:
    value = normalize_evidence_text(text)
    value = _CURRENCY_SYMBOL_RE.sub("PHP ", value)
    value = _PHP_RE.sub("PHP ", value)
    return _SPACE_RE.sub(" ", value).strip()


def _collapse(text: str) -> str:
    return normalize_evidence_text(text)


def _strip_leading_label(segment: str, labels: tuple[str, ...]) -> str:
    for label in sorted(labels, key=len, reverse=True):
        match = re.match(rf"^\s*{re.escape(label)}\s*[:\-]\s*", segment, re.IGNORECASE)
        if match:
            return segment[match.end() :]
    return segment


def _field_segment(field: str, text: str) -> str:
    value = _collapse(text)
    labels = _FIELD_LABELS.get(field, ())
    if "|" not in value and "\n" not in value:
        return _strip_leading_label(value, labels)
    segments = [segment for segment in re.split(r"[|\n]", value) if segment.strip()]
    selected = [
        _strip_leading_label(segment, labels)
        for segment in segments
        if _matches_labels(segment, labels)
    ]
    return " ".join(selected) if selected else value


def field_sentence(field: str, text: str) -> str:
    value = _collapse(text)
    labels = _FIELD_LABELS.get(field, ())
    segments = [segment for segment in re.split(r"(?<=[.!?])\s+", value) if segment.strip()]
    if len(segments) < 2:
        return _strip_leading_label(value, labels)
    selected = [
        _strip_leading_label(segment, labels)
        for segment in segments
        if _matches_labels(segment, labels)
    ]
    return " ".join(selected) if selected else value


def _matches_labels(text: str, labels: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(label)}\b", text, re.IGNORECASE) for label in labels)


def section_fields(section: object) -> set[str]:
    value = _collapse(section)
    if not value:
        return set()
    return {
        field
        for field, labels in _FIELD_LABELS.items()
        if _matches_labels(value, labels)
    }


def has_field_label(field: str, text: object) -> bool:
    return _matches_labels(_collapse(text), _FIELD_LABELS.get(field, ()))


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        return default
    return min(MAX_THRESHOLD, max(MIN_THRESHOLD, value))


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return min(maximum, max(minimum, value))


def current_mode() -> str:
    raw = os.getenv("SAREC_MODE", DEFAULT_MODE).strip().lower()
    if raw not in VALID_MODES:
        return DEFAULT_MODE
    environment = os.getenv("APP_ENV", "production").strip().lower()
    if raw == "no_assessment" and environment not in NON_PRODUCTION_ENV:
        return DEFAULT_MODE
    return raw


def max_rounds() -> int:
    return _env_int("SAREC_MAX_ROUNDS", DEFAULT_MAX_ROUNDS, 0, 5)


def top_k_round2() -> int:
    return _env_int("SAREC_TOPK_ROUND2", DEFAULT_TOPK_ROUND2, 1, 100)


def assess_top_k() -> int:
    return _env_int("SAREC_ASSESS_TOPK", DEFAULT_ASSESS_TOPK, 1, 100)


def validate_requirements(text: str) -> bool:
    value = _field_segment("requirements", text)
    if not value:
        return False
    if _LIST_RE.search(value) or _CONNECTOR_RE.search(value):
        return True
    return len(_WORD_RE.findall(value)) >= REQUIREMENT_MIN_TOKENS


def validate_office(text: str) -> bool:
    segment = _field_segment("office", text)
    return bool(_OFFICE_RE.search(segment)) or fields.office_reference_present(text)


def validate_fees(text: str) -> bool:
    return bool(_CURRENCY_RE.search(_field_segment("fees", text)))


def validate_processing_time(text: str) -> bool:
    return bool(_DURATION_RE.search(_field_segment("processing_time", text)))


def validate_conditions(text: str) -> bool:
    return len(_field_segment("conditions", text)) >= MIN_TEXT_CHARS


VALIDATORS: dict[str, Callable[[str], bool]] = {
    "requirements": validate_requirements,
    "office": validate_office,
    "fees": validate_fees,
    "processing_time": validate_processing_time,
    "conditions": validate_conditions,
}


def _require_field(field: str) -> str:
    key = str(field)
    if key not in FIELD_ORDER:
        raise ValueError(f"unknown SAREC field: {field}")
    return key


def get_spec(field: str) -> FieldSpec:
    key = _require_field(field)
    templates = QUERY_TEMPLATES[key]
    return FieldSpec(
        field=key,
        primary_query=templates[0],
        synonyms=templates[1:],
        validator=VALIDATORS[key],
        tau=_env_float(f"SAREC_TAU_{key.upper()}", DEFAULT_TAU[key]),
        coverage=_env_float("SAREC_COVERAGE", DEFAULT_COVERAGE),
    )


def field_queries(service_en: str, field: str) -> tuple[str, ...]:
    key = _require_field(field)
    name = _collapse(service_en) or "service"
    return tuple(template.format(service_en=name) for template in QUERY_TEMPLATES[key])


def is_valid(field: str, text: str) -> bool:
    return get_spec(field).validator(str(text or ""))


def settings_snapshot() -> dict[str, float | int]:
    values: dict[str, float | int] = {
        "coverage": _env_float("SAREC_COVERAGE", DEFAULT_COVERAGE),
        "assess_top_k": assess_top_k(),
    }
    for field in FIELD_ORDER:
        values[f"tau_{field}"] = get_spec(field).tau
    return values
