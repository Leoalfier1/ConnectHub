import os
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()


def int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


def bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().casefold() in {"1", "true", "yes", "on"}


def allowed_source_domains() -> tuple[str, ...]:
    raw = os.environ.get("ALLOWED_SOURCE_DOMAINS", "gov.ph")
    domains = tuple(
        value.strip().strip(".").casefold()
        for value in raw.split(",")
        if value.strip().strip(".")
    )
    return domains or ("gov.ph",)


def max_upload_bytes() -> int:
    return int_env("MAX_UPLOAD_MB", 20) * 1024 * 1024


def max_html_bytes() -> int:
    return int_env("MAX_HTML_MB", 5) * 1024 * 1024


def max_pdf_pages() -> int:
    return int_env("MAX_PDF_PAGES", 200)


def url_timeout_seconds() -> float:
    return float(int_env("URL_FETCH_TIMEOUT_SECONDS", 10))


def max_files_per_upload() -> int:
    return int_env("MAX_FILES_PER_UPLOAD", 20)


def max_image_pixels() -> int:
    return int_env("MAX_IMAGE_PIXELS", 50_000_000)


def max_decompressed_mb() -> int:
    return int_env("MAX_DECOMPRESSED_MB", 100)


def max_zip_ratio() -> int:
    return int_env("MAX_ZIP_RATIO", 100)


def max_zip_entries() -> int:
    return int_env("MAX_ZIP_ENTRIES", 2000)


def ocr_enabled() -> bool:
    return bool_env("OCR_ENABLED", True)


def ocr_engine() -> str:
    return (os.environ.get("OCR_ENGINE", "tesseract") or "tesseract").strip().casefold()


def tesseract_cmd() -> str:
    configured = (os.environ.get("TESSERACT_CMD", "") or "").strip()
    if configured:
        return configured
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in (
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    ):
        if candidate.is_file():
            return str(candidate)
    return ""


def ocr_langs() -> str:
    return (os.environ.get("OCR_LANGS", "eng+fil+ceb") or "eng+fil+ceb").strip()


def ocr_max_pages() -> int:
    return int_env("OCR_MAX_PAGES", 50)


def ocr_min_confidence() -> float:
    return float(int_env("OCR_MIN_CONFIDENCE", 70))


def ocr_timeout_seconds() -> float:
    return float(int_env("OCR_TIMEOUT_SECONDS", 120))


def libreoffice_cmd() -> str:
    configured = (os.environ.get("LIBREOFFICE_CMD", "") or "").strip()
    if configured:
        return configured
    found = shutil.which("soffice")
    if found:
        return found
    for candidate in (
        Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
        Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
        Path("/usr/bin/soffice"),
    ):
        if candidate.is_file():
            return str(candidate)
    return ""


def storage_bucket() -> str:
    return os.environ.get("STORAGE_BUCKET", "documents") or "documents"


def app_now() -> datetime:
    try:
        zone = ZoneInfo(os.environ.get("APP_TIMEZONE", "Asia/Manila"))
    except Exception:
        zone = ZoneInfo("Asia/Manila")
    return datetime.now(zone)


def float_env(name: str, default: float, minimum: float = 0.0, maximum: float | None = None) -> float:
    try:
        value = float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default
    if not 0 <= value or value != value or value == float("inf"):
        return default
    value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def metadata_llm_enabled() -> bool:
    return bool_env("METADATA_LLM_ENABLED", False)


def metadata_llm_timeout_seconds() -> float:
    return float_env("METADATA_LLM_TIMEOUT_SECONDS", 8.0, 1.0, 60.0)


def metadata_llm_pace_seconds() -> float:
    return float_env("METADATA_LLM_PACE_SECONDS", 0.2, 0.0, 5.0)
