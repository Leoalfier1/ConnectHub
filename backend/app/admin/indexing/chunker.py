import hashlib
import re
from dataclasses import dataclass, replace

from app.admin.indexing.config import (
    max_passages,
    overlap_chars,
    passage_max_chars,
    passage_target_chars,
)
from app.sarec import field_specs

CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+")
NUMBER_PATTERN = re.compile(r"\d")
CHUNKER_VERSION = "labelled-fact-v6"
PLACEHOLDER_PATTERN = re.compile(
    r"^(?:n\s*/\s*a|na|none|null|nil|not applicable|no data|tbd|to be determined|[-–—]+)$",
    re.IGNORECASE,
)

_LABEL_RE = re.compile(
    r"(?:^|(?<=[.!?])\s+|[\n|;]\s*)"
    r"(?P<label>[A-Za-z][A-Za-z0-9 &/’?T'()._/-]{0,59})"
    r"[ \t]*:[ \t]*(?!/)(?=\S)"
)

FACT_LABELS: dict[str, str] = {
    "service": "Service",
    "service_name": "Service",
    "issuing_office": "Issuing office",
    "valid_from": "Valid from",
    "valid_until": "Valid until",
    "fees": "Fees",
    "processing_time": "Processing time",
    "requirements": "Requirements",
    "conditions": "Conditions",
    "source_link": "Source",
}


@dataclass(frozen=True)
class _Unit:
    text: str
    source_text: str
    block_id: str | None
    start: int | None
    end: int | None
    page: int
    block_type: str
    labelled_fact: bool
    field_keys: tuple[str, ...]


def clean_text(value: object) -> str:
    raw = str(value or "")
    raw = raw.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    raw = CONTROL_PATTERN.sub("", raw)
    return " ".join(raw.split())


def text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _is_placeholder(text: object) -> bool:
    value = clean_text(text).strip(" .;:|")
    return not value or bool(PLACEHOLDER_PATTERN.match(value))


def _fact_is_placeholder(text: str) -> bool:
    parts = re.split(r"[:：]", text, maxsplit=1)
    if len(parts) == 2 and _is_placeholder(parts[1]):
        return True
    return _is_placeholder(text)


def _split_labelled_facts(text: str) -> list[tuple[str, str, bool]]:
    """Return (display_text, source_text, is_labelled_fact) tuples.

    ``source_text`` is an exact substring of the original block text so that
    integrity checks can prove every indexed word came from the source.
    """
    matches = list(_LABEL_RE.finditer(text))
    if not matches:
        value = clean_text(text).strip()
        return [(value, text.strip(), False)] if value else []

    parts: list[tuple[str, str, bool]] = []
    prefix = clean_text(text[: matches[0].start("label")]).strip(" |;")
    if prefix:
        parts.append((prefix, text[: matches[0].start("label")].strip(), False))
    for index, match in enumerate(matches):
        start = match.start("label")
        end = matches[index + 1].start("label") if index + 1 < len(matches) else len(text)
        raw = text[start:end]
        value = clean_text(raw).strip(" |;")
        if value:
            parts.append((value, raw.strip(), True))
    return parts


def _raw_block_texts(block: object) -> list[str]:
    if not isinstance(block, dict):
        return [str(block or "")]
    if block.get("type") == "table":
        text = str(block.get("text") or "")
        if text:
            return [line for line in text.split("\n") if line.strip()]
        parts: list[str] = []
        header = [clean_text(cell) for cell in block.get("header") or []]
        if any(header):
            parts.append(" | ".join(header))
        for row in block.get("rows") or []:
            cells = [clean_text(cell) for cell in row]
            if any(cells):
                parts.append(" | ".join(cells))
        return parts or [text]
    return [str(block.get("text") or "")]


