import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()


def int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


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


def storage_bucket() -> str:
    return os.environ.get("STORAGE_BUCKET", "documents") or "documents"


def app_now() -> datetime:
    try:
        zone = ZoneInfo(os.environ.get("APP_TIMEZONE", "Asia/Manila"))
    except Exception:
        zone = ZoneInfo("Asia/Manila")
    return datetime.now(zone)
