import json
import re

import pymupdf

from app.admin.sources import ocr, quality
from app.admin.sources.config import max_pdf_pages, ocr_max_pages
from app.admin.sources.schemas import SourceProblem

NO_TEXT_MESSAGE = "This PDF has no selectable text."
LIST_PATTERN = re.compile(r"^\s*(?:[-•*]|\(?\d+[.)]|[a-zA-Z][.)])\s+")
MAX_SERIALIZED_BYTES = 2 * 1024 * 1024


def _clean(text: object) -> str:
    raw = str(text or "")
    raw = raw.replace("\u00a0", " ").replace("\r", " ").replace("\n", " ")
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw).strip()


def _table_block(lines: list[dict], page: int) -> dict | None:
    pipe_lines = [line for line in lines if "|" in line["text"]]
    if len(pipe_lines) < 2:
        return None
    rows = [[_clean(cell) for cell in line["text"].split("|")] for line in pipe_lines]
    header = [cell for cell in rows[0] if cell]
    body = [row for row in rows[1:] if any(cell for cell in row)]
    if not header or not body:
        return None
    return {
        "type": "table",
        "page": page,
        "header": header,
        "rows": body,
    }


def _page_blocks(page: pymupdf.Page, page_number: int) -> list[dict]:
    lines: list[dict] = []
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            text = _clean(" ".join(str(span.get("text") or "") for span in spans))
            if not text:
                continue
            size = max((float(span.get("size") or 0) for span in spans), default=0)
            bbox = [float(value) for value in (line.get("bbox") or [0, 0, 0, 0])]
            lines.append({"text": text, "size": size, "bbox": bbox, "page": page_number})

    lines = quality.reading_order(lines)
    blocks: list[dict] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        text = line["text"]
        source = {"bbox": line.get("bbox") or [0, 0, 0, 0], "extractor": "pymupdf", "ocr": False, "confidence": None}
        if "|" in text:
            end = index
            while end < len(lines) and "|" in lines[end]["text"]:
                end += 1
            table = _table_block(lines[index:end], page_number)
            if table:
                table["source"] = source
                blocks.append(table)
                index = end
                continue
        if text.casefold().startswith("footnote") or re.match(r"^\d+\s*\)", text):
            block_type = "footnote"
        elif re.match(r"^(?:table|figure)\s+\d+\s*[:.]", text, re.IGNORECASE):
            block_type = "caption"
        elif line["size"] >= 13 or (len(text) <= 100 and text.isupper()):
            block_type = "heading"
        elif LIST_PATTERN.match(text):
            block_type = "list_item"
        else:
            block_type = "paragraph"
        block = {"type": block_type, "page": page_number, "text": text, "source": source}
        if block_type == "heading":
            block["level"] = 1 if line["size"] >= 18 else 2
        blocks.append(block)
        index += 1
    return blocks


def _all_text(blocks: list[dict]) -> str:
    parts: list[str] = []
    for block in blocks:
        if block["type"] == "table":
            parts.extend(block.get("header") or [])
            for row in block.get("rows") or []:
                parts.extend(row)
        elif block.get("text"):
            parts.append(str(block["text"]))
    return " ".join(parts)


def _render_page(page: pymupdf.Page) -> bytes:
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False)
    return pixmap.tobytes("png")


def _secondary_pages(data: bytes, ocr_pages: dict[int, str]) -> dict[int, str]:
    return quality.merge_reader_pages(quality.pdfplumber_pages(data), ocr_pages)


