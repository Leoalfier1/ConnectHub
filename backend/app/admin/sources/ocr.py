import io
import re
import statistics
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from app.admin.sources.common import LIST_PATTERN, clean_text, warning
from app.admin.sources.config import (
    ocr_enabled,
    ocr_engine,
    ocr_langs,
    ocr_max_pages,
    ocr_min_confidence,
    ocr_timeout_seconds,
    tesseract_cmd,
)
from app.admin.sources.schemas import SourceProblem

INSTALL_HINT = (
    "OCR is not installed on the server. Install Tesseract OCR, add the eng, fil and ceb "
    "language packs, then set TESSERACT_CMD if it is not on PATH."
)
CURRENCY_PATTERN = re.compile(r"(?:[₱$€£]|PHP|USD)\s?\d[\d,]*(?:\.\d{2})?", re.I)
DURATION_PATTERN = re.compile(r"\b\d+\s+(?:working\s+|calendar\s+)?(?:days?|hours?|weeks?|months?)\b", re.I)
MIXED_TOKEN_PATTERN = re.compile(r"\b(?=\S*\d)(?=\S*[A-Za-z])[A-Za-z0-9₱$€£]{2,}\b")
NUMBER_CONTEXT = re.compile(r"(?:₱|PHP|USD|peso|fee|amount|cost|days?|hours?|months?|valid|processing)", re.I)


def unavailable_problem() -> SourceProblem:
    return SourceProblem(422, "ocr_unavailable", INSTALL_HINT)


def available() -> bool:
    if not ocr_enabled() or ocr_engine() != "tesseract" or not tesseract_cmd():
        return False
    try:
        import pytesseract
    except ImportError:
        return False
    return Path(tesseract_cmd()).is_file() or bool(__import__("shutil").which(tesseract_cmd()))


def installed_languages() -> list[str]:
    if not available():
        return []
    try:
        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd()
        return [str(item).casefold() for item in pytesseract.get_languages(config="")]
    except Exception:
        return []


def language_string() -> str:
    installed = installed_languages()
    requested = [item.strip().casefold() for item in ocr_langs().replace("+", " ").split() if item.strip()]
    usable = [item for item in requested if item in installed]
    if usable:
        return "+".join(usable)
    if "eng" in installed:
        return "eng"
    return ""


def _deskew(image: Image.Image) -> Image.Image:
    best = (0.0, image)
    for angle in (-2, -1, 0, 1, 2):
        rotated = image.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=255)
        if rotated.height:
            pixels = list(rotated.getdata())
            projection = [
                sum(1 for pixel in pixels[index:index + rotated.width] if pixel < 160)
                for index in range(0, len(pixels), rotated.width)
            ]
        score = sum((projection[index] - projection[index - 1]) ** 2 for index in range(1, len(projection)))
        if score > best[0]:
            best = (score, rotated if angle else image)
    return best[1]


def preprocess(data: bytes) -> Image.Image:
    try:
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source)
            image = image.convert("L")
    except Exception:
        raise SourceProblem(422, "corrupt_file", "This image could not be read.")
    image = ImageOps.autocontrast(image)
    target_width, target_height = 1275, 1650
    scale = max(target_width / max(1, image.width), target_height / max(1, image.height))
    if 1 < scale <= 4:
        image = image.resize((int(image.width * scale), int(image.height * scale)), Image.LANCZOS)
    image = image.filter(ImageFilter.MedianFilter(size=3))
    return _deskew(image)


CELL_SPLIT = re.compile(r"\s{2,}")


def _line_data(data: dict) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for index, value in enumerate(data.get("text") or []):
        text = clean_text(value)
        if not text:
            continue
        try:
            confidence = float(data["conf"][index])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if confidence < 0:
            continue
        key = (data["block_num"][index], data["par_num"][index], data["line_num"][index])
        groups.setdefault(key, []).append({
            "text": text, "left": int(data["left"][index]), "top": int(data["top"][index]),
            "width": int(data["width"][index]), "height": int(data["height"][index]),
            "confidence": confidence,
        })
    lines: list[dict] = []
    for words in groups.values():
        words.sort(key=lambda w: w["left"])
        parts = [words[0]["text"]]
        for prev, word in zip(words, words[1:]):
            gap = word["left"] - (prev["left"] + prev["width"])
            parts.append(("  " if gap > 2 * max(prev["height"], 1) else " ") + word["text"])
        lines.append({
            "text": "".join(parts),
            "left": min(w["left"] for w in words),
            "top": min(w["top"] for w in words),
            "width": max(w["left"] + w["width"] for w in words) - min(w["left"] for w in words),
            "height": max(w["top"] + w["height"] for w in words) - min(w["top"] for w in words),
            "confidence": statistics.mean(w["confidence"] for w in words),
        })
    return sorted(lines, key=lambda item: (item["top"], item["left"]))
    lines: dict[int, dict] = {}
    words = data.get("text") or []
    lefts = data.get("left") or []
    tops = data.get("top") or []
    widths = data.get("width") or []
    heights = data.get("height") or []
    confidences = data.get("conf") or []
    levels = data.get("level") or []
    for index, value in enumerate(words):
        text = clean_text(value)
        if not text:
            continue
        level = int(levels[index]) if index < len(levels) else 5
        if level != 5:
            continue
        line_index = len(lines)
        try:
            confidence = float(confidences[index])
        except (TypeError, ValueError):
            confidence = 0.0
        if confidence < 0:
            continue
        lines[line_index] = {
            "text": text,
            "left": int(lefts[index]) if index < len(lefts) else 0,
            "top": int(tops[index]) if index < len(tops) else 0,
            "width": int(widths[index]) if index < len(widths) else 0,
            "height": int(heights[index]) if index < len(heights) else 0,
            "confidence": confidence,
        }
    return [item for _, item in sorted(lines.items(), key=lambda pair: (pair[1]["top"], pair[1]["left"]))]


