from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any

from app.sarec import field_specs, fields

_VALUE_KEYS = (
    "value",
    "en",
    "*",
    "amount",
    "name",
    "location",
    "duration",
    "requirements",
    "office",
    "fees",
    "processing_time",
    "conditions",
)
_METADATA_KEYS = frozenset({"note", "notes", "disclaimer", "remarks"})
_DISCLAIMER_RE = re.compile(
    r"example|sample|not an official|hindi opisyal|lamang",
    re.IGNORECASE,
)


def _collapse(value: object) -> str:
    return field_specs.normalize_evidence_text(value)


def _currency(value: object) -> str:
    return field_specs.normalize_currency_text(value)


def _flatten(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, dict):
        result: list[str] = []
        keys = [key for key in _VALUE_KEYS if key in value]
        for key in value:
            if key in keys:
                continue
            if str(key).casefold() in _METADATA_KEYS and _DISCLAIMER_RE.search(str(value[key])):
                continue
            keys.append(key)
        for key in keys:
            result.extend(_flatten(value[key]))
        return result
    if isinstance(value, (list, tuple, set)):
        result = []
        for item in value:
            result.extend(_flatten(item))
        return result
    text = _collapse(value)
    return [text] if text else []


def has_candidate_value(value: Any) -> bool:
    return bool(_flatten(value))


def _token_coverage(value: Any, passage_text: str) -> float:
    value_tokens: set[str] = set()
    for part in _flatten(value):
        value_tokens.update(fields.meaningful_words(_currency(part)))
    if not value_tokens:
        return 0.0
    passage_tokens = fields.meaningful_words(_currency(passage_text))
    return len(value_tokens & passage_tokens) / len(value_tokens)


def _numbers_present(field: str, value: Any, passage_text: str) -> bool:
    if field == "fees":
        return fields.all_numbers_present(value, passage_text)
    if field == "processing_time":
        return fields.all_numbers_present(value, passage_text, duration=True)
    return True


def _corroboration(
    field: str,
    spec: field_specs.FieldSpec,
    value: Any,
    passage_text: str,
) -> tuple[float, bool]:
    if field == "office":
        matched = fields.office_reference_present(passage_text, value)
        return (1.0 if matched else 0.0), matched
    if field == "requirements" and isinstance(value, (list, tuple, set)):
        coverage, contradicted = fields.list_corroboration(value, passage_text)
        return coverage, coverage >= 0.75 and not contradicted
    coverage = _token_coverage(value, passage_text)
    return coverage, coverage >= spec.coverage and _numbers_present(field, value, passage_text)


def _date_value(value: object) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _validity_ok(passage: dict, today: date) -> bool:
    document = passage.get("document")
    if not isinstance(document, dict):
        return False
    if document.get("status") != "approved" or not _collapse(document.get("published_at")):
        return False
    raw_valid_until = document.get("validity_until")
    valid_until = _date_value(raw_valid_until)
    if valid_until is None:
        return raw_valid_until is None or raw_valid_until == ""
    return valid_until >= today


def _reason(has_candidate: bool, checks: dict[str, bool]) -> str:
    if not has_candidate:
        return "no_candidate_value"
    if not checks["similarity_ok"]:
        return "similarity_below_threshold"
    if not checks["type_ok"]:
        return "type_invalid"
    if not checks["corroborated"]:
        return "not_corroborated"
    if not checks["validity_ok"]:
        return "document_not_public"
    return "ok"


