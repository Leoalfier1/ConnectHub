import hashlib
import io
import json
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher

SCHEMA_VERSION = 2
EXTRACTOR_VERSION = "schema-v2-quality-v1"
QUALITY_MIN_COVERAGE = 0.97
QUALITY_MIN_OCR_COVERAGE = 0.90
QUALITY_MIN_SCORE = 85
READING_ORDER_MIN_COVERAGE = 0.20
COVERAGE_PENALTY_CAP = 30
ISSUE_PENALTIES = {"high": 15, "medium": 5, "low": 1}

CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
DEHYPHENATION_PATTERN = re.compile(r"(?<=[A-Za-z])-\s+(?=[a-z])")
LIST_MARKER_PATTERN = re.compile(r"^\s*(?:(?P<ordered>\d+[.)])|(?P<unordered>[-•*]))\s+")
LIGATURES = str.maketrans(
    {
        "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
        "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st", "\u0153": "oe",
        "\u00e6": "ae", "\u00c6": "AE",
    }
)
ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff")

VALUE_PATTERNS = {
    "currency": re.compile(
        r"(?:[₱$€£]\s?\d[\d,]*(?:\.\d{2})?|\b(?:PHP|USD|EUR|GBP)\s?\d[\d,]*(?:\.\d{2})?\b)",
        re.IGNORECASE,
    ),
    "percent": re.compile(r"\b\d+(?:\.\d+)?\s?%"),
    "date": re.compile(
        r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}|"
        r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4})\b",
        re.IGNORECASE,
    ),
    "duration": re.compile(
        r"\b\d+(?:\.\d+)?\s+(?:working\s+|calendar\s+)?(?:second|minute|hour|day|week|month|year)s?\b",
        re.IGNORECASE,
    ),
    "phone": re.compile(r"(?:\+\d[\d\-() ]{7,}\d|\b\d{4}[- ]\d{3}[- ]\d{3}\b|\b\d{10,11}\b)"),
    "id": re.compile(r"\b(?=[A-Z0-9]{6,}\b)(?=[A-Z0-9]*\d)[A-Z]{1,5}\d[A-Z0-9]{4,}\b"),
}
OCR_CONFUSION_PATTERN = re.compile(r"\b[A-Za-z0-9]*(?:\d[OIl]\d|\d[OIl]\b|[A-Z]0[A-Z])[A-Za-z0-9]*\b")


def normalize_text(value: object, *, dehyphenate: bool = False) -> str:
    text = unicodedata.normalize("NFC", str(value or ""))
    text = text.translate(LIGATURES)
    for character in ZERO_WIDTH:
        text = text.replace(character, "")
    text = text.replace("\u00ad", "").replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    text = CONTROL_PATTERN.sub("", text)
    if dehyphenate:
        text = DEHYPHENATION_PATTERN.sub("", text)
    return " ".join(text.split())


def stable_id(page: int, order: int, block: dict) -> str:
    existing = str(block.get("id") or "")
    if existing:
        return existing
    seed = json.dumps(
        {"page": int(page or 1), "order": int(order), "type": str(block.get("type") or "paragraph"),
         "text": str(block.get("text") or "")},
        sort_keys=True,
        ensure_ascii=False,
    )
    return "b" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def block_text(block: dict) -> str:
    if not isinstance(block, dict):
        return ""
    if str(block.get("type") or "") == "table":
        parts: list[str] = []
        for row in block.get("cells") or []:
            if isinstance(row, list):
                parts.extend(str(cell.get("text") or "") for cell in row if isinstance(cell, dict))
        if parts:
            return " ".join(part for part in parts if part)
        parts.extend(str(cell) for cell in block.get("header") or [])
        for row in block.get("rows") or []:
            parts.extend(str(cell) for cell in row)
        return " ".join(part for part in parts if part)
    return str(block.get("text") or "")


def all_text(blocks: list[dict]) -> str:
    return " ".join(part for part in (block_text(block) for block in blocks or []) if part)


def page_texts(blocks: list[dict]) -> dict[int, str]:
    pages: dict[int, list[str]] = {}
    for block in blocks or []:
        page = max(1, int(block.get("page") or 1)) if isinstance(block, dict) else 1
        text = block_text(block)
        if text:
            pages.setdefault(page, []).append(text)
    return {page: " ".join(parts) for page, parts in sorted(pages.items())}