def _block_units(block: dict, block_id: str, start: int | None, end: int | None, page: int, block_type: str) -> list[_Unit]:
    units: list[_Unit] = []
    for raw in _raw_block_texts(block):
        if block_type == "table":
            value = clean_text(raw).strip()
            if not value or _is_placeholder(value):
                continue
            units.append(
                _Unit(
                    text=value,
                    source_text=raw.strip(),
                    block_id=block_id,
                    start=start,
                    end=end,
                    page=page,
                    block_type=block_type,
                    labelled_fact=False,
                    field_keys=tuple(_field_keys(value)),
                )
            )
            continue
        for value, source_text, labelled in _split_labelled_facts(raw):
            value = value.strip()
            if not value or _is_placeholder(value):
                continue
            if labelled and _fact_is_placeholder(value):
                continue
            units.append(
                _Unit(
                    text=value,
                    source_text=source_text,
                    block_id=block_id,
                    start=start,
                    end=end,
                    page=page,
                    block_type=block_type,
                    labelled_fact=labelled,
                    field_keys=tuple(_field_keys(value)),
                )
            )
    return units


def _labelled_context(section: str, content: str) -> str:
    if not section:
        return content
    match = _LABEL_RE.search(content)
    label = match.group("label") if match else ""
    fields = field_specs.section_fields(label)
    if len(fields) == 1:
        templates = field_specs.QUERY_TEMPLATES.get(next(iter(fields)) or "")
        if templates:
            return f"{templates[0].format(service_en=section)}: {content}"
    return f"{section} | {content}"


def _field_keys(text: str) -> list[str]:
    keys = set(field_specs.section_fields(text))
    for field in field_specs.FIELD_ORDER:
        if field not in keys and field_specs.has_field_label(field, text):
            keys.add(field)
    return sorted(keys)


def field_keys_for_text(text: str) -> list[str]:
    return _field_keys(clean_text(text))


def _split_long_text(text: str, maximum: int) -> list[str]:
    if len(text) <= maximum:
        return [text]
    pieces: list[str] = []
    current = ""
    for sentence in SENTENCE_PATTERN.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > maximum:
            if current:
                pieces.append(current)
                current = ""
            words = sentence.split()
            chunk = ""
            for word in words:
                candidate = f"{chunk} {word}".strip()
                if len(candidate) > maximum and chunk:
                    pieces.append(chunk)
                    chunk = word
                else:
                    chunk = candidate
            if chunk:
                current = chunk
            continue
        candidate = f"{current} {sentence}".strip()
        if len(candidate) > maximum and current:
            pieces.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        pieces.append(current)
    return [piece for piece in pieces if piece]


def _tail(text: str, limit: int) -> str:
    if limit <= 0 or not text:
        return ""
    if len(text) <= limit:
        return text
    cut = len(text) - limit
    space = text.find(" ", cut)
    return text[space + 1:] if space != -1 else ""


def _pack_units(
    units: list[_Unit],
    target: int,
    maximum: int,
    overlap: int,
) -> list[tuple[str, list[_Unit]]]:
    pieces: list[_Unit] = []
    for unit in units:
        for text in _split_long_text(unit.text, maximum):
            pieces.append(replace(unit, text=text))

    packed: list[tuple[str, list[_Unit]]] = []
    current: list[_Unit] = []
    current_text = ""
    for piece in pieces:
        candidate = f"{current_text} {piece.text}".strip()
        if current_text and len(candidate) > target:
            packed.append((current_text, current))
            current = [piece]
            current_text = piece.text
        else:
            current.append(piece)
            current_text = candidate
    if current_text:
        packed.append((current_text, current))

    if overlap and len(packed) > 1:
        result: list[tuple[str, list[_Unit]]] = []
        previous = ""
        for text, chunk_units in packed:
            prefix = _tail(previous, overlap)
            if prefix:
                room = maximum - len(text) - 1
                if room > 0:
                    prefix = _tail(prefix, min(overlap, room))
                    if prefix:
                        text = f"{prefix} {text}".strip()
            result.append((text, chunk_units))
            previous = text
        return result
    return packed


