import json
import re

import fitz

from app.admin.sources.config import max_pdf_pages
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


def _page_blocks(page: fitz.Page, page_number: int) -> list[dict]:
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
            lines.append({"text": text, "size": size})

    blocks: list[dict] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        text = line["text"]
        if "|" in text:
            end = index
            while end < len(lines) and "|" in lines[end]["text"]:
                end += 1
            table = _table_block(lines[index:end], page_number)
            if table:
                blocks.append(table)
                index = end
                continue
        if line["size"] >= 13 or (len(text) <= 100 and text.isupper()):
            blocks.append({"type": "heading", "page": page_number, "text": text})
        elif LIST_PATTERN.match(text):
            blocks.append({"type": "list_item", "page": page_number, "text": text})
        else:
            blocks.append({"type": "paragraph", "page": page_number, "text": text})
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


def extract_pdf(data: bytes) -> dict:
    if not data:
        raise SourceProblem(422, "empty_file", "The selected file is empty.")
    if not data.startswith(b"%PDF-"):
        raise SourceProblem(422, "not_pdf", "Please choose a PDF file.")

    try:
        document = fitz.open(stream=data, filetype="pdf")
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
        for page_number in range(1, page_count + 1):
            page = document.load_page(page_number - 1)
            for link in page.get_links() or []:
                kind = int(link.get("kind") or 0)
                uri = str(link.get("uri") or "").casefold()
                named = str(link.get("nameddest") or "").casefold()
                if (
                    kind == fitz.LINK_LAUNCH
                    or uri.startswith(("javascript:", "file:", "data:"))
                    or named.startswith(("javascript:", "file:", "data:"))
                ):
                    raise SourceProblem(422, "unsafe_pdf", "This PDF contains unsafe links and cannot be registered.")
            page_blocks = _page_blocks(page, page_number)
            page_text = _all_text(page_blocks)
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
        if char_count < 200:
            raise SourceProblem(422, "no_selectable_text", NO_TEXT_MESSAGE)
        if len(json.dumps(blocks, ensure_ascii=False).encode("utf-8")) > MAX_SERIALIZED_BYTES:
            raise SourceProblem(422, "too_much_text", "This PDF contains too much text.")

        heading = next(
            (str(block.get("text") or "") for block in blocks if block.get("type") == "heading"),
            "",
        )
        return {
            "blocks": blocks,
            "page_count": page_count,
            "char_count": char_count,
            "warnings": warnings,
            "truncated": False,
            "title": _clean(heading)[:200],
            "is_sample": "prototype sample" in text.casefold(),
        }
    finally:
        document.close()
