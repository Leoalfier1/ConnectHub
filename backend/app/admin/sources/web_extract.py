from bs4 import BeautifulSoup

from app.admin.sources import quality
from app.admin.sources.schemas import SourceProblem
from app.admin.sources.url_guard import fetch_url

NO_TEXT_MESSAGE = "This page has no readable text."


def _clean(value: object) -> str:
    return " ".join(str(value or "").split()).strip()


def _html_blocks(html: str) -> tuple[list[dict], str]:
    soup = BeautifulSoup(html, "html.parser")
    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header"]):
        tag.decompose()

    root = soup.find("main") or soup.body or soup
    blocks: list[dict] = []
    seen_tables: set[int] = set()
    for element in root.find_all(["h1", "h2", "h3", "p", "li", "table"]):
        if element.name == "table":
            identifier = id(element)
            if identifier in seen_tables:
                continue
            seen_tables.add(identifier)
            rows = element.find_all("tr")
            if not rows:
                continue
            header = [_clean(cell.get_text(" ", strip=True)) for cell in rows[0].find_all(["th", "td"])]
            body = [
                [_clean(cell.get_text(" ", strip=True)) for cell in row.find_all(["th", "td"])]
                for row in rows[1:]
            ]
            if any(header) and any(any(cell for cell in row) for row in body):
                blocks.append({"type": "table", "page": 1, "header": header, "rows": body})
            continue

        text = _clean(element.get_text(" ", strip=True))
        if not text:
            continue
        if element.name in {"h1", "h2", "h3"}:
            kind = "heading"
        elif element.name == "li":
            kind = "list_item"
        else:
            kind = "paragraph"
        blocks.append({"type": kind, "page": 1, "text": text[:2000]})
    return blocks, title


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


def inspect_url(url: str) -> dict:
    result = fetch_url(url)
    blocks, page_title = _html_blocks(result["html"])
    return {
        "ok": True,
        "url": result["url"],
        "final_url": result["url"],
        "host": result["host"],
        "page_title": page_title[:200],
        "content_type": result["content_type"],
        "blocks": blocks,
    }


def register_url(url: str) -> dict:
    inspected = inspect_url(url)
    text = _all_text(inspected["blocks"])
    if len(text.strip()) < 20:
        raise SourceProblem(422, "no_selectable_text", NO_TEXT_MESSAGE)
    if not inspected["page_title"]:
        heading = next(
            (str(block.get("text") or "") for block in inspected["blocks"] if block.get("type") == "heading"),
            "",
        )
        inspected["page_title"] = _clean(heading)[:200]
    inspected["char_count"] = len(text)
    quality.finalize_result(
        inspected,
        source_format="html",
        source_text=text,
        secondary_text=text,
        ocr=False,
        extractor="beautifulsoup",
    )
    inspected["char_count"] = len(quality.all_text(inspected["blocks"]))
    return inspected