def _cell(text: object, *, header: bool = False, rowspan: int = 1, colspan: int = 1) -> dict:
    return {
        "text": normalize_text(text),
        "rowspan": max(1, int(rowspan or 1)),
        "colspan": max(1, int(colspan or 1)),
        "is_header": bool(header),
    }


def _table_cells(block: dict) -> list[list[dict]]:
    existing = block.get("cells")
    if isinstance(existing, list) and existing:
        rows: list[list[dict]] = []
        for row in existing:
            if isinstance(row, list):
                rows.append([_cell(cell.get("text"), header=cell.get("is_header"),
                                   rowspan=cell.get("rowspan", 1), colspan=cell.get("colspan", 1))
                             if isinstance(cell, dict) else _cell(cell) for cell in row])
        if rows:
            return rows
    header_rows = max(0, int(block.get("header_rows") or (1 if block.get("header") else 0)))
    rows: list[list[dict]] = []
    header_values = [str(text) for text in block.get("header") or []]
    if header_values:
        rows.append([_cell(text, header=True) for text in header_values])
    for row in block.get("rows") or []:
        rows.append([
            _cell(cell, header=bool(header_values) and index < header_rows and len(rows) == 0)
            for index, cell in enumerate(row)
        ])
    return rows


def _sync_table_views(block: dict) -> None:
    cells = block.get("cells") or []
    block["header"] = [
        str(cell.get("text") or "")
        for cell in (cells[0] if cells and cells[0] and all(item.get("is_header") for item in cells[0]) else [])
    ]
    block["rows"] = [
        [str(cell.get("text") or "") for cell in row]
        for row in cells[1:] if block["header"]
    ] or [
        [str(cell.get("text") or "") for cell in row]
        for row in cells
    ]
    block["row_count"] = len(cells)
    block["col_count"] = max((sum(int(cell.get("colspan") or 1) for cell in row) for row in cells), default=0)
    block["header_rows"] = 1 if block["header"] else 0


def upgrade_blocks(
    blocks: list[dict],
    *,
    source_format: str = "",
    extractor: str = "",
    ocr: bool = False,
    confidence: float | None = None,
    dehyphenate: bool = False,
) -> list[dict]:
    upgraded: list[dict] = []
    for order, raw in enumerate(blocks or []):
        if not isinstance(raw, dict):
            continue
        block = dict(raw)
        block_type = str(block.get("type") or "paragraph")
        if block_type not in {"paragraph", "heading", "list_item", "table", "footnote", "caption"}:
            block_type = "paragraph"
        block["type"] = block_type
        block["page"] = max(1, int(block.get("page") or 1))
        if block_type == "table":
            block["cells"] = _table_cells(block)
            _sync_table_views(block)
            block.setdefault("continued_from", None)
            block.setdefault("continued_to", None)
        else:
            text = normalize_text(block.get("text"), dehyphenate=dehyphenate)
            block["text"] = text
        if block_type == "heading":
            level = block.get("level")
            try:
                block["level"] = max(1, min(6, int(level or 2)))
            except (TypeError, ValueError):
                block["level"] = 2
        if block_type == "list_item":
            marker = str(block.get("marker") or "")
            ordered = bool(block.get("ordered"))
            match = LIST_MARKER_PATTERN.match(str(raw.get("text") or ""))
            if match:
                marker = marker or match.group("ordered") or match.group("unordered") or ""
                ordered = ordered or bool(match.group("ordered"))
            try:
                level = max(1, min(6, int(block.get("level") or 1)))
            except (TypeError, ValueError):
                level = 1
            block.update({"marker": marker, "level": level, "ordered": ordered})
        source = dict(block.get("source") or {})
        source.update(
            {
                "bbox": source.get("bbox") or [0, 0, 0, 0],
                "extractor": str(source.get("extractor") or extractor or source_format or "unknown"),
                "ocr": bool(source.get("ocr", ocr)),
                "confidence": source.get("confidence", confidence),
            }
        )
        block["source"] = source
        block["order"] = int(block.get("order") if block.get("order") is not None else order)
        block["id"] = stable_id(block["page"], order, block)
        upgraded.append(block)
    for order, block in enumerate(upgraded):
        block["order"] = order
    return upgraded


