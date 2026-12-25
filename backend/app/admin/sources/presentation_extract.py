import io
import re

from pptx import Presentation

from app.admin.sources.common import LIST_PATTERN, clean_text, finalize, warning
from app.admin.sources.schemas import SourceProblem

BULLET_PATTERN = re.compile(r"^\s*(?:[-•*]|\(?\d+[.)]|[a-zA-Z][.)])\s+")


def _table_block(table, page: int) -> dict | None:
    rows = [[clean_text(cell.text) for cell in row.cells] for row in table.rows]
    rows = [row for row in rows if any(row)]
    if len(rows) < 2 or not any(rows[0]) or not any(any(cell for cell in row) for row in rows[1:]):
        return None
    return {"type": "table", "page": page, "header": rows[0], "rows": rows[1:]}


def extract_presentation(data: bytes, filename: str = "") -> dict:
    try:
        presentation = Presentation(io.BytesIO(data))
    except Exception:
        raise SourceProblem(422, "corrupt_file", "This presentation could not be read.")

    blocks: list[dict] = []
    warnings: list[dict] = []
    notes = 0
    for number, slide in enumerate(presentation.slides, start=1):
        title = ""
        if slide.shapes.title is not None:
            title = clean_text(slide.shapes.title.text)
        heading = f"Slide {number}: {title}" if title else f"Slide {number}"
        blocks.append({"type": "heading", "page": number, "text": heading})
        for shape in slide.shapes:
            if shape is slide.shapes.title:
                continue
            if getattr(shape, "has_table", False):
                table = _table_block(shape.table, number)
                if table:
                    blocks.append(table)
                continue
            if not getattr(shape, "has_text_frame", False):
                continue
            for paragraph in shape.text_frame.paragraphs:
                text = clean_text(paragraph.text)
                if not text:
                    continue
                is_list = int(getattr(paragraph, "level", 0) or 0) > 0 or bool(BULLET_PATTERN.match(text))
                if is_list and not BULLET_PATTERN.match(text):
                    text = f"• {text}"
                blocks.append(
                    {
                        "type": "list_item" if is_list else "paragraph",
                        "page": number,
                        "text": text,
                    }
                )
        if slide.has_notes_slide:
            notes_text = clean_text(slide.notes_slide.notes_text_frame.text)
            if notes_text:
                notes += 1
    if notes:
        warnings.append(warning("notes_ignored", f"{notes} speaker notes ignored."))
    return finalize(blocks, page_count=len(presentation.slides), warnings=warnings, filename=filename)
