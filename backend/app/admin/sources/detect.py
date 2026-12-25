import io
import re
import zipfile
import warnings as python_warnings
from pathlib import Path

import pymupdf
from charset_normalizer import from_bytes
from defusedxml import ElementTree as SafeET
from PIL import Image, UnidentifiedImageError

from app.admin.sources.common import detect_delimiter, rejection, unsupported_type, warning
from app.admin.sources.config import (
    max_decompressed_mb,
    max_image_pixels,
    max_pdf_pages,
    max_upload_bytes,
    max_zip_entries,
    max_zip_ratio,
)
from app.admin.sources.schemas import SourceProblem

OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
PDF = b"%PDF-"
ZIP = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
MARKDOWN_PATTERN = re.compile(r"^\s{0,3}(?:#{1,6}\s|[-*+]\s|\d+[.)]\s)", re.M)

FORMATS: dict[str, dict[str, str]] = {
    "pdf": {"doc_type": "pdf", "extension": "pdf", "mime_type": "application/pdf", "method": "pdf_text"},
    "docx": {"doc_type": "docx", "extension": "docx", "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "method": "docx"},
    "xlsx": {"doc_type": "spreadsheet", "extension": "xlsx", "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "method": "spreadsheet"},
    "pptx": {"doc_type": "presentation", "extension": "pptx", "mime_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "method": "presentation"},
    "doc": {"doc_type": "docx", "extension": "doc", "mime_type": "application/msword", "method": "docx"},
    "xls": {"doc_type": "spreadsheet", "extension": "xls", "mime_type": "application/vnd.ms-excel", "method": "spreadsheet"},
    "ppt": {"doc_type": "presentation", "extension": "ppt", "mime_type": "application/vnd.ms-powerpoint", "method": "presentation"},
    "odt": {"doc_type": "docx", "extension": "odt", "mime_type": "application/vnd.oasis.opendocument.text", "method": "docx"},
    "ods": {"doc_type": "spreadsheet", "extension": "ods", "mime_type": "application/vnd.oasis.opendocument.spreadsheet", "method": "spreadsheet"},
    "odp": {"doc_type": "presentation", "extension": "odp", "mime_type": "application/vnd.oasis.opendocument.presentation", "method": "presentation"},
    "rtf": {"doc_type": "text", "extension": "rtf", "mime_type": "application/rtf", "method": "text"},
    "txt": {"doc_type": "text", "extension": "txt", "mime_type": "text/plain; charset=utf-8", "method": "text"},
    "md": {"doc_type": "text", "extension": "md", "mime_type": "text/markdown; charset=utf-8", "method": "text"},
    "html": {"doc_type": "webpage", "extension": "html", "mime_type": "text/html; charset=utf-8", "method": "html"},
    "csv": {"doc_type": "spreadsheet", "extension": "csv", "mime_type": "text/csv; charset=utf-8", "method": "spreadsheet"},
    "jpg": {"doc_type": "image", "extension": "jpg", "mime_type": "image/jpeg", "method": "ocr"},
    "png": {"doc_type": "image", "extension": "png", "mime_type": "image/png", "method": "ocr"},
    "webp": {"doc_type": "image", "extension": "webp", "mime_type": "image/webp", "method": "ocr"},
    "tiff": {"doc_type": "image", "extension": "tiff", "mime_type": "image/tiff", "method": "ocr"},
    "bmp": {"doc_type": "image", "extension": "bmp", "mime_type": "image/bmp", "method": "ocr"},
    "gif": {"doc_type": "image", "extension": "gif", "mime_type": "image/gif", "method": "ocr"},
}

OOXML_TYPES = {
    "wordprocessingml.document.main+xml": "docx",
    "spreadsheetml.sheet.main+xml": "xlsx",
    "presentationml.presentation.main+xml": "pptx",
}
ODF_TYPES = {
    "application/vnd.oasis.opendocument.text": "odt",
    "application/vnd.oasis.opendocument.spreadsheet": "ods",
    "application/vnd.oasis.opendocument.presentation": "odp",
}
IMAGE_FORMATS = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
    "TIFF": "tiff",
    "BMP": "bmp",
    "GIF": "gif",
}
MACRO_KEY = "macroenabled.main+xml"


def _problem(
    code: str,
    message: str,
    status: int = 422,
    *,
    detected: str | None = None,
    reason: str | None = None,
) -> SourceProblem:
    return rejection(code, message, status, detected=detected, reason=reason)


def _unsupported(detected: str | None = None, reason: str = "unknown_type") -> SourceProblem:
    return unsupported_type(detected, reason)


def _result(key: str, warnings_found: list[dict] | None = None, **extra: object) -> dict:
    info = FORMATS[key]
    result = {
        "format": key,
        "doc_type": info["doc_type"],
        "extension": info["extension"],
        "mime_type": info["mime_type"],
        "method": info["method"],
        "warnings": list(warnings_found or []),
    }
    result.update(extra)
    return result


def _office_container_warnings(zf: zipfile.ZipFile, names: list[str]) -> list[dict]:
    warnings_found: list[dict] = []
    seen: set[str] = set()
    xml_names = [
        name
        for name in names
        if name.casefold().endswith(".xml") or name.casefold().endswith(".rels")
    ]
    for name in xml_names:
        try:
            root = SafeET.fromstring(zf.read(name))
        except Exception:
            continue
        for element in root.iter():
            tag = str(getattr(element, "tag", "")).casefold()
            if any(token in tag for token in ("oleobject", "externallink", "embeddedobject")):
                code = "unsafe_content_ignored"
                message = "Embedded objects and external links were ignored, not opened."
            elif str(element.attrib.get("TargetMode", "")).casefold() == "external":
                code = "external_link_ignored"
                message = "External links were ignored and were not fetched."
            else:
                continue
            if code not in seen:
                seen.add(code)
                warnings_found.append(warning(code, message))
    return warnings_found


def _check_ooxml_protection(zf: zipfile.ZipFile, names: list[str]) -> None:
    markers = ("settings", "workbook", "presentation")
    for name in names:
        lowered = name.casefold()
        if not lowered.endswith(".xml") or not any(marker in lowered for marker in markers):
            continue
        try:
            root = SafeET.fromstring(zf.read(name))
        except Exception:
            continue
        for element in root.iter():
            tag = str(getattr(element, "tag", "")).casefold()
            if "modifyverifier" in tag:
                raise _problem("password_protected", "This file is password protected and cannot be registered.")
            if any(token in tag for token in ("documentprotection", "workbookprotection", "presentationprotection")):
                values = {
                    str(key).casefold(): str(value).strip().casefold()
                    for key, value in dict(getattr(element, "attrib", {})).items()
                }
                enabled = any(
                    value not in {"", "0", "false", "none"}
                    for key, value in values.items()
                    if any(
                        marker in key
                        for marker in ("password", "hash", "algorithm", "salt", "spin", "enforce", "lock", "edit")
                    )
                )
                if enabled:
                    raise _problem("password_protected", "This file is password protected and cannot be registered.")


def _inspect_zip(data: bytes) -> dict:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        entries = zf.infolist()
    except Exception:
        raise _problem("corrupt_file", "This file could not be read.")
    if not entries:
        raise _problem("corrupt_file", "This file could not be read.")
    if len(entries) > max_zip_entries():
        raise _problem("zip_bomb", "This file has too many parts.")
    compressed = sum(int(entry.compress_size) for entry in entries)
    decompressed = sum(int(entry.file_size) for entry in entries)
    limit = max_decompressed_mb() * 1024 * 1024
    ratio_limit = max_zip_ratio()
    if decompressed > limit or (compressed and decompressed / compressed > ratio_limit):
        raise _problem("zip_bomb", "This file expands too much and cannot be registered.")

    names = [entry.filename for entry in entries]
    lowered = [name.casefold() for name in names]
    if any("vbaproject.bin" in name for name in lowered):
        raise _problem(
            "macro_enabled_file",
            "Macro-enabled files are not accepted. Save a copy without macros.",
            detected="zip",
            reason="macro",
        )

    if "[content_types].xml" in lowered:
        try:
            raw = zf.read(names[lowered.index("[content_types].xml")])
            root = SafeET.fromstring(raw)
        except Exception:
            raise _problem("corrupt_file", "This file could not be read.")
        content_types = " ".join(
            str(getattr(element, "attrib", {}).get("ContentType", "")).casefold()
            for element in root.iter()
        )
        if MACRO_KEY in content_types or any(
            name.casefold().endswith((".docm", ".xlsm", ".pptm")) for name in names
        ):
            raise _problem(
                "macro_enabled_file",
                "Macro-enabled files are not accepted. Save a copy without macros.",
                detected="zip",
                reason="macro",
            )
        key = next((value for marker, value in OOXML_TYPES.items() if marker in content_types), "")
        if not key:
            raise _unsupported("zip", "unsupported_ooxml")
        _check_ooxml_protection(zf, names)
        warnings_found = _office_container_warnings(zf, names)
        return _result(key, warnings_found)

    if "mimetype" in lowered:
        try:
            mimetype = zf.read(names[lowered.index("mimetype")]).decode("utf-8", "replace").strip()
        except Exception:
            raise _problem("corrupt_file", "This file could not be read.")
        key = ODF_TYPES.get(mimetype.casefold(), "")
        if not key:
            raise _unsupported("zip", "unsupported_odf")
        return _result(key, _office_container_warnings(zf, names))

    raise _problem(
        "archive_file",
        "Compressed archives are not accepted. Upload the individual files instead.",
        detected="zip",
        reason="archive",
    )


def _inspect_ole(data: bytes) -> dict:
    upper = data.upper()
    if b"ENCRYPTEDPACKAGE" in upper or b"ENCRYPTIONINFO" in upper:
        raise _problem("encrypted_file", "Encrypted files cannot be registered.", detected="ole2", reason="encrypted")
    if b"_VBA_PROJECT_CUR" in upper or b"VBAPROJECT" in upper:
        raise _problem(
            "macro_enabled_file",
            "Macro-enabled files are not accepted. Save a copy without macros.",
            detected="ole2",
            reason="macro",
        )
    if b"WORDDOCUMENT" in upper:
        return _result("doc")
    if b"WORKBOOK" in upper or b"BOOK\x00" in data:
        return _result("xls")
    if b"POWERPOINT DOCUMENT" in upper:
        return _result("ppt")
    raise _unsupported("ole2", "unsupported_legacy_office")


def _inspect_image(data: bytes) -> dict:
    if data.startswith(b"\xff\xd8\xff"):
        detected = "JPEG"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "PNG"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        detected = "WEBP"
    elif data[:4] in (b"II*\x00", b"MM\x00*"):
        detected = "TIFF"
    elif data[:2] == b"BM":
        detected = "BMP"
    elif data[:6] in (b"GIF87a", b"GIF89a"):
        detected = "GIF"
    else:
        raise _unsupported(reason="unknown_image")
    try:
        with python_warnings.catch_warnings():
            python_warnings.simplefilter("error", Image.DecompressionBombWarning)
            Image.MAX_IMAGE_PIXELS = max_image_pixels()
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
                image.verify()
    except Image.DecompressionBombError:
        raise _problem("image_too_large", "This image is too large.")
    except (Image.DecompressionBombWarning, Exception):
        raise _problem("corrupt_file", "This image could not be read.")
    if width <= 0 or height <= 0 or width * height > max_image_pixels():
        raise _problem("image_too_large", "This image is too large.")
    key = IMAGE_FORMATS[detected]
    return _result(key, page_count=1)


def _decode_text(data: bytes) -> tuple[str, str]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "utf-16"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        guess = from_bytes(data).best()
        if guess is None:
            raise _unsupported(reason="undecodable_text")
        return str(guess), str(guess.encoding or "utf-8")


def _looks_csv(text: str) -> bool:
    return detect_delimiter(text) is not None


def _inspect_text(data: bytes) -> dict:
    text, encoding = _decode_text(data)
    sample = text[:4096]
    if not sample.strip():
        raise _problem("empty_file", "The selected file is empty.")
    if sample.casefold().lstrip().startswith(("<!doctype html", "<html", "<?xml")) or "<body" in sample.casefold():
        return _result("html", encoding=encoding)
    if sample.lstrip().casefold().startswith("{\\rtf"):
        return _result("rtf", encoding=encoding)
    if sample.lstrip().startswith("#!"):
        raise _problem(
            "executable_file",
            "Detected: .sh (not accepted)",
            detected="sh",
            reason="executable",
        )
    printable = sum(1 for character in sample if character.isprintable() or character in "\t\n\r")
    if printable / max(1, len(sample)) < 0.85:
        raise _unsupported(reason="non_text_content")
    if CONTROL_PATTERN.search(sample[:1024]):
        raise _unsupported(reason="non_text_content")
    if _looks_csv(text):
        return _result("csv", encoding=encoding)
    if MARKDOWN_PATTERN.search(text[:8192]):
        return _result("md", encoding=encoding)
    return _result("txt", encoding=encoding)


def _inspect_pdf(data: bytes) -> dict:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise _problem("corrupt_file", "This PDF could not be read.")
    try:
        if document.needs_pass:
            raise _problem("password_protected", "Password-protected PDFs cannot be registered.")
        count = int(document.page_count)
        if count < 1:
            raise _problem("corrupt_file", "This PDF could not be read.")
        if count > max_pdf_pages():
            raise _problem("too_many_pages", f"PDFs must have {max_pdf_pages()} pages or fewer.")
        return _result("pdf", page_count=count)
    finally:
        document.close()


def detect_format(data: bytes) -> dict:
    if not data:
        raise _problem("empty_file", "The selected file is empty.")
    if len(data) > max_upload_bytes():
        raise _problem(
            "file_too_large",
            f"Files must be {max_upload_bytes() // (1024 * 1024)} MB or smaller.",
            413,
        )
    if data.startswith(b"MZ") or data.startswith(b"\x7fELF"):
        detected = "elf" if data.startswith(b"\x7fELF") else "exe"
        raise _problem(
            "executable_file",
            f"Detected: .{detected} (not accepted)",
            detected=detected,
            reason="executable",
        )
    if data.startswith((b"Rar!\x1a\x07", b"7z\xbc\xaf\x27\x1c", b"\x1f\x8b")) or (
        len(data) > 262 and data[257:262] == b"ustar"
    ):
        raise _problem(
            "archive_file",
            "Compressed archives are not accepted. Upload the individual files instead.",
            detected="archive",
            reason="archive",
        )
    if data.startswith(PDF):
        return _inspect_pdf(data)
    if data.startswith(ZIP):
        return _inspect_zip(data)
    if data.startswith(OLE2):
        return _inspect_ole(data)
    if (
        data.startswith(b"\xff\xd8\xff")
        or data.startswith(b"\x89PNG\r\n\x1a\n")
        or data[:4] == b"RIFF"
        or data[:4] in (b"II*\x00", b"MM\x00*")
        or data[:2] == b"BM"
        or data[:6] in (b"GIF87a", b"GIF89a")
    ):
        return _inspect_image(data)
    if data.lstrip().lower().startswith(b"{\\rtf"):
        return _result("rtf")
    if b"\x00" in data[:4096]:
        raise _unsupported(reason="binary_content")
    return _inspect_text(data)


def image_dimensions(data: bytes) -> tuple[int, int]:
    result = _inspect_image(data)
    with Image.open(io.BytesIO(data)) as image:
        return int(image.width), int(image.height)


def is_image_format(key: str) -> bool:
    return FORMATS.get(key, {}).get("doc_type") == "image"


def allowed_extensions() -> list[str]:
    return sorted({info["extension"] for info in FORMATS.values()})


def storage_extension(key: str) -> str:
    return FORMATS.get(key, {}).get("extension", "bin")


def sanitized_storage_path(document_id: str, sha256: str, key: str) -> str:
    safe_id = Path(str(document_id)).name
    safe_hash = Path(str(sha256)).name
    return f"sources/{safe_id}/{safe_hash}.{storage_extension(key)}"
