import hashlib
import re
import unicodedata

from app.admin.sources.quality import stable_id

CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff")
HYPHEN_BREAK = re.compile(r"(?<=[A-Za-z])-\s+(?=[a-z])")
GENERIC_HEADERS = {"field", "item", "label", "particulars", "description", "details"}


def normalise(value: object, *, dehyphenate: bool = False) -> tuple[str, int]:
    text = unicodedata.normalize("NFC", str(value or ""))
    for character in ZERO_WIDTH:
        text = text.replace(character, "")
    text = text.replace("\u00ad", "")
    text = text.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    text = CONTROL_PATTERN.sub("", text)
    text = " ".join(text.split())
    joins = 0
    if dehyphenate:
        text, joins = HYPHEN_BREAK.subn("", text)
    return text, joins


def _furniture_index(page_furniture: object) -> dict[str, set[int]]:
    index: dict[str, set[int]] = {}
    for item in page_furniture or []:
        if isinstance(item, dict):
            raw = item.get("text")
            pages = item.get("pages")
            if pages is None and item.get("page") is not None:
                pages = [item.get("page")]
        else:
            raw = item
            pages = None
        text, _ = normalise(raw)
        if not text:
            continue
        values: set[int] = set()
        for page in pages or []:
            try:
                values.add(int(page))
            except (TypeError, ValueError):
                continue
        index.setdefault(text.casefold(), set()).update(values)
    return index


def _is_furniture(block: dict, page: int, furniture: dict[str, set[int]]) -> bool:
    text, _ = normalise(block.get("text"))
    if not text:
        return False
    pages = furniture.get(text.casefold())
    return pages is not None and (not pages or page in pages)


def _table_rows(block: dict) -> tuple[list[str], list[list[str]]]:
    cells = block.get("cells")
    rows: list[list[str]] = []
    header: list[str] = []
    if isinstance(cells, list) and cells:
        for row in cells:
            if not isinstance(row, list):
                continue
            values = [
                normalise(cell.get("text"))[0] if isinstance(cell, dict) else normalise(cell)[0]
                for cell in row
            ]
            rows.append(values)
        first = cells[0] if isinstance(cells[0], list) else []
        if first and all(isinstance(cell, dict) and cell.get("is_header") for cell in first):
            header = rows[0]
            rows = rows[1:]
    if not header:
        header = [normalise(cell)[0] for cell in block.get("header") or []]
        if header:
            rows = [[normalise(cell)[0] for cell in row] for row in block.get("rows") or []]
    if not header and rows:
        header = [f"Column {index + 1}" for index in range(max(len(row) for row in rows))]
    return header, rows


def _flatten_table(block: dict) -> tuple[str, list[dict]]:
    header, rows = _table_rows(block)
    generic = len(header) >= 2 and header[0].casefold() in GENERIC_HEADERS
    lines: list[str] = []
    pairs: list[dict] = []
    for row in rows:
        rendered: list[str] = []
        for index, value in enumerate(row):
            if not value:
                continue
            label = header[index] if index < len(header) and header[index] else f"Column {index + 1}"
            item = f"{label}: {value}"
            rendered.append(item)
            pairs.append({"label": label, "value": value, "text": item})
        if generic and len(row) >= 2 and row[0] and row[1]:
            pairs.append(
                {
                    "label": row[0],
                    "value": row[1],
                    "text": f"{row[0]}: {row[1]}",
                    "quote": row[1],
                }
            )
        if rendered:
            lines.append(" | ".join(rendered))
    return "\n".join(lines), pairs


def _render(block: dict, block_type: str, dehyphenate: bool) -> tuple[str, int, list[dict]]:
    if block_type == "table":
        text, pairs = _flatten_table(block)
        return text, 0, pairs
    raw = block.get("text")
    text, joins = normalise(raw, dehyphenate=dehyphenate)
    if block_type == "list_item":
        marker = str(block.get("marker") or "").strip()
        if not marker:
            marker = "1." if block.get("ordered") else "•"
        try:
            level = max(1, min(6, int(block.get("level") or 1)))
        except (TypeError, ValueError):
            level = 1
        text = f"{'  ' * (level - 1)}{marker} {text}".rstrip()
    return text, joins, []


def build_clean_text(
    blocks: list[dict],
    page_furniture: object = None,
    *,
    dehyphenate: bool = False,
) -> dict:
    furniture = _furniture_index(page_furniture)
    lines: list[str] = []
    cleaned: list[dict] = []
    removed_furniture = 0
    joined_hyphenations = 0
    flattened_tables = 0
    cursor = 0

    for raw in blocks or []:
        if not isinstance(raw, dict):
            continue
        try:
            page = max(1, int(raw.get("page") or 1))
        except (TypeError, ValueError):
            page = 1
        if _is_furniture(raw, page, furniture):
            removed_furniture += 1
            continue
        block_type = str(raw.get("type") or "paragraph")
        if block_type not in {"paragraph", "heading", "list_item", "table", "footnote", "caption"}:
            block_type = "paragraph"
        text, joins, table_pairs = _render(raw, block_type, dehyphenate)
        joined_hyphenations += joins
        if block_type == "table":
            flattened_tables += 1
        if not text.strip():
            continue
        try:
            order = int(raw.get("order") if raw.get("order") is not None else len(cleaned))
        except (TypeError, ValueError):
            order = len(cleaned)
        lines.append(text)
        cleaned.append(
            {
                "block_id": str(raw.get("id") or stable_id(page, order, raw)),
                "page": page,
                "order": order,
                "type": block_type,
                "text": text,
                "offset_start": cursor,
                "offset_end": cursor + len(text),
                "table_pairs": table_pairs,
            }
        )
        cursor += len(text) + 1

    text = "\n".join(lines)
    return {
        "text": text,
        "blocks": cleaned,
        "normalisation_report": {
            "removed_furniture": removed_furniture,
            "joined_hyphenations": joined_hyphenations,
            "flattened_tables": flattened_tables,
        },
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
