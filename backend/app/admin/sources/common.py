import csv
import json
import re

from app.admin.sources import quality
from app.admin.sources.schemas import SourceProblem

CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
LIST_PATTERN = re.compile(r"^\s*(?:[-•*]|\(?\d+[.)]|[a-zA-Z][.)])\s+")
MAX_SERIALIZED_BYTES = 2 * 1024 * 1024
MIN_TEXT_CHARS = 200


def clean_text(value: object) -> str:
    raw = str(value or "")
    raw = raw.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    return CONTROL_PATTERN.sub("", raw).strip()


def warning(code: str, message: str, **extra: object) -> dict:
    item = {"code": code, "message": message}
    item.update(extra)
    return item


def rejection(
    code: str,
    message: str,
    status: int = 422,
    *,
    detected: str | None = None,
    reason: str | None = None,
) -> SourceProblem:
    return SourceProblem(status, code, message, detected=detected, reason=reason)


def unsupported_type(detected: str | None = None, reason: str = "unknown_type") -> SourceProblem:
    key = str(detected or "").lstrip(".") or None
    message = f"Detected: .{key} (not accepted)" if key else "This file type is not supported."
    return rejection("unsupported_type", message, detected=key, reason=reason)


def all_text(blocks: list[dict]) -> str:
    parts: list[str] = []
    for block in blocks:
        if block.get("type") == "table":
            parts.extend(str(cell) for cell in block.get("header") or [])
            for row in block.get("rows") or []:
                parts.extend(str(cell) for cell in row)
        elif block.get("text"):
            parts.append(str(block["text"]))
    return " ".join(parts)


def first_heading(blocks: list[dict]) -> str:
    return next(
        (clean_text(block.get("text")) for block in blocks if block.get("type") == "heading"),
        "",
    )


def is_sample(text: str) -> bool:
    return "prototype sample" in str(text or "").casefold()


def finalize(
    blocks: list[dict],
    *,
    page_count: int,
    warnings: list[dict] | None = None,
    title: str = "",
    filename: str = "",
    minimum_chars: int = MIN_TEXT_CHARS,
    source_format: str = "",
    source_text: str = "",
    secondary_text: str = "",
    ocr: bool = False,
    dehyphenate: bool = False,
) -> dict:
    text = all_text(blocks)
    char_count = len(text)
    if char_count < minimum_chars:
        raise SourceProblem(
            422,
            "no_readable_text",
            "We could not find enough readable text in this file. Use a document with selectable text or a clear image.",
        )
    if len(json.dumps(blocks, ensure_ascii=False).encode("utf-8")) > MAX_SERIALIZED_BYTES:
        raise SourceProblem(422, "too_much_text", "This file contains too much text.")
    result = {
        "blocks": blocks,
        "page_count": max(1, int(page_count or 1)),
        "char_count": char_count,
        "warnings": list(warnings or []),
        "truncated": False,
        "title": clean_text(title or first_heading(blocks) or filename)[:200],
        "is_sample": is_sample(text),
    }
    quality.finalize_result(
        result,
        source_format=source_format,
        source_text=source_text or text,
        secondary_text=secondary_text,
        ocr=ocr,
        dehyphenate=dehyphenate,
    )
    result["char_count"] = len(quality.all_text(result["blocks"]))
    return result


def detect_delimiter(text: str) -> str | None:
    sample = "\n".join(line for line in text.splitlines() if line.strip())[:4096]
    if not sample:
        return None
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        pass
    lines = [line for line in sample.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    for delimiter in (",", ";", "\t", "|"):
        counts = [line.count(delimiter) for line in lines]
        if counts[0] > 0 and sum(1 for count in counts if count > 0) / len(counts) >= 0.6:
            return delimiter
    return None


def sanitize_filename(value: object, default: str = "source") -> str:
    name = clean_text(str(value or "")).replace("\\", "/").split("/")[-1]
    name = name.replace('"', "").replace(";", "").strip(" .")
    return (name or default)[:200]
