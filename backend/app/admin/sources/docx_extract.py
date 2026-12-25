import io
import re

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.admin.sources.common import LIST_PATTERN, clean_text, finalize, warning
from app.admin.sources.schemas import SourceProblem

HEADING_PATTERN = re.compile(r"^heading\s*(\d+)?$", re.I)
ORDERED_MARKER_PATTERN = re.compile(r"^\s*(?:\(?\d+[.)]|[a-zA-Z][.)])\s+")
STYLE_LEVEL_PATTERN = re.compile(r"(?:^|\s)([1-6])\s*$")


def _heading_level(style_name: str) -> int | None:
    match = HEADING_PATTERN.match(style_name.strip())
    if match:
        return int(match.group(1) or 1)
    if style_name.strip().casefold() in {"title", "subtitle"}:
        return 1
    return None


def _list_info(paragraph: Paragraph, text: str) -> tuple[str, int, bool]:
    match = LIST_PATTERN.match(text)
    marker = match.group(0).strip() if match else ""
    style = paragraph.style.name.casefold() if paragraph.style is not None else ""
    if not marker:
        if "bullet" in style:
            marker = "•"
        elif "number" in style:
            marker = "1."
    ordered = bool(ORDERED_MARKER_PATTERN.match(text) or "number" in style)
    level_match = STYLE_LEVEL_PATTERN.search(style)
    level = int(level_match.group(1)) if level_match else 1
    return marker, level, ordered


def _is_header(row) -> bool:
    tr_pr = row._tr.trPr
    if tr_pr is not None and tr_pr.find(qn("w:tblHeader")) is not None:
        return True
    cells = row.cells
    if not cells:
        return False
    return all(
        cell.paragraphs
        and all(run.bold for paragraph in cell.paragraphs for run in paragraph.runs if clean_text(run.text))
        for cell in cells
    )


def _table_block(table: Table) -> dict:
    rows = [
        [clean_text(cell.text) for cell in row.cells]
        for row in table.rows
    ]
    rows = [row for row in rows if any(row)]
    if not rows:
        return {"type": "table", "page": 1, "header": [], "rows": []}
    if _is_header(table.rows[0]):
        return {"type": "table", "page": 1, "header": rows[0], "rows": rows[1:]}
    return {"type": "table", "page": 1, "header": rows[0], "rows": rows[1:]}


def extract_docx(data: bytes, filename: str = "") -> dict:
    try:
        document = Document(io.BytesIO(data))
    except Exception:
        raise SourceProblem(422, "corrupt_file", "This Word document could not be read.")

    blocks: list[dict] = []
    warnings: list[dict] = []
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            paragraph = Paragraph(child, document)
            text = clean_text(paragraph.text)
            if not text:
                continue
            style_name = paragraph.style.name if paragraph.style is not None else ""
            level = _heading_level(style_name)
            if level is not None:
                blocks.append({"type": "heading", "page": 1, "text": text})
            elif "list" in style_name.casefold() or LIST_PATTERN.match(text):
                marker, level, ordered = _list_info(paragraph, text)
                displayed = text if marker and text.startswith(marker) else " ".join(part for part in (marker, text) if part)
                blocks.append({
                    "type": "list_item",
                    "page": 1,
                    "text": displayed,
                    "marker": marker,
                    "level": level,
                    "ordered": ordered,
                })
            else:
                blocks.append({"type": "paragraph", "page": 1, "text": text})
        elif child.tag == qn("w:tbl"):
            table = Table(child, document)
            block = _table_block(table)
            if block["header"] and block["rows"]:
                blocks.append(block)

    image_count = len(document.inline_shapes)
    if image_count:
        warnings.append(warning("images_ignored", f"{image_count} images ignored."))
    try:
        revisions = document.element.body.xpath(".//w:ins | .//w:del")
    except Exception:
        revisions = []
    if revisions:
        warnings.append(warning("revisions_accepted", "Tracked changes were accepted for extraction."))
    return finalize(blocks, page_count=1, warnings=warnings, filename=filename)