def _looks_like_table(lines: list[dict]) -> bool:
    if len(lines) < 3:
        return False
    counts = []
    for line in lines:
        cells = [c for c in CELL_SPLIT.split(line["text"].strip()) if c]
        if len(cells) < 2:
            return False
        counts.append(len(cells))
    return len(set(counts)) == 1
    if len(lines) < 3:
        return False
    positions: list[list[int]] = []
    for line in lines:
        tokens = [token for token in clean_text(line["text"]).split() if token]
        if len(tokens) < 2:
            return False
        positions.append([line["left"] + index * max(8, line["width"] // max(1, len(tokens))) for index in range(len(tokens))])
    widths = {len(row) for row in positions}
    return len(widths) <= 2


def _table_block(lines: list[dict], page: int) -> dict:
    rows: list[list[str]] = []
    for line in lines:
        text = clean_text(line["text"])
        parts = re.split(r"\s{2,}|(?<=[a-z0-9])\s+(?=[₱$€£]?\d)", text)
        rows.append([clean_text(part) for part in parts if clean_text(part)])
    bbox = [
        min(int(line["left"]) for line in lines),
        min(int(line["top"]) for line in lines),
        max(int(line["left"]) + int(line["width"]) for line in lines),
        max(int(line["top"]) + int(line["height"]) for line in lines),
    ]
    confidence_values = [float(line["confidence"]) for line in lines if float(line["confidence"]) > 0]
    confidence = round(statistics.mean(confidence_values), 1) if confidence_values else None
    source = {"bbox": bbox, "extractor": "tesseract", "ocr": True, "confidence": confidence}
    if len(rows) < 2:
        return {"type": "paragraph", "page": page, "text": " ".join(clean_text(line["text"]) for line in lines), "source": source}
    return {"type": "table", "page": page, "header": rows[0], "rows": rows[1:], "source": source}


def lines_to_blocks(lines: list[dict], page: int) -> list[dict]:
    blocks: list[dict] = []
    heights = [int(line["height"]) for line in lines if line["height"] > 0]
    median_height = statistics.median(heights) if heights else 10
    paragraphs: list[dict] = []
    index = 0
    while index < len(lines):
        group: list[dict] = []
        while index < len(lines):
            if group:
                previous = group[-1]
                gap = int(lines[index]["top"]) - (int(previous["top"]) + int(previous["height"]))
                if gap >= 18:
                    break
            group.append(lines[index])
            index += 1
        if not group:
            index += 1
            continue
        if _looks_like_table(group):
            blocks.append(_table_block(group, page))
            continue
        text = " ".join(clean_text(line["text"]) for line in group)
        average_height = sum(int(line["height"]) for line in group) / len(group)
        bbox = [
            min(int(line["left"]) for line in group),
            min(int(line["top"]) for line in group),
            max(int(line["left"]) + int(line["width"]) for line in group),
            max(int(line["top"]) + int(line["height"]) for line in group),
        ]
        confidence_values = [float(line["confidence"]) for line in group if float(line["confidence"]) > 0]
        confidence = round(statistics.mean(confidence_values), 1) if confidence_values else None
        source = {"bbox": bbox, "extractor": "tesseract", "ocr": True, "confidence": confidence}
        if LIST_PATTERN.match(text):
            blocks.append({"type": "list_item", "page": page, "text": text, "source": source})
        elif (average_height > median_height * 1.25 and len(text) <= 100) or (len(text) <= 80 and text.isupper()):
            blocks.append({"type": "heading", "page": page, "text": text, "source": source})
        else:
            blocks.append({"type": "paragraph", "page": page, "text": text, "source": source})
        


def number_warnings(text: str) -> list[dict]:
    values = [clean_text(item.group(0)) for item in CURRENCY_PATTERN.finditer(text)]
    values.extend(clean_text(item.group(0)) for item in DURATION_PATTERN.finditer(text))
    suspicious: list[str] = []
    for match in MIXED_TOKEN_PATTERN.finditer(text):
        token = clean_text(match.group(0))
        start = max(0, match.start() - 40)
        context = text[start:match.end() + 40]
        if NUMBER_CONTEXT.search(context) and not CURRENCY_PATTERN.fullmatch(token):
            if token.casefold() not in {value.casefold() for value in suspicious}:
                suspicious.append(token)
    if not values and not suspicious:
        return []
    parts = []
    if values:
        parts.append("Found: " + ", ".join(dict.fromkeys(values)))
    if suspicious:
        parts.append("Check these tokens: " + ", ".join(suspicious))
    return [warning("ocr_number_check", "Check these numbers against the original. " + " ".join(parts))]


def recognize_page(data: bytes, page: int) -> dict:
    if not available():
        raise unavailable_problem()
    try:
        import pytesseract
    except ImportError:
        raise unavailable_problem()
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd()
    image = preprocess(data)
    language = language_string()
    if not language:
        raise unavailable_problem()
    try:
        raw = pytesseract.image_to_data(
            image,
            lang=language,
            config="--psm 3",
            output_type=pytesseract.Output.DICT,
            timeout=ocr_timeout_seconds(),
        )
    except Exception:
        raise SourceProblem(422, "ocr_failed", "The text could not be read from this page. Try a clearer image.")
    lines = _line_data(raw)
    primary_lines = lines
    secondary_lines = None
    try:
        alternate = pytesseract.image_to_data(
            image,
            lang=language,
            config="--psm 6",
            output_type=pytesseract.Output.DICT,
            timeout=ocr_timeout_seconds(),
        )
        alternate_lines = _line_data(alternate)
        if len(lines) <= 12 and len(alternate_lines) > len(lines):
            lines = alternate_lines
            secondary_lines = primary_lines
        else:
            secondary_lines = alternate_lines
    except Exception:
        secondary_lines = None
    confidences = [line["confidence"] for line in lines if line["confidence"] > 0]
    confidence = round(statistics.mean(confidences), 1) if confidences else 0.0
    blocks = lines_to_blocks(lines, page)
    text = " ".join(str(block.get("text") or "") for block in blocks if block.get("text"))
    secondary_text = (
        " ".join(str(line.get("text") or "") for line in secondary_lines if line.get("text"))
        if secondary_lines is not None else ""
    )
    warnings: list[dict] = []
    low_confidence = False
    if confidence < ocr_min_confidence():
        low_confidence = True
        warnings.append(
            warning(
                "ocr_low_confidence",
                f"Page {page} was read with low confidence. Check it against the original.",
                page=page,
            )
        )
    warnings.extend(number_warnings(text))
    return {
        "blocks": blocks,
        "page": page,
        "confidence": confidence,
        "low_confidence": low_confidence,
        "warnings": warnings,
        "secondary_text": secondary_text,
    }


def recognize_pages(
    pages: list[bytes],
    *,
    progress=None,
    cancelled=None,
) -> dict:
    if not available():
        raise unavailable_problem()
    total = min(len(pages), ocr_max_pages())
    blocks: list[dict] = []
    warnings: list[dict] = []
    if len(pages) > total:
        warnings.append(
            warning(
                "ocr_page_limit",
                f"Only the first {total} pages were read. Split longer documents before uploading them.",
            )
        )
    confidences: list[float] = []
    low_confidence_pages: list[int] = []
    secondary_parts: list[str] = []
    secondary_pages: dict[int, str] = {}
    for index, data in enumerate(pages[:total], start=1):
        if cancelled is not None and cancelled():
            raise SourceProblem(409, "cancelled", "Extraction was cancelled.")
        page = recognize_page(data, index)
        blocks.extend(page["blocks"])
        warnings.extend(page["warnings"])
        confidences.append(page["confidence"])
        if page.get("secondary_text"):
            secondary_text = str(page["secondary_text"])
            secondary_parts.append(secondary_text)
            secondary_pages[index] = secondary_text
        if page["low_confidence"]:
            low_confidence_pages.append(index)
        if progress is not None:
            progress(index, total)
    return {
        "blocks": blocks,
        "page_count": len(pages[:total]),
        "warnings": warnings,
        "ocr_used": True,
        "ocr_confidence": round(statistics.mean(confidences), 1) if confidences else 0.0,
        "ocr_engine": ocr_engine(),
        "low_confidence_pages": low_confidence_pages,
        "secondary_text": " ".join(secondary_parts),
        "secondary_pages": secondary_pages,
    }