def _evaluate(
    passage: dict,
    spec: field_specs.FieldSpec,
    candidate_value: Any,
    has_candidate: bool,
    today: date,
) -> dict:
    text = str(passage.get("content") or "")
    evidence_text = field_specs.field_sentence(spec.field, text) or text
    similarity = float(passage.get("similarity") or 0.0)
    coverage, corroborated = _corroboration(spec.field, spec, candidate_value, text)
    checks = {
        "similarity_ok": similarity >= spec.tau,
        "type_ok": spec.validator(text) or spec.validator(evidence_text),
        "corroborated": has_candidate and corroborated,
        "validity_ok": _validity_ok(passage, today),
    }
    section_fields = field_specs.section_fields(passage.get("section"))
    labeled_and_verified = (
        field_specs.has_field_label(spec.field, text)
        and checks["type_ok"]
        and checks["corroborated"]
        and checks["validity_ok"]
    )
    field_aligned = labeled_and_verified and (
        (spec.field in section_fields and len(section_fields) > 1) or not section_fields
    )
    if field_aligned:
        checks["similarity_ok"] = True
    return {
        "passage": passage,
        "similarity": similarity,
        "coverage": coverage,
        "checks": checks,
        "reason": _reason(has_candidate, checks),
        "field_aligned": field_aligned,
        "passed": all(checks.values()) and has_candidate,
    }


def _adjacent_joins(passages: list[dict]) -> list[dict]:
    joined: list[dict] = []
    for previous, current in zip(passages, passages[1:]):
        if previous.get("document_id") != current.get("document_id"):
            continue
        if previous.get("section") != current.get("section"):
            continue
        first = str(previous.get("content") or "").strip()
        second = str(current.get("content") or "").strip()
        if not first or not second:
            continue
        merged = dict(previous)
        merged["id"] = f"{previous.get('id')}+{current.get('id')}"
        merged["content"] = f"{first} {second}"
        merged["similarity"] = max(
            float(previous.get("similarity") or 0.0),
            float(current.get("similarity") or 0.0),
        )
        joined.append(merged)
    return joined


def _result(
    attempt: dict,
    *,
    status: str,
    reason: str,
    passed_rank: int | None,
    evaluated_count: int,
) -> dict:
    return {
        "status": status,
        "best_passage": attempt["passage"],
        "similarity": attempt["similarity"],
        "coverage": attempt["coverage"],
        "checks": attempt["checks"],
        "reason": reason,
        "field_aligned": bool(attempt.get("field_aligned")),
        "passed_rank": passed_rank,
        "evaluated_count": evaluated_count,
    }


def assess_field(
    field: str,
    passages: list[dict],
    candidate_value: Any,
    *,
    today: date | None = None,
) -> dict:
    spec = field_specs.get_spec(field)
    selected = sorted(
        (passage for passage in passages or [] if isinstance(passage, dict)),
        key=lambda passage: float(passage.get("similarity") or 0.0),
        reverse=True,
    )[: field_specs.assess_top_k()]
    if not selected:
        return {
            "status": "missing",
            "best_passage": None,
            "similarity": 0.0,
            "coverage": 0.0,
            "checks": {
                "similarity_ok": False,
                "type_ok": False,
                "corroborated": False,
                "validity_ok": False,
            },
            "reason": "no_passages",
            "field_aligned": False,
            "passed_rank": None,
            "evaluated_count": 0,
        }

    candidates = [*selected, *_adjacent_joins(selected)]
    has_candidate = has_candidate_value(candidate_value)
    evaluated = today or datetime.now(timezone.utc).date()
    for rank, passage in enumerate(candidates, start=1):
        attempt = _evaluate(passage, spec, candidate_value, has_candidate, evaluated)
        if attempt["passed"]:
            return _result(
                attempt,
                status="supported",
                reason="ok",
                passed_rank=rank,
                evaluated_count=len(candidates),
            )

    attempts = [
        _evaluate(passage, spec, candidate_value, has_candidate, evaluated) for passage in candidates
    ]
    best = max(
        attempts,
        key=lambda attempt: (
            sum(1 for passed in attempt["checks"].values() if passed),
            attempt["similarity"],
            attempt["coverage"],
        ),
    )
    return _result(
        best,
        status="missing",
        reason=best["reason"],
        passed_rank=None,
        evaluated_count=len(candidates),
    )
