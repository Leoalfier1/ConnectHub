import hashlib
import re

from app.admin.indexing.config import (
    max_passages,
    passage_max_chars,
    passage_target_chars,
)

CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+")


def clean_text(value: object) -> str:
    raw = str(value or "")
    raw = raw.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    raw = CONTROL_PATTERN.sub("", raw)
    return " ".join(raw.split())


def text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _block_text(block: dict) -> str:
    if block.get("type") == "table":
        parts: list[str] = []
        header = [clean_text(cell) for cell in block.get("header") or []]
        if any(header):
            parts.append(" | ".join(header))
        for row in block.get("rows") or []:
            cells = [clean_text(cell) for cell in row]
            if any(cells):
                parts.append(" | ".join(cells))
        return clean_text(" ".join(parts))
    return clean_text(block.get("text"))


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


def _pack_texts(texts: list[str], target: int, maximum: int) -> list[str]:
    chunks: list[str] = []
    current = ""
    for text in texts:
        for piece in _split_long_text(text, maximum):
            candidate = f"{current} {piece}".strip()
            if current and len(candidate) > target:
                chunks.append(current)
                current = piece
            elif len(piece) > maximum:
                chunks.extend(_split_long_text(piece, maximum))
            else:
                current = candidate
    if current:
        chunks.append(current)
    return [chunk for chunk in chunks if chunk]


def build_passages(
    blocks: list[dict] | None,
    *,
    passage_limit: int | None = None,
) -> list[dict]:
    target = passage_target_chars()
    maximum = passage_max_chars()
    limit = passage_limit if passage_limit is not None else max_passages()

    passages: list[dict] = []
    section = ""
    group: list[str] = []
    page_start: int | None = None
    page_end: int | None = None
    group_types: list[str] = []

    def flush() -> None:
        nonlocal group, page_start, page_end, group_types
        if not group:
            return
        for content in _pack_texts(group, target, maximum):
            passages.append(
                {
                    "position": len(passages),
                    "content": content,
                    "section": section or None,
                    "page_number": page_start or 1,
                    "metadata": {
                        "page_start": page_start,
                        "page_end": page_end,
                        "block_types": list(dict.fromkeys(group_types)),
                    },
                }
            )
        group = []
        page_start = None
        page_end = None
        group_types = []

    for block in blocks or []:
        block_type = str(block.get("type") or "paragraph")
        text = _block_text(block)
        if not text:
            continue
        page = int(block.get("page") or 1)
        if block_type == "heading":
            flush()
            section = text[:200]
            continue
        if page_end is not None and page != page_end:
            flush()
        if page_start is None:
            page_start = page
        page_end = page
        group_types.append(block_type)
        group.append(text)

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