def _item_box(item: dict):
    box = item.get("bbox")
    if isinstance(box, list) and len(box) == 4:
        return [float(v) for v in box]
    return None


def _gutter_x(items: list[dict]) -> float | None:
    boxes = [b for b in (_item_box(i) for i in items) if b]
    if len(boxes) < 8:
        return None
    x_min, x_max = min(b[0] for b in boxes), max(b[2] for b in boxes)
    width = x_max - x_min
    if width <= 0:
        return None
    boxes = [b for b in boxes if (b[2] - b[0]) < 0.6 * width]  # ignore full-width titles
    lo, hi = x_min + 0.35 * width, x_min + 0.65 * width
    spans = sorted((max(b[0], lo), min(b[2], hi)) for b in boxes if b[2] > lo and b[0] < hi)
    cursor, best_gap, best_mid = lo, 0.0, None
    for start, end in spans:
        if start - cursor > best_gap:
            best_gap, best_mid = start - cursor, (cursor + start) / 2
        cursor = max(cursor, end)
    if hi - cursor > best_gap:
        best_gap, best_mid = hi - cursor, (cursor + hi) / 2
    if best_mid is None or best_gap < max(12.0, 0.03 * width):
        return None
    if min(sum(1 for b in boxes if b[2] <= best_mid + 2),
           sum(1 for b in boxes if b[0] >= best_mid - 2)) < 3:
        return None
    return best_mid


