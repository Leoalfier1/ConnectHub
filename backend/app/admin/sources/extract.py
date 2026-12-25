import io
import re
import zipfile
from xml.etree import ElementTree

from app.admin.sources import (
    docx_extract,
    image_extract,
    quality,
    legacy_extract,
    pdf_extract,
    presentation_extract,
    spreadsheet_extract,
    text_extract,
)
from app.admin.sources.common import unsupported_type

LEGACY_FORMATS = {"doc", "xls", "ppt", "odt", "ods", "odp", "rtf"}
SPREADSHEET_FORMATS = {"xlsx", "csv"}
PRESENTATION_FORMATS = {"pptx"}
TEXT_FORMATS = {"txt", "md", "html"}
IMAGE_FORMATS = {"jpg", "png", "webp", "tiff", "bmp", "gif"}
FORMAT_TIMEOUTS = {
    "pdf": 120,
    "docx": 60,
    "xlsx": 60,
    "csv": 30,
    "pptx": 60,
    "txt": 30,
    "md": 30,
    "html": 30,
    "image": 180,
    "legacy": 90,
}


def timeout_for(source_format: str) -> float:
    if source_format in IMAGE_FORMATS:
        return FORMAT_TIMEOUTS["image"]
    if source_format in LEGACY_FORMATS:
        return FORMAT_TIMEOUTS["legacy"]
    return FORMAT_TIMEOUTS.get(source_format, 60)


def _decode(data: bytes, encoding: str) -> str:
    try:
        return data.decode(encoding or "utf-8", errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


def _xml_text(payload: bytes) -> str:
    try:
        root = ElementTree.fromstring(payload)
    except ElementTree.ParseError:
        return ""
    return " ".join(part.strip() for part in root.itertext() if part and part.strip())


def _office_text(data: bytes, source_format: str) -> str:
    if source_format not in {"docx", "xlsx", "pptx", "odt", "ods", "odp"}:
        return ""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            if source_format == "docx":
                targets = [name for name in names if name == "word/document.xml"]
            elif source_format == "xlsx":
                targets = [name for name in names if name.endswith("sharedStrings.xml") or "/worksheets/sheet" in name]
            elif source_format == "pptx":
                targets = [name for name in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)]
            else:
                targets = [name for name in names if name == "content.xml"]
            return " ".join(_xml_text(archive.read(name)) for name in sorted(targets))
    except (zipfile.BadZipFile, KeyError, OSError):
        return ""


def second_reader_text(data: bytes, source_format: str, encoding: str = "utf-8") -> str:
    if source_format in {"pdf", "image"} or source_format in IMAGE_FORMATS:
        return ""
    office = _office_text(data, source_format)
    if office:
        return office
    raw = _decode(data, encoding)
    if source_format == "html":
        raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
        raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return " ".join(raw.split())


def extract_source(
    data: bytes,
    detection: dict,
    filename: str = "",
    pages: list[bytes] | None = None,
) -> dict:
    source_format = detection["format"]
    if source_format == "pdf":
        result = pdf_extract.extract_pdf(data)
    elif source_format == "docx":
        result = docx_extract.extract_docx(data, filename)
    elif source_format in LEGACY_FORMATS:
        result = legacy_extract.extract_legacy(data, source_format, filename)
    elif source_format in SPREADSHEET_FORMATS:
        result = spreadsheet_extract.extract_spreadsheet(
            data,
            filename,
            source_format,
            str(detection.get("encoding") or "utf-8"),
        )
    elif source_format in PRESENTATION_FORMATS:
        result = presentation_extract.extract_presentation(data, filename)
    elif source_format in TEXT_FORMATS:
        result = text_extract.extract_text(
            data,
            filename,
            source_format,
            str(detection.get("encoding") or "utf-8"),
        )
    elif source_format in IMAGE_FORMATS:
        result = (
            image_extract.extract_images(pages, filename)
            if pages
            else image_extract.extract_image(data, filename)
        )
    else:
        raise unsupported_type(source_format, "unsupported_extraction_format")
    result.setdefault("method", detection.get("method"))
    result.setdefault("ocr_used", False)
    result.setdefault("ocr_confidence", None)
    result.setdefault("ocr_engine", None)
    result.setdefault("low_confidence_pages", [])
    result["source_format"] = source_format
    if source_format not in {"pdf", "image"} and source_format not in IMAGE_FORMATS:
        secondary = second_reader_text(data, source_format, str(detection.get("encoding") or "utf-8"))
        extracted = quality.all_text(result.get("blocks") or [])
        quality.finalize_result(
            result,
            source_format=source_format,
            source_text=secondary or extracted,
            secondary_text=secondary,
            ocr=bool(result.get("ocr_used")),
            dehyphenate=False,
            extractor=str(result.get("ocr_engine") or source_format),
        )
    result["char_count"] = len(quality.all_text(result["blocks"]))
    return result