def _facts_passage(facts: dict | None) -> dict | None:
    if not isinstance(facts, dict) or not facts:
        return None
    parts: list[str] = []
    seen: set[str] = set()
    for key, label in FACT_LABELS.items():
        if key not in facts or key in seen:
            continue
        if key == "service_name" and "service" in facts:
            continue
        seen.add(key)
        value = facts.get(key)
        if isinstance(value, (list, tuple)):
            rendered = "; ".join(
                text for text in (clean_text(item) for item in value) if text and not _is_placeholder(text)
            )
        else:
            rendered = clean_text(value)
        if not rendered or _is_placeholder(rendered):
            continue
        parts.append(f"{label}: {rendered}")
    if not parts:
        return None
    content = "Document facts | " + " | ".join(parts)
    field_keys = _field_keys(content)
    return {
        "position": 0,
        "content": content,
        "section": "Document facts",
        "page_number": 1,
        "metadata": {
            "page_start": 1,
            "page_end": 1,
            "block_types": ["facts"],
            "labelled_fact": True,
            "chunker_version": CHUNKER_VERSION,
            "kind": "facts",
        },
        "block_ids": [],
        "char_start": None,
        "char_end": None,
        "token_count": len(content.split()),
        "chunker_version": CHUNKER_VERSION,
        "extraction_revision": int((facts or {}).get("extraction_revision") or 1),
        "clean_text_sha256": str((facts or {}).get("clean_text_sha256") or "") or None,
        "field_keys": field_keys,
        "quality": {
            "kind": "facts",
            "labelled_fact": True,
            "block_count": 0,
            "field_keys": field_keys,
            "has_numbers": bool(NUMBER_PATTERN.search(content)),
            "source_texts": [],
        },
    }


