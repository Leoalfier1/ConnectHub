import re
from datetime import date

MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}
RANGE_PATTERN = re.compile(
    r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s*[–—-]\s*(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2})\b"
)
SINGLE_PATTERN = re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})[,\s]+(20\d{2})\b")
ISO_PATTERN = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
FEE_PATTERN = re.compile(r"(₱\s?[\d,]+(?:\.\d{2})?)")
PROCESSING_PATTERN = re.compile(r"\b(\d+\s+(?:working\s+)?(?:calendar\s+)?days?)\b", re.I)
URL_PATTERN = re.compile(r"https://[^\s<>\"']+")


def _text(blocks: list[dict]) -> str:
    parts: list[str] = []
    for block in blocks:
        if block.get("type") == "table":
            parts.extend(str(cell) for cell in block.get("header") or [])
            for row in block.get("rows") or []:
                parts.extend(str(cell) for cell in row)
        elif block.get("text"):
            parts.append(str(block["text"]))
    return " ".join(parts)


def _iso(day: int, month: int, year: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _dates(text: str) -> list[str]:
    found: list[str] = []
    for match in RANGE_PATTERN.finditer(text):
        first = _iso(int(match.group(1)), MONTHS.get(match.group(2).casefold(), 0), int(match.group(5)))
        second = _iso(int(match.group(3)), MONTHS.get(match.group(4).casefold(), 0), int(match.group(5)))
        for value in (first, second):
            if value and value not in found:
                found.append(value)
    for match in SINGLE_PATTERN.finditer(text):
        value = _iso(int(match.group(1)), MONTHS.get(match.group(2).casefold(), 0), int(match.group(3)))
        if value and value not in found:
            found.append(value)
    for match in ISO_PATTERN.finditer(text):
        value = _iso(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        if value and value not in found:
            found.append(value)
    return found


def _match_service(text: str, services: list[dict]) -> dict | None:
    folded = text.casefold()
    for service in services:
        name = str(service.get("name") or "").casefold()
        short = str(service.get("short_name") or "").casefold()
        if name and name in folded:
            return service
        if short and short in folded:
            return service
    return None


def _match_office(text: str, offices: list[dict]) -> dict | None:
    folded = text.casefold()
    for office in offices:
        name = str(office.get("name") or "").casefold()
        code = str(office.get("code") or "").casefold()
        if name and name in folded:
            return office
        if code and code in folded:
            return office
    return None


def _category(text: str, doc_type: str) -> str:
    folded = text.casefold()
    if "applicant guide" in folded or "how to apply" in folded:
        return "applicant_guide"
    if "application form" in folded and "form" in folded:
        return "form"
    if "fee" in folded:
        return "fee_schedule"
    if "requirement" in folded:
        return "applicant_guide"
    if doc_type == "webpage":
        return "service_page"
    return "other"


def _table_value(blocks: list[dict], label: str) -> str | None:
    for block in blocks:
        if block.get("type") != "table":
            continue
        for row in block.get("rows") or []:
            cells = [str(cell).strip() for cell in row]
            for index, cell in enumerate(cells[:-1]):
                if label in cell.casefold() and cells[index + 1]:
                    return cells[index + 1][:200]
    return None


def _conditions(text: str) -> str | None:
    match = re.split(r"\bconditions?\s*[:\-]?\s*", text, maxsplit=1, flags=re.I)
    if len(match) == 2 and match[1].strip(" :;-"):
        return match[1].strip(" :;-")[:1000]
    return None


def _requirements(blocks: list[dict]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for block in blocks:
        if block.get("type") not in {"list_item", "paragraph"}:
            continue
        text = str(block.get("text") or "").strip(" ;")
        if not text or len(text) > 200:
            continue
        if block.get("type") == "paragraph" and "requirement" not in text.casefold():
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        values.append(text)
        if len(values) == 30:
            break
    return values


def suggest_metadata(
    blocks: list[dict],
    lookups: dict,
    doc_type: str,
    source_url: str = "",
) -> dict:
    text = _text(blocks)
    values: dict[str, object] = {}
    services = list(lookups.get("services") or [])
    offices = list(lookups.get("offices") or [])

    service = _match_service(text, services)
    if service and service.get("id"):
        values["service_id"] = str(service["id"])

    office = _match_office(text, offices)
    if office and office.get("code"):
        values["office_code"] = str(office["code"])

    values["doc_category"] = _category(text, doc_type)
    dates = _dates(text)
    if dates:
        values["document_date"] = dates[0]
        values["valid_from"] = dates[0]
        values["valid_until"] = dates[-1]
    fee = _table_value(blocks, "fee") or FEE_PATTERN.search(text)
    if fee:
        values["fees"] = fee if isinstance(fee, str) else fee.group(1).replace(" ", "")
    processing = _table_value(blocks, "processing time")
    if not processing:
        match = PROCESSING_PATTERN.search(text)
        processing = _clean_phrase(match.group(1)) if match else None
    if processing:
        values["processing_time"] = processing
    if not source_url:
        url_match = URL_PATTERN.search(text)
        if url_match:
            values["source_url"] = url_match.group(0).rstrip(".,;)")
    requirements = _requirements(blocks)
    if requirements:
        values["requirements"] = requirements
    conditions = _conditions(text)
    if conditions:
        values["conditions"] = conditions

    return {"values": values, "suggested_keys": sorted(values.keys())}


def _clean_phrase(value: str) -> str:
    return " ".join(value.split())
