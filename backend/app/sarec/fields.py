from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

_SPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"\w+", re.UNICODE)
_PUNCT_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_NUMBER_RE = re.compile(r"(?<![\w])\d[\d,]*(?:\.\d+)?(?![\w])")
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
_STOP_WORDS = frozenset(
    """
    a an and are as at be by for from in is it its of on or the this that to with
    ang ano mga ng sa ma ay po example examples official only sample samples
    """.split()
)
_NUMBER_WORDS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "thirteen": "13",
    "fourteen": "14",
    "fifteen": "15",
    "sixteen": "16",
    "seventeen": "17",
    "eighteen": "18",
    "nineteen": "19",
    "twenty": "20",
}
_NEGATIONS = re.compile(
    r"\b(?:not|no|without|never|hindi|walang|dili|excluded|except)\b",
    re.IGNORECASE,
)


def has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set)):
        return bool(value)
    return True


def collapse(value: Any) -> str:
    return " ".join(str(value or "").split())


def normalize(value: Any) -> str:
    text = collapse(value).replace("₱", " PHP ").replace("&", " and ").casefold()
    for word, digit in _NUMBER_WORDS.items():
        text = re.sub(rf"\b{word}\b", digit, text)
    text = text.replace("business", "working")
    return _SPACE_RE.sub(" ", _PUNCT_RE.sub(" ", text)).strip()


def stem(token: str) -> str:
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def meaningful_words(value: Any) -> set[str]:
    words = set()
    for token in _WORD_RE.findall(normalize(value)):
        if token in _STOP_WORDS or len(token) < 2:
            continue
        words.add(stem(token))
    return words


def localized_value(value: Any, language: str = "en") -> Any:
    if not isinstance(value, dict):
        return value
    for key in (language, "*", "en"):
        if key in value and has_value(value[key]):
            return value[key]
    return value


def _parts(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, dict):
        result: list[str] = []
        for key in _VALUE_KEYS:
            if key in value:
                result.extend(_parts(value[key]))
        return result
    if isinstance(value, (list, tuple, set)):
        result = []
        for item in value:
            result.extend(_parts(item))
        return result
    text = collapse(value)
    return [text] if text else []


def office_name(value: Any) -> str:
    resolved = localized_value(value)
    if isinstance(resolved, dict):
        for key in ("name", "office", "office_name"):
            if has_value(resolved.get(key)):
                return collapse(resolved[key])
    if isinstance(resolved, str):
        return resolved.strip()
    return ""


@lru_cache(maxsize=1)
def _load_offices_cached() -> tuple[dict, ...]:
    try:
        from app.admin import repository_admin

        lookups = repository_admin.get_source_lookups()
    except Exception:
        return ()
    return tuple(row for row in (lookups.get("offices") or []) if isinstance(row, dict))


def load_offices() -> list[dict]:
    return [dict(row) for row in _load_offices_cached()]


def _normalized_phrase(value: Any) -> str:
    return " ".join(
        stem(token)
        for token in normalize(value).split()
        if token not in _STOP_WORDS and len(token) >= 2
    )


def office_aliases(value: Any, offices: list[dict] | None = None) -> set[str]:
    name = _normalized_phrase(office_name(value))
    aliases = {name} if name else set()
    for row in offices if offices is not None else load_offices():
        row_name = _normalized_phrase(row.get("name"))
        code = _normalized_phrase(row.get("code"))
        if row_name and row_name == name:
            aliases.add(row_name)
            if code:
                aliases.add(code)
    return {alias for alias in aliases if alias}


def office_reference_present(
    text: Any,
    value: Any = None,
    offices: list[dict] | None = None,
) -> bool:
    passage = _normalized_phrase(text)
    if value is not None:
        aliases = office_aliases(value, offices)
    else:
        aliases = set()
        for row in offices if offices is not None else load_offices():
            for key in ("name", "code"):
                alias = _normalized_phrase(row.get(key))
                if alias:
                    aliases.add(alias)
    return any(re.search(rf"\b{re.escape(alias)}\b", passage) for alias in aliases)


def list_items(value: Any) -> list[str]:
    items: list[str] = []
    for part in _parts(value):
        chunks = [chunk for chunk in re.split(r"(?:\n|;|•)", part) if chunk.strip()]
        if not chunks:
            continue
        if len(chunks) == 1 and "," in chunks[0] and len(chunks[0].split(",")) > 2:
            chunks = [chunk for chunk in chunks[0].split(",") if chunk.strip()]
        items.extend(collapse(chunk) for chunk in chunks)
    return [item for item in items if item]


def item_corroborated(item: Any, passage_text: Any) -> bool:
    words = meaningful_words(item)
    if not words:
        return False
    passage_words = meaningful_words(passage_text)
    return len(words & passage_words) / len(words) >= 0.75


def item_contradicted(item: Any, passage_text: Any) -> bool:
    words = meaningful_words(item)
    if not words:
        return False
    passage = normalize(passage_text)
    for match in _NEGATIONS.finditer(passage):
        window = passage[max(0, match.start() - 40) : match.end() + 80]
        if words & meaningful_words(window):
            return True
    return False


def list_corroboration(value: Any, passage_text: Any) -> tuple[float, bool]:
    items = list_items(value)
    if not items:
        return 0.0, False
    corroborated = sum(1 for item in items if item_corroborated(item, passage_text))
    contradicted = any(item_contradicted(item, passage_text) for item in items)
    return corroborated / len(items), contradicted


def numbers(value: Any) -> list[float]:
    result: list[float] = []
    for part in _parts(value):
        text = collapse(part).replace("₱", " PHP ")
        text = re.sub(r"\bphp\s*", "PHP ", text, flags=re.IGNORECASE)
        for match in _NUMBER_RE.findall(text):
            result.append(float(match.replace(",", "")))
    return result


def duration_numbers(value: Any) -> set[float]:
    result: set[float] = set()
    for part in _parts(value):
        text = collapse(part).casefold()
        for word, digit in _NUMBER_WORDS.items():
            text = re.sub(rf"\b{word}\b", digit, text)
        text = text.replace("business", "working")
        result.update(
            float(match.replace(",", "")) for match in _NUMBER_RE.findall(text)
        )
    return result


def numeric_amounts(value: Any) -> set[float]:
    return set(numbers(value))


def all_numbers_present(value: Any, passage_text: Any, *, duration: bool = False) -> bool:
    if duration:
        wanted = duration_numbers(value)
        passage = duration_numbers(passage_text)
    else:
        wanted = numeric_amounts(value)
        passage = numeric_amounts(passage_text)
    return all(number in passage for number in wanted)
