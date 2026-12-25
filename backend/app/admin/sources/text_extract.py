import io
import re

from bs4 import BeautifulSoup
from striprtf.striprtf import rtf_to_text

from app.admin.sources.common import LIST_PATTERN, clean_text, finalize
from app.admin.sources.schemas import SourceProblem
from app.admin.sources.web_extract import _html_blocks

HEADING_PATTERN = re.compile(r"^\s{0,3}#{1,6}\s+(.+)$")
TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")


def _pipe_table(lines: list[str], page: int) -> dict | None:
    if len(lines) < 2 or not all("|" in line for line in lines):
        return None
    rows = [[clean_text(cell) for cell in line.strip().strip("|").split("|")] for line in lines]
    rows = [row for row in rows if any(row)]
    if len(rows) < 2:
        return None
    return {"type": "table", "page": page, "header": rows[0], "rows": rows[1:]}


def _plain_blocks(text: str, markdown: bool = False) -> list[dict]:
    blocks: list[dict] = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    paragraph: list[str] = []
    table: list[str] = []

    def flush_paragraph() -> None:
        content = clean_text(" ".join(paragraph))
        if content:
            blocks.append({"type": "paragraph", "page": 1, "text": content})
        paragraph.clear()

    def flush_table() -> None:
        if table:
            block = _pipe_table(table, 1)
            if block:
                blocks.append(block)
            else:
                paragraph.extend(table)
            table.clear()

    for line in lines:
        cleaned = clean_text(line)
        if not cleaned:
            flush_table()
            flush_paragraph()
            continue
        if markdown and "|" in cleaned:
            if TABLE_SEPARATOR.match(cleaned):
                continue
            flush_paragraph()
            table.append(cleaned)
            continue
        flush_table()
        heading_match = HEADING_PATTERN.match(cleaned) if markdown else None
        if heading_match:
            flush_paragraph()
            blocks.append({"type": "heading", "page": 1, "text": clean_text(heading_match.group(1))})
        elif len(cleaned) <= 100 and cleaned.isupper() and any(character.isalpha() for character in cleaned):
            flush_paragraph()
            blocks.append({"type": "heading", "page": 1, "text": cleaned})
        elif LIST_PATTERN.match(cleaned):
            flush_paragraph()
            blocks.append({"type": "list_item", "page": 1, "text": cleaned})
        else:
            paragraph.append(cleaned)
    flush_table()
    flush_paragraph()
    return blocks


def extract_html(data: bytes, filename: str = "") -> dict:
    try:
        html = data.decode("utf-8", errors="replace")
    except Exception:
        raise SourceProblem(422, "corrupt_file", "This HTML file could not be read.")
    blocks, title = _html_blocks(html)
    soup = BeautifulSoup(html, "html.parser")
    page_title = clean_text(soup.title.get_text(" ", strip=True)) if soup.title else title
    return finalize(blocks, page_count=1, title=page_title, filename=filename)


def extract_text(
    data: bytes,
    filename: str = "",
    source_format: str = "txt",
    encoding: str = "utf-8",
) -> dict:
    if source_format == "html":
        return extract_html(data, filename)
    try:
        if source_format == "rtf":
            text = rtf_to_text(data.decode(encoding, errors="replace"))
        else:
            text = data.decode(encoding, errors="replace")
    except Exception:
        raise SourceProblem(422, "corrupt_file", "This text file could not be read.")
    blocks = _plain_blocks(text, markdown=source_format == "md")
    return finalize(blocks, page_count=1, filename=filename)