def extract_pdf(data: bytes) -> dict:
    if not data:
        raise SourceProblem(422, "empty_file", "The selected file is empty.")
    if not data.startswith(b"%PDF-"):
        raise SourceProblem(422, "not_pdf", "Please choose a PDF file.")

    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise SourceProblem(422, "corrupt_pdf", "This PDF could not be read.")

    try:
        if document.needs_pass:
            raise SourceProblem(422, "encrypted_pdf", "Encrypted PDFs cannot be registered.")
        page_count = int(document.page_count)
        if page_count < 1:
            raise SourceProblem(422, "corrupt_pdf", "This PDF could not be read.")
        if page_count > max_pdf_pages():
            raise SourceProblem(422, "too_many_pages", "This PDF has too many pages.")

        try:
            if int(document.embfile_count()) > 0:
                raise SourceProblem(422, "unsafe_pdf", "This PDF contains embedded files and cannot be registered.")
        except SourceProblem:
            raise
        except Exception:
            pass

        blocks: list[dict] = []
        warnings: list[dict] = []
        ocr_pages: list[int] = []
        ocr_secondary_pages: dict[int, str] = {}
        low_confidence_pages: list[int] = []
        confidences: list[float] = []
        for page_number in range(1, page_count + 1):
            page = document.load_page(page_number - 1)
            for link in page.get_links() or []:
                kind = int(link.get("kind") or 0)
                uri = str(link.get("uri") or "").casefold()
                named = str(link.get("nameddest") or "").casefold()
                if (
                    kind == pymupdf.LINK_LAUNCH
                    or uri.startswith(("javascript:", "file:", "data:"))
                    or named.startswith(("javascript:", "file:", "data:"))
                ):
                    raise SourceProblem(422, "unsafe_pdf", "This PDF contains unsafe links and cannot be registered.")
            page_blocks = _page_blocks(page, page_number)
            page_text = _all_text(page_blocks)
            if len(page_text.strip()) < 20 and page.get_images(full=True):
                result = ocr.recognize_page(_render_page(page), page_number)
                blocks.extend(result["blocks"])
                warnings.extend(result["warnings"])
                confidences.append(result["confidence"])
                if result["low_confidence"]:
                    low_confidence_pages.append(page_number)
                ocr_pages.append(page_number)
                if result.get("secondary_text"):
                    ocr_secondary_pages[page_number] = str(result["secondary_text"])
                continue
            if len(page_text.strip()) < 50:
                warnings.append(
                    {
                        "code": "low_text_page",
                        "page": page_number,
                        "message": f"Page {page_number} has little readable text.",
                    }
                )
            blocks.extend(page_blocks)

        text = _all_text(blocks)
        char_count = len(text)
        if char_count < 200 and ocr.available():
            images = [
                _render_page(document.load_page(number - 1))
                for number in range(1, min(page_count, ocr_max_pages()) + 1)
            ]
            result = ocr.recognize_pages(images)
            blocks = result["blocks"]
            warnings = [item for item in warnings if item.get("code") != "low_text_page"] + result["warnings"]
            lows = result["low_confidence_pages"]
            low_confidence_pages = sorted(set(lows))
            confidences = [result["ocr_confidence"]]
            ocr_pages = list(range(1, min(page_count, ocr_max_pages()) + 1))
            ocr_secondary_pages = {
                int(page): str(text)
                for page, text in (result.get("secondary_pages") or {}).items()
            }
            if not ocr_secondary_pages and result.get("secondary_text"):
                ocr_secondary_pages = {
                    page: str(result["secondary_text"]) for page in ocr_pages
                }
            text = _all_text(blocks)
            char_count = len(text)
        if char_count < 200:
            raise SourceProblem(422, "no_selectable_text", NO_TEXT_MESSAGE)
        if len(json.dumps(blocks, ensure_ascii=False).encode("utf-8")) > MAX_SERIALIZED_BYTES:
            raise SourceProblem(422, "too_much_text", "This PDF contains too much text.")

        heading = next(
            (str(block.get("text") or "") for block in blocks if block.get("type") == "heading"),
            "",
        )
        result = {
            "blocks": blocks,
            "page_count": page_count,
            "char_count": char_count,
            "warnings": warnings,
            "truncated": False,
            "title": _clean(heading)[:200],
            "is_sample": "prototype sample" in text.casefold(),
        }
        source_page_parts: dict[int, list[str]] = {}
        for block in blocks:
            page = max(1, int(block.get("page") or 1))
            block_text = quality.all_text([block])
            if block_text:
                source_page_parts.setdefault(page, []).append(block_text)
        source_pages = {
            page: " ".join(parts) for page, parts in sorted(source_page_parts.items())
        }
        secondary_pages = _secondary_pages(data, ocr_secondary_pages)
        reader_text = " ".join(secondary_pages[page] for page in sorted(secondary_pages))
        quality.finalize_result(
            result,
            source_format="pdf",
            source_text=text,
            source_pages=source_pages,
            secondary_text=reader_text,
            secondary_pages=secondary_pages,
            ocr=bool(ocr_pages),
            dehyphenate=True,
            extractor="pymupdf+pdfplumber",
        )
        result["char_count"] = len(quality.all_text(result["blocks"]))
        if ocr_pages:
            result.update(
                {
                    "ocr_used": True,
                    "ocr_confidence": round(sum(confidences) / len(confidences), 1) if confidences else 0.0,
                    "ocr_engine": ocr.ocr_engine(),
                    "low_confidence_pages": sorted(set(low_confidence_pages)),
                }
            )
        return result
    finally:
        document.close()
