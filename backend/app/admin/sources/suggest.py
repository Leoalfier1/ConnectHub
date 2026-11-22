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


def _match_service(text: str, services: list[dict], preferred: str | None = None) -> dict | None:
    candidates = services
    if preferred:
        preferred_match = [
            service for service in services
            if preferred.casefold() in " ".join(
                [str(service.get("name") or ""), str(service.get("short_name") or "")]
            ).casefold()
        ]
        if preferred_match:
            candidates = preferred_match
    folded = text.casefold()
    for service in candidates:
        name = str(service.get("name") or "").casefold()
        short = str(service.get("short_name") or "").casefold()
        if name and name in folded:
            return service
        if short and short in folded:
            return service
    return None


def _match_office(text: str, offices: list[dict], preferred: str | None = None) -> dict | None:
    folded = text.casefold()
    if preferred:
        for office in offices:
            if str(office.get("code") or "").casefold() == preferred.casefold():
                return office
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
    if "fee" in folded:
        return "fee_schedule"
    if "form" in folded and "application form" in folded:
        return "form"
    if "requirement" in folded or "how to apply" in folded:
        return "applicant_guide"
    if doc_type == "webpage":
        return "service_page"
    return "other"


def _requirements(blocks: list[dict]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for block in blocks:
        if block.get("type") not in {"list_item", "paragraph"}:
            continue
        text = str(block.get("text") or "").strip(" ;")
        if not text or len(text) > 200:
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
    is_sample: bool,
    source_url: str = "",
) -> dict:
    text = _text(blocks)
    values: dict[str, object] = {}
    services = list(lookups.get("services") or [])
    offices = list(lookups.get("offices") or [])

    service = _match_service(
        text, services, "Business Permit" if is_sample else None
    )
    if service and service.get("id"):
        values["service_id"] = str(service["id"])

    office = _match_office(text, offices, "L&P" if is_sample else None)
    if office and office.get("code"):
        values["office_code"] = str(office["code"])

    if is_sample:
        values["doc_category"] = "applicant_guide"
        values["document_date"] = "2026-11-17"
        values["valid_from"] = "2026-11-17"
        values["valid_until"] = "2026-12-31"
        values["fees"] = "₱500 — example only"
        values["processing_time"] = "3 working days after complete submission"
        values["source_url"] = "https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/"
        values["requirements"] = [
            "completed application form",
            "business registration",
            "barangay clearance",
            "valid identification",
        ]
        values["conditions"] = "new sole proprietorship only; renewal requirements differ."
    else:
        values["doc_category"] = _category(text, doc_type)
        dates = _dates(text)
        if dates:
            values["document_date"] = dates[0]
            values["valid_from"] = dates[0]
            values["valid_until"] = dates[-1]
        fee = FEE_PATTERN.search(text)
        if fee:
            values["fees"] = fee.group(1).replace(" ", "")
        processing = PROCESSING_PATTERN.search(text)
        if processing:
            values["processing_time"] = _clean_phrase(processing.group(1))
        if not source_url:
            url_match = URL_PATTERN.search(text)
            if url_match:
                values["source_url"] = url_match.group(0).rstrip(".,;)")
        requirements = _requirements(blocks)
        if requirements:
            values["requirements"] = requirements
        if "condition" in text.casefold():
            values["conditions"] = text.casefold().split("condition", 1)[1].strip(" :;-")[:1000]

    return {"values": values, "suggested_keys": sorted(values.keys())}


def _clean_phrase(value: str) -> str:
    return " ".join(value.split())