def build_passages(
    blocks: list[dict] | None,
    *,
    passage_limit: int | None = None,
    extraction: dict | None = None,
    facts: dict | None = None,
) -> list[dict]:
    target = passage_target_chars()
    maximum = passage_max_chars()
    overlap = overlap_chars()
    limit = passage_limit if passage_limit is not None else max_passages()

    source = extraction or {}
    source_meta = {
        "extractor_version": str(source.get("extractor_version") or "") or None,
        "extraction_revision": int(source.get("revision") or 1),
        "extraction_schema_version": int(source.get("schema_version") or 1),
        "source_format": str(source.get("source_format") or "") or None,
        "extraction_status": str(source.get("status") or "") or None,
    }
    passages: list[dict] = []
    section = ""
    section_start: int | None = None
    heading_stack: list[tuple[int, str]] = []
    group: list[_Unit] = []
    group_types: list[str] = []

    def add_passage(content: str, units: list[_Unit], labelled_fact: bool, kind: str) -> None:
        content = content.strip()
        if not content:
            return
        block_ids = list(
            dict.fromkeys(unit.block_id for unit in units if unit.block_id)
        )
        starts = [unit.start for unit in units if unit.start is not None]
        ends = [unit.end for unit in units if unit.end is not None]
        pages = [unit.page for unit in units] or [1]
        field_keys = _field_keys(content)
        for unit in units:
            for key in unit.field_keys:
                if key not in field_keys:
                    field_keys.append(key)
        field_keys = sorted(set(field_keys))
        passage_content = _labelled_context(section, content) if labelled_fact else content
        source_texts: list[str] = []
        for unit in units:
            if unit.source_text and unit.source_text not in source_texts:
                source_texts.append(unit.source_text)
        passages.append(
            {
                "position": len(passages),
                "content": passage_content,
                "section": section or None,
                "page_number": min(pages),
                "metadata": {
                    "page_start": min(pages),
                    "page_end": max(pages),
                    "block_types": list(
                        dict.fromkeys(group_types or [unit.block_type for unit in units])
                    ),
                    "labelled_fact": labelled_fact,
                    "chunker_version": CHUNKER_VERSION,
                    "kind": kind,
                    "section_path": section or None,
                    **source_meta,
                },
                "block_ids": block_ids,
                "char_start": min(starts) if starts else None,
                "char_end": max(ends) if ends else None,
                "token_count": len(passage_content.split()),
                "chunker_version": CHUNKER_VERSION,
                "extraction_revision": int(source.get("revision") or 1),
                "clean_text_sha256": str(source.get("clean_text_sha256") or "") or None,
                "field_keys": field_keys,
                "quality": {
                    "kind": kind,
                    "labelled_fact": labelled_fact,
                    "block_count": len(block_ids),
                    "field_keys": field_keys,
                    "has_numbers": bool(NUMBER_PATTERN.search(passage_content)),
                    "source_texts": source_texts,
                },
            }
        )

    def flush() -> None:
        nonlocal group, group_types
        if not group:
            return
        for content, units in _pack_units(group, target, maximum, overlap):
            add_passage(content, units, False, _kind_for(units))
        group = []
        group_types = []

    def flush_units(units: list[_Unit], labelled: bool) -> None:
        nonlocal group_types
        group_types = list(dict.fromkeys(unit.block_type for unit in units))
        if labelled:
            for unit in units:
                for content, packed_units in _pack_units([unit], target, maximum, 0):
                    add_passage(content, packed_units, True, "fact")
        else:
            for content, packed_units in _pack_units(units, target, maximum, overlap):
                add_passage(content, packed_units, False, _kind_for(packed_units))
        group_types = []

    facts_passage = _facts_passage(facts)
    if facts_passage is not None:
        passages.append(facts_passage)

    cursor = 0
    for index, block in enumerate(blocks or []):
        if not isinstance(block, dict):
            block = {"type": "paragraph", "page": 1, "text": str(block or "")}
        block_type = str(block.get("type") or "paragraph")
        page = int(block.get("page") or 1)
        block_id = str(block.get("block_id") or block.get("id") or f"block-{index}")
        raw_text = str(block.get("text") or "")
        if block.get("offset_start") is not None and block.get("offset_end") is not None:
            start = int(block["offset_start"])
            end = int(block["offset_end"])
        else:
            start = cursor
            end = cursor + max(len(raw_text), 1)
        cursor = max(cursor, end) + 1
        if block_type == "heading":
            flush()
            value = clean_text(raw_text)[:200]
            if not value:
                continue
            try:
                level = max(1, min(6, int(block.get("level") or 1)))
            except (TypeError, ValueError):
                level = 1
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, value))
            section = " > ".join(text for _, text in heading_stack)
            section_start = start
            continue
        units = _block_units(block, block_id, start, end, page, block_type)
        if not units:
            continue
        if block_type == "table":
            flush()
            flush_units(units, labelled=False)
            continue
        if group and group[-1].page != page:
            flush()
        for unit in units:
            if unit.labelled_fact:
                flush()
                flush_units([unit], labelled=True)
                continue
            group_types.append(block_type)
            group.append(unit)

    flush()

    seen: set[str] = set()
    unique: list[dict] = []
    for passage in passages:
        digest = text_sha256(passage["content"])
        if digest in seen:
            continue
        seen.add(digest)
        passage["char_count"] = len(passage["content"])
        passage["content_sha256"] = digest
        unique.append(passage)
        if len(unique) >= limit:
            break

    for index, passage in enumerate(unique):
        passage["position"] = index
    return unique


def _kind_for(units: list[_Unit]) -> str:
    if any(unit.block_type == "table" for unit in units):
        return "table"
    return "text"


def coverage_ratio(passages: list[dict], total_chars: int) -> float:
    if total_chars <= 0:
        return 1.0
    ranges = sorted(
        (int(item["char_start"]), int(item["char_end"]))
        for item in passages
        if item.get("char_start") is not None and item.get("char_end") is not None
    )
    covered = 0
    cursor = 0
    for start, end in ranges:
        start = max(start, cursor)
        if end <= start:
            continue
        covered += end - start
        cursor = end
    return min(1.0, covered / total_chars)