def reading_order(lines: list[dict]) -> list[dict]:
    items = [dict(i) for i in lines or [] if i and str(i.get("text") or "").strip()]
    if not items:
        return []
    pages: dict[int, list[dict]] = {}
    for item in items:
        pages.setdefault(max(1, int(item.get("page") or 1)), []).append(item)

    def sort_key(item):
        box = _item_box(item) or [0.0, 0.0, 0.0, 0.0]
        return (box[1], box[0], str(item.get("text") or ""))

    ordered: list[dict] = []
    for page in sorted(pages):
        page_items = pages[page]
        gutter = _gutter_x(page_items)
        if gutter is None:
            ordered.extend(sorted(page_items, key=sort_key))
            continue
        left, right = [], []
        for item in page_items:
            box = _item_box(item) or [0.0, 0.0, 0.0, 0.0]
            (left if (box[0] + box[2]) / 2 < gutter else right).append(item)
        ordered.extend(sorted(left, key=sort_key))
        ordered.extend(sorted(right, key=sort_key))
    for order, item in enumerate(ordered):
        item["order"] = order
    return ordered
    items = [dict(item) for item in lines or [] if item and str(item.get("text") or "").strip()]
    if not items:
        return []
    pages: dict[int, list[dict]] = {}
    for item in items:
        pages.setdefault(max(1, int(item.get("page") or 1)), []).append(item)
    ordered: list[dict] = []
    for page in sorted(pages):
        page_items = pages[page]
        bboxes = [item.get("bbox") for item in page_items if isinstance(item.get("bbox"), list) and len(item["bbox"]) == 4]
        if len(bboxes) < 4:
            ordered.extend(sorted(page_items, key=lambda item: (
                float(item.get("bbox")[1]) if isinstance(item.get("bbox"), list) and len(item["bbox"]) == 4 else 0,
                float(item.get("bbox")[0]) if isinstance(item.get("bbox"), list) and len(item["bbox"]) == 4 else 0,
                str(item.get("text") or ""),
            )))
            continue
        mid = sorted((float(box[0]) + float(box[2])) / 2 for box in bboxes)[len(bboxes) // 2]
        left = [item for item in page_items if isinstance(item.get("bbox"), list)
                and (float(item["bbox"][0]) + float(item["bbox"][2])) / 2 < mid]
        right = [item for item in page_items if item not in left]
        key = lambda item: (
            float(item["bbox"][1]) if isinstance(item.get("bbox"), list) and len(item["bbox"]) == 4 else 0,
            float(item["bbox"][0]) if isinstance(item.get("bbox"), list) and len(item["bbox"]) == 4 else 0,
            str(item.get("text") or ""),
        )
        if left and right:
            ordered.extend(sorted(left, key=key))
            ordered.extend(sorted(right, key=key))
        else:
            ordered.extend(sorted(page_items, key=key))
    for order, item in enumerate(ordered):
        item["order"] = order
    return ordered


def _block_bbox(item: dict) -> object:
    bbox = item.get("bbox")
    if isinstance(bbox, list) and len(bbox) == 4:
        return bbox
    source = item.get("source")
    if isinstance(source, dict):
        bbox = source.get("bbox")
        if isinstance(bbox, list) and len(bbox) == 4:
            return bbox
    return None


def remove_page_furniture(pages: list[list[dict]]) -> tuple[list[list[dict]], list[dict]]:
    marked: list[list[tuple[dict, bool, str]]] = []
    counts: Counter[str] = Counter()
    page_sets: dict[str, set[int]] = {}
    for page_number, items in enumerate(pages or [], start=1):
        entries: list[tuple[dict, bool, str]] = []
        heights = [
            float(bbox[3])
            for bbox in (_block_bbox(item) for item in items)
            if isinstance(bbox, list) and len(bbox) == 4
        ]
        height = max(heights, default=1000.0) or 1000.0
        for item in items:
            bbox = _block_bbox(item)
            text = normalize_text(block_text(item) if item.get("type") == "table" else item.get("text"))
            edge = False
            if isinstance(bbox, list) and len(bbox) == 4 and text:
                edge = float(bbox[1]) <= height * 0.12 or float(bbox[3]) >= height * 0.88
            if edge and text:
                counts[text] += 1
                page_sets.setdefault(text, set()).add(page_number)
            entries.append((dict(item), edge, text))
        marked.append(entries)
    furniture = [
        {"text": text, "pages": sorted(page_sets.get(text, set()))}
        for text, count in counts.items()
        if count >= 2
    ]
    repeated = {item["text"] for item in furniture}
    cleaned = [[item for item, edge, text in entries if not (edge and text in repeated)] for entries in marked]
    return cleaned, sorted(furniture, key=lambda item: (item["pages"][0], item["text"]))


def verify_table_shape(block: dict) -> list[dict]:
    cells = block.get("cells") or []
    if not cells:
        return []
    widths = [sum(int(cell.get("colspan") or 1) for cell in row if isinstance(cell, dict)) for row in cells]
    expected = max(widths, default=0)
    issues: list[dict] = []
    if len(set(widths)) > 1:
        issues.append({
            "code": "table_shape_mismatch",
            "severity": "medium",
            "message": "A table has rows with different column counts.",
            "block_id": block.get("id"),
        })
    if expected < 1:
        issues.append({
            "code": "table_empty",
            "severity": "low",
            "message": "A table has no readable cells.",
            "block_id": block.get("id"),
        })
    return issues


def merge_table_continuations(blocks: list[dict]) -> list[dict]:
    result: list[dict] = []
    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        current = dict(block)
        if result and current.get("type") == "table" and result[-1].get("type") == "table":
            previous = result[-1]
            same_shape = int(previous.get("col_count") or 0) == int(current.get("col_count") or 0)
            continued = bool(previous.get("continued_to") or current.get("continued_from"))
            repeated_header = (previous.get("header") or []) == (current.get("header") or [])
            if same_shape and (continued or repeated_header):
                previous_cells = [list(row) for row in previous.get("cells") or []]
                next_cells = [
                    [
                        {**cell, "is_header": False}
                        for cell in row
                        if isinstance(cell, dict)
                    ]
                    for row in current.get("cells") or []
                ]
                next_cells = [row for row in next_cells if row and not all(cell.get("is_header") for cell in row)]
                previous["cells"] = previous_cells + next_cells
                previous["continued_from"] = previous.get("continued_from")
                previous["continued_to"] = current.get("continued_to") or current.get("page")
                previous["pages"] = sorted(set(
                    [int(previous.get("page") or 1)] + list(previous.get("pages") or []) + [int(current.get("page") or 1)]
                ))
                _sync_table_views(previous)
                continue
        result.append(current)
    for order, block in enumerate(result):
        block["order"] = order
    return result


def nest_lists(blocks: list[dict]) -> list[dict]:
    previous_level = 0
    issues: list[dict] = []
    for block in blocks or []:
        if not isinstance(block, dict) or block.get("type") != "list_item":
            continue
        level = max(1, int(block.get("level") or 1))
        if previous_level and level > previous_level + 1:
            issues.append({
                "code": "list_level_jump",
                "severity": "low",
                "message": "A nested list skips a level.",
                "block_id": block.get("id"),
            })
        previous_level = level
    return issues


def coverage_pair(primary: str, secondary: str, *, label: str = "reader", checked: bool = True) -> dict:
    primary_text = normalize_text(primary)
    secondary_text = normalize_text(secondary)
    if not checked or not secondary_text:
        return {
            "checked": False,
            "label": label,
            "character_coverage": 1.0,
            "word_coverage": 1.0,
            "reading_order_coverage": 1.0,
            "missing_words": [],
        }
    primary_chars = Counter(primary_text.replace(" ", ""))
    secondary_chars = Counter(secondary_text.replace(" ", ""))
    matched_chars = sum((primary_chars & secondary_chars).values())
    total_chars = sum(secondary_chars.values()) or 1
    primary_words = Counter(primary_text.split())
    secondary_words = Counter(secondary_text.split())
    matched_words = sum((primary_words & secondary_words).values())
    total_words = sum(secondary_words.values()) or 1
    order_score = SequenceMatcher(
        None, primary_text.split(), secondary_text.split(), autojunk=False
    ).ratio()
    missing_counter = secondary_words - primary_words
    missing_words: list[str] = []
    for word, count in missing_counter.items():
        missing_words.extend([word] * count)
    return {
        "checked": True,
        "label": label,
        "character_coverage": round(matched_chars / total_chars, 4),
        "word_coverage": round(matched_words / total_words, 4),
        "reading_order_coverage": round(order_score, 4),
        "missing_words": missing_words[:50],
    }


def cross_check(
    primary: str,
    secondary: str,
    *,
    label: str = "reader",
    checked: bool = True,
    primary_pages: dict[int, str] | None = None,
    secondary_pages: dict[int, str] | None = None,
) -> dict:
    report = coverage_pair(primary, secondary, label=label, checked=checked)
    if not checked or primary_pages is None or secondary_pages is None:
        return report
    per_page: list[dict] = []
    missing_pages: list[int] = []
    primary_numbers = {int(page) for page in primary_pages}
    secondary_numbers = {int(page) for page in secondary_pages}
    for page in sorted(primary_numbers | secondary_numbers):
        primary_text = str(primary_pages.get(page) or "")
        secondary_text = str(secondary_pages.get(page) or "")
        page_report = coverage_pair(primary_text, secondary_text, label=label, checked=bool(secondary_text))
        page_report["page"] = page
        per_page.append(page_report)
        if secondary_text and not normalize_text(primary_text):
            missing_pages.append(page)
    report["per_page"] = per_page
    report["missing_pages"] = missing_pages
    return report


def pdfplumber_pages(data: bytes) -> dict[int, str]:
    pages: dict[int, str] = {}
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as document:
            for page_number, page in enumerate(document.pages, start=1):
                words: list[dict] = []
                for word in page.extract_words(use_text_flow=False, keep_blank_chars=False) or []:
                    text = str(word.get("text") or "")
                    if not text.strip() or not text.strip("|").strip():
                        continue
                    words.append({
                        "page": page_number,
                        "text": text,
                        "bbox": [
                            float(word.get("x0") or 0),
                            float(word.get("top") or 0),
                            float(word.get("x1") or 0),
                            float(word.get("bottom") or 0),
                        ],
                    })
                ordered = reading_order(words)
                pages[page_number] = normalize_text(
                    " ".join(str(item.get("text") or "") for item in ordered),
                    dehyphenate=True,
                )
    except Exception:
        return {}
    return pages


def merge_reader_pages(
    pages: dict[int, str] | None,
    additions: dict[int, str] | None,
) -> dict[int, str]:
    merged: dict[int, str] = {}
    for page, text in (pages or {}).items():
        value = normalize_text(text, dehyphenate=True)
        if value:
            merged[int(page)] = value
    for page, text in (additions or {}).items():
        value = normalize_text(text, dehyphenate=True)
        if not value:
            continue
        page_number = int(page)
        combined = " ".join(part for part in (merged.get(page_number, ""), value) if part)
        merged[page_number] = normalize_text(combined, dehyphenate=True)
    return merged


def collect_values(text: str) -> dict[str, list[str]]:
    normalized = normalize_text(text)
    found: dict[str, list[str]] = {}
    for name, pattern in VALUE_PATTERNS.items():
        values: list[str] = []
        for match in pattern.finditer(normalized):
            value = match.group(0).strip()
            if value and value not in values:
                values.append(value)
        found[name] = values
    return found


def value_integrity(source_text: str, extracted_text: str, *, reader: str = "second_reader") -> dict:
    source_values = collect_values(source_text)
    extracted = normalize_text(extracted_text)
    missing: list[dict] = []
    found: list[dict] = []
    for name, values in source_values.items():
        for value in values:
            entry = {"kind": name, "value": value}
            if normalize_text(value) in extracted:
                found.append(entry)
            else:
                missing.append(entry)
    return {"reader": reader, "found": found, "missing": missing}


def ocr_confusion_flags(text: str) -> list[dict]:
    flags: list[str] = []
    for match in OCR_CONFUSION_PATTERN.finditer(normalize_text(text)):
        token = match.group(0)
        if token not in flags:
            flags.append(token)
    if not flags:
        return []
    return [{
        "code": "ocr_confusion_risk",
        "severity": "low",
        "message": "OCR may have confused digits and letters in: " + ", ".join(flags[:5]),
        "values": flags[:10],
    }]


def _issue(issue: dict) -> dict:
    severity = str(issue.get("severity") or "low")
    if severity not in ISSUE_PENALTIES:
        severity = "low"
    return {
        "code": str(issue.get("code") or "quality_issue"),
        "severity": severity,
        "message": str(issue.get("message") or ""),
        **{key: value for key, value in issue.items() if key not in {"code", "severity", "message"}},
    }


def quality_report(
    *,
    blocks: list[dict],
    coverage: dict,
    value_check: dict,
    issues: list[dict] | None = None,
    page_furniture: list[dict] | None = None,
    ocr: bool = False,
) -> dict:
    all_issues = sorted((_issue(item) for item in issues or []), key=lambda item: (
        item["severity"] != "high", item["severity"] != "medium", item["code"]
    ))
    minimum = QUALITY_MIN_OCR_COVERAGE if ocr else QUALITY_MIN_COVERAGE
    character = float(coverage.get("character_coverage") or 1.0)
    word = float(coverage.get("word_coverage") or 1.0)
    shortfall = max(0.0, minimum - min(character, word))
    penalty = sum(ISSUE_PENALTIES[item["severity"]] for item in all_issues)
    coverage_penalty = min(COVERAGE_PENALTY_CAP, round(100 * shortfall, 2))
    score = max(0.0, min(100.0, round(100 - penalty - coverage_penalty, 1)))
    for item in all_issues:
        if item["code"] in {
            "value_missing", "coverage_below_ocr_min", "coverage_below_min",
            "coverage_page_missing", "reading_order_mismatch",
        }:
            item["severity"] = "high"
    penalty = sum(ISSUE_PENALTIES[_issue(item)["severity"]] for item in all_issues)
    score = max(0.0, min(100.0, round(100 - penalty - coverage_penalty, 1)))
    high = any(item["severity"] == "high" for item in all_issues)
    needs_confirmation = bool(high or score < QUALITY_MIN_SCORE or coverage_penalty >= COVERAGE_PENALTY_CAP)
    return {
        "schema_version": SCHEMA_VERSION,
        "score": score,
        "minimum_score": QUALITY_MIN_SCORE,
        "minimum_coverage": minimum,
        "coverage": coverage,
        "coverage_shortfall": round(shortfall, 4),
        "coverage_penalty": coverage_penalty,
        "value_check": value_check,
        "issues": sorted(all_issues, key=lambda item: (
            item["severity"] != "high", item["severity"] != "medium", item["code"]
        )),
        "block_count": len(blocks or []),
        "page_furniture": page_furniture or [],
        "needs_confirmation": needs_confirmation,
    }


def finalize_result(
    result: dict,
    *,
    source_format: str = "",
    source_text: str = "",
    source_pages: dict[int, str] | None = None,
    secondary_text: str = "",
    secondary_pages: dict[int, str] | None = None,
    ocr: bool = False,
    dehyphenate: bool = False,
    extractor: str = "",
    confidence: float | None = None,
) -> dict:
    blocks = upgrade_blocks(
        result.get("blocks") or [],
        source_format=source_format,
        extractor=extractor or source_format,
        ocr=ocr or bool(result.get("ocr_used")),
        confidence=confidence if confidence is not None else result.get("ocr_confidence"),
        dehyphenate=dehyphenate,
    )
    pages: dict[int, list[dict]] = {}
    for block in blocks:
        pages.setdefault(int(block.get("page") or 1), []).append(block)
    cleaned_pages, furniture = remove_page_furniture([pages.get(page, []) for page in sorted(pages)])
    blocks = [block for page in cleaned_pages for block in page]
    blocks = merge_table_continuations(blocks)
    issues: list[dict] = []
    for block in blocks:
        if block.get("type") == "table":
            issues.extend(verify_table_shape(block))
    issues.extend(nest_lists(blocks))
    extracted_text = all_text(blocks)
    normalized_source_pages = {
        int(page): normalize_text(text, dehyphenate=dehyphenate)
        for page, text in (source_pages if source_pages is not None else page_texts(blocks)).items()
    }
    normalized_secondary_pages = {
        int(page): normalize_text(text, dehyphenate=dehyphenate)
        for page, text in (secondary_pages or {}).items()
    }
    if normalized_secondary_pages:
        reader_text = " ".join(normalized_secondary_pages[page] for page in sorted(normalized_secondary_pages))
    else:
        reader_text = normalize_text(secondary_text, dehyphenate=dehyphenate)
    primary_source = normalize_text(source_text, dehyphenate=dehyphenate) if source_text else " ".join(
        normalized_source_pages[page] for page in sorted(normalized_source_pages)
    )
    checked = bool(reader_text)
    coverage = cross_check(
        primary_source,
        reader_text,
        label="second_reader",
        checked=checked,
        primary_pages=normalized_source_pages if checked else None,
        secondary_pages=normalized_secondary_pages if checked else None,
    )
    minimum = QUALITY_MIN_OCR_COVERAGE if ocr else QUALITY_MIN_COVERAGE
    if checked:
        missing_pages = [int(page) for page in coverage.get("missing_pages") or []]
        character = float(coverage.get("character_coverage") or 1.0)
        word = float(coverage.get("word_coverage") or 1.0)
        if missing_pages:
            issues.append({
                "code": "coverage_page_missing",
                "severity": "high",
                "message": "The second reader found pages missing from the extraction: "
                           + ", ".join(str(page) for page in missing_pages) + ".",
                "pages": missing_pages,
            })
        elif character < minimum or word < minimum:
            issues.append({
                "code": "coverage_below_ocr_min" if ocr else "coverage_below_min",
                "severity": "high",
                "message": "The second reader found text missing from the extraction.",
            })
        elif float(coverage.get("reading_order_coverage") or 1.0) < READING_ORDER_MIN_COVERAGE:
            issues.append({
                "code": "reading_order_mismatch",
                "severity": "high",
                "message": "The extracted reading order does not match the second reader.",
            })
    value_source = reader_text or primary_source
    value_check = value_integrity(value_source, extracted_text) if value_source else {
        "reader": "second_reader", "found": [], "missing": [],
    }
    for missing in value_check["missing"]:
        if missing["kind"] in {"currency", "date", "duration"}:
            issues.append({
                "code": "value_missing",
                "severity": "high",
                "message": f"A {missing['kind']} value is missing from the extraction: {missing['value']}.",
                "kind": missing["kind"],
                "value": missing["value"],
            })
    if ocr:
        issues.extend(ocr_confusion_flags(extracted_text))
    report = quality_report(
        blocks=blocks,
        coverage=coverage,
        value_check=value_check,
        issues=issues,
        page_furniture=furniture,
        ocr=ocr,
    )
    result.update(
        {
            "schema_version": SCHEMA_VERSION,
            "blocks": blocks,
            "page_furniture": furniture,
            "quality": report,
            "quality_score": report["score"],
            "issues": report["issues"],
            "extractor_version": EXTRACTOR_VERSION,
            "needs_confirmation": report["needs_confirmation"],
            "status": "needs_confirmation" if report["needs_confirmation"] else "done",
        }
    )
    return result
