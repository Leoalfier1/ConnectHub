import hashlib
import importlib.util
import io
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

import pymupdf
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation

from app.admin.sources import config, detect, extract, image_extract, ocr, pdf_extract, quality
from app.admin.sources.schemas import SourceProblem

SAMPLE_DIR = ROOT / "sample_files"
TEXT = (
    "DAPITAN CITY BUSINESS PERMIT GUIDE. Application fee PHP 1,250.00 with surcharge 12.5% "
    "effective 2026-07-01. Processing takes 15 working days. Contact +63 917 555 0123. "
    "Reference BPC20260042. Submit the application form, official receipt, and valid ID. "
    "Keep copies for inspection and present them when requested by records officers."
)
KNOWN_LIMITATIONS = {
    "pdf": "multi-column order is heuristic; scanned pages require OCR; OCR digit/letter confusion needs human confirmation; page and size limits apply",
    "docx": "images are ignored; tracked changes are accepted; complex nested tables may be flattened",
    "xlsx": "formula results are read from cached values; charts, images, and macros are ignored; merged cells may repeat values",
    "csv": "delimiter detection is heuristic; encodings fall back to UTF-8 with replacement characters",
    "pptx": "speaker notes, embedded media, and slide layout text outside placeholders are not extracted",
    "txt": "no layout is preserved; encoding detection falls back to UTF-8 with replacement characters",
    "md": "Markdown syntax is read as plain text; links and formatting are not resolved",
    "html": "scripts and styles are stripped; dynamic content and linked resources are not loaded",
    "rtf": "formatting is flattened to text; embedded objects and images are ignored",
    "png": "OCR quality depends on Tesseract language packs and image clarity; handwriting and low-confidence text need review",
    "jpg": "OCR quality depends on Tesseract language packs and image clarity; handwriting and low-confidence text need review",
    "webp": "OCR quality depends on Tesseract language packs and image clarity; handwriting and low-confidence text need review",
    "tiff": "OCR quality depends on Tesseract language packs and image clarity; handwriting and low-confidence text need review",
    "bmp": "OCR quality depends on Tesseract language packs and image clarity; handwriting and low-confidence text need review",
    "gif": "OCR quality depends on Tesseract language packs and image clarity; handwriting and low-confidence text need review",
    "doc": "requires LibreOffice; conversion may change complex layout",
    "xls": "requires LibreOffice; conversion may change formulas and merged cells",
    "ppt": "requires LibreOffice; conversion may change slide layout",
    "odt": "read directly when odfpy is installed, otherwise LibreOffice is required",
    "ods": "requires LibreOffice; conversion may change formulas and merged cells",
    "odp": "requires LibreOffice; conversion may change slide layout",
}
SAMPLE_CHECKS = (
    "extraction",
    "extractor_version",
    "blocks",
    "tables",
    "coverage",
    "values",
    "quality",
    "determinism",
    "ocr",
)
COLUMNS = (
    ("file", "file", 34),
    ("format", "format", 20),
    ("extractor_version", "extractor_version", 24),
    ("pages", "pages", 8),
    ("blocks_by_type", "blocks_by_type", 38),
    ("tables", "tables", 20),
    ("char_coverage", "char_coverage", 24),
    ("word_coverage", "word_coverage", 24),
    ("values", "values", 34),
    ("quality_score", "quality_score", 14),
    ("issues", "issues", 24),
    ("determinism", "determinism", 28),
    ("ocr_used", "ocr_used", 34),
    ("time_ms", "time_ms", 10),
)
ADVERSARIAL_SECONDARY_PAGES = {
    1: (
        "DAPITAN CITY BUSINESS GUIDE. Application fee ₱150.00 due 2026-07-01. "
        "Processing takes 15 working days. Submit the application form and official receipt."
    ),
    2: (
        "Permit issue PHP 500.00. Contact +63 917 555 0123. "
        "Reference BPC20260042 must be quoted at the counter."
    ),
}
ADVERSARIAL_ORDERED_COLUMNS = (
    "left alpha one left beta two left gamma three "
    "right delta one right epsilon two right zeta three"
)


class StatusBook:
    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.failures: list[str] = []

    def add(self, label: str, check: str, status: str, reason: str = "") -> None:
        self.counts[status] += 1
        if status == "FAILED":
            detail = f"{label}: {check}"
            if reason:
                detail += f" ({reason})"
            self.failures.append(detail)


def require(condition: object, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def ok(value: object) -> str:
    return f"OK {value}"


def skipped(reason: str) -> str:
    return f"SKIPPED ({reason})"


def failed(reason: str) -> str:
    return f"FAILED ({reason})"


def wrap(text: str, width: int = 72) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if len(candidate) > width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def make_pdf() -> bytes:
    document = pymupdf.open()
    try:
        first = document.new_page(width=612, height=792)
        first.insert_text((235, 24), "DAPITAN CITY BUSINESS BULLETIN", fontsize=10, fontname="hebo")
        first.insert_text((235, 758), "DAPITAN CITY PUBLIC COPY", fontsize=8, fontname="helv")
        for index, line in enumerate(wrap(TEXT, 58)[:5]):
            first.insert_text((40, 90 + index * 24), line, fontsize=9, fontname="helv")
        first.insert_text((340, 90), "Renewal applicant guide and records checklist", fontsize=9, fontname="helv")
        first.insert_text((340, 114), "Bring original documents and two photocopies", fontsize=9, fontname="helv")
        first.insert_text((40, 390), "1. Submit application form", fontsize=9, fontname="helv")
        first.insert_text((40, 414), "- Attach valid ID BPC20260042", fontsize=9, fontname="helv")
        first.insert_text((340, 520), "Fee | Amount", fontsize=9, fontname="helv")
        first.insert_text((340, 544), "Application fee | PHP 1,250.00", fontsize=9, fontname="helv")
        first.insert_text((340, 568), "Processing | 15 working days", fontsize=9, fontname="helv")

        second = document.new_page(width=612, height=792)
        second.insert_text((235, 24), "DAPITAN CITY BUSINESS BULLETIN", fontsize=10, fontname="hebo")
        second.insert_text((235, 758), "DAPITAN CITY PUBLIC COPY", fontsize=8, fontname="helv")
        second.insert_text((40, 90), "Fee | Amount", fontsize=9, fontname="helv")
        second.insert_text((40, 114), "Permit issue | PHP 500.00", fontsize=9, fontname="helv")
        second.insert_text((40, 138), "Contact | +63 917 555 0123", fontsize=9, fontname="helv")
        second.insert_text((40, 180), "Table 1: Permit fee schedule", fontsize=9, fontname="helv")
        second.insert_text((40, 204), "Footnote 1) Fees are subject to review", fontsize=9, fontname="helv")
        return document.tobytes()
    finally:
        document.close()


def make_docx() -> bytes:
    document = Document()
    document.add_heading("Business Permit Guide", level=1)
    document.add_paragraph("1. Submit application form", style="List Number")
    document.add_paragraph("Attach valid ID BPC20260042", style="List Bullet 2")
    document.add_paragraph(TEXT)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Fee"
    table.rows[0].cells[1].text = "Amount"
    for label, value in (("Application fee", "PHP 1,250.00"), ("Surcharge", "12.5%")):
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = value
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def make_xlsx() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Field", "Value"])
    sheet.append(["Application fee", "PHP 1,250.00"])
    sheet.append(["Surcharge", "12.5%"])
    sheet.append(["Effective date", "2026-07-01"])
    sheet.append(["Processing", "15 working days"])
    sheet.append(["Contact", "+63 917 555 0123"])
    sheet.append(["Reference", "BPC20260042"])
    sheet.append(["Notes", TEXT])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def make_pptx() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Business Permit Guide"
    slide.placeholders[1].text = TEXT
    output = io.BytesIO()
    presentation.save(output)
    return output.getvalue()


def make_image() -> bytes:
    image = Image.new("RGB", (1400, 900), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 42)
    except OSError:
        font = ImageFont.load_default()
    lines = [
        "PERMIT 1O2 FEE PHP 1,250.00",
        "REFERENCE BPC20260042",
        "EFFECTIVE 2026-07-01",
        "PROCESSING 15 WORKING DAYS",
        "CONTACT 917 555 0123",
        "SUBMIT THE ACCOMPLISHED FORM",
        "KEEP THIS RECEIPT FOR RECORDS",
        "VALID UNTIL 2027-07-01",
        "OFFICE OF THE CITY CLERK",
        "RENEWALS ARE ACCEPTED EARLY",
    ]
    for index, line in enumerate(lines):
        draw.text((80, 40 + index * 78), line, fill="black", font=font)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def snapshot(result: dict) -> str:
    return json.dumps(
        {
            "blocks": result.get("blocks") or [],
            "page_furniture": result.get("page_furniture") or [],
            "quality": result.get("quality") or {},
            "extractor_version": result.get("extractor_version"),
        },
        ensure_ascii=False,
        sort_keys=True,
    )


def result_hash(result: dict) -> str:
    return hashlib.sha256(snapshot(result).encode("utf-8")).hexdigest()[:16]


def verify_pdf() -> None:
    result = pdf_extract.extract_pdf(make_pdf())
    require(result.get("schema_version") == 2, "PDF extraction is not schema v2.")
    require(result.get("extractor_version") == quality.EXTRACTOR_VERSION, "PDF extractor version is missing.")

    furniture = [item.get("text") for item in result.get("page_furniture") or []]
    require("DAPITAN CITY BUSINESS BULLETIN" in furniture, "Repeated header was not retained as furniture.")
    require("DAPITAN CITY PUBLIC COPY" in furniture, "Repeated footer was not retained as furniture.")

    tables = [block for block in result["blocks"] if block.get("type") == "table"]
    require(len(tables) == 1, "Cross-page table continuation was not merged.")
    require(tables[0].get("header") == ["Fee", "Amount"], "Table header shape is invalid.")
    require(tables[0].get("continued_to") == 2, "Continued table does not reference page 2.")
    require(any(block.get("type") == "list_item" for block in result["blocks"]), "List blocks are missing.")
    require(any(block.get("type") == "caption" for block in result["blocks"]), "Caption blocks are missing.")
    require(any(block.get("type") == "footnote" for block in result["blocks"]), "Footnote blocks are missing.")
    coverage = result["quality"]["coverage"]
    require(coverage["checked"] is True, "PDF second reader did not run.")
    require(coverage["label"] == "second_reader", "PDF second reader label is invalid.")
    require(
        coverage["word_coverage"] >= quality.QUALITY_MIN_COVERAGE,
        "PDF second-reader word coverage is too low.",
    )
    require(bool(coverage.get("per_page")), "PDF per-page coverage is missing.")
    require(result["quality"]["value_check"]["missing"] == [], "Important values are missing from PDF extraction.")
    require(
        not any(item["code"] == "table_shape_mismatch" for item in result.get("issues") or []),
        "Table shape verification failed.",
    )
    require(snapshot(result) == snapshot(pdf_extract.extract_pdf(make_pdf())), "PDF extraction is not deterministic.")


def verify_office() -> None:
    for source_format, factory in (("docx", make_docx), ("xlsx", make_xlsx), ("pptx", make_pptx)):
        result = extract.extract_source(factory(), {"format": source_format}, filename=f"verify.{source_format}")
        report = result["quality"]
        require(result.get("schema_version") == 2, f"{source_format} extraction is not schema v2.")
        require(report["coverage"]["checked"] is True, f"{source_format} XML cross-check was not run.")
        require(report["coverage"]["label"] == "second_reader", f"{source_format} cross-check label is invalid.")
        require(report["coverage"]["word_coverage"] >= 0.7, f"{source_format} cross-check coverage is too low.")
        require(report["value_check"]["missing"] == [], f"Important values are missing from {source_format} extraction.")

    result = extract.extract_source(make_docx(), {"format": "docx"}, filename="verify.docx")
    nested = next(block for block in result["blocks"] if block.get("type") == "list_item" and "valid ID" in block.get("text", ""))
    require(nested.get("level") == 2, "Nested list level was not preserved.")
    require(nested.get("marker") == "•", "Nested list marker was not preserved.")


def verify_quality_logic() -> None:
    upgraded = quality.upgrade_blocks([{"type": "paragraph", "page": 1, "text": "Legacy text"}])
    require(upgraded[0]["text"] == "Legacy text", "Legacy text was lost during schema upgrade.")
    require("source" in upgraded[0] and "bbox" in upgraded[0]["source"], "Legacy block source metadata is missing.")

    flags = quality.ocr_confusion_flags("Permit 1O2 fee")
    require(any(item["code"] == "ocr_confusion_risk" for item in flags), "OCR confusion risk was not flagged.")
    require(any("1O2" in item.get("values", []) for item in flags), "OCR confusion value is invalid.")


def verify_ocr() -> None:
    result = image_extract.extract_image(make_image(), "verify.png")
    require(result.get("ocr_used") is True, "OCR metadata is missing.")
    require(result.get("schema_version") == 2, "OCR extraction is not schema v2.")
    coverage = result["quality"]["coverage"]
    require(coverage["checked"] is True, "OCR second-reader cross-check was not run.")
    require(coverage["label"] == "second_reader", "OCR second reader label is invalid.")
    require(coverage["word_coverage"] >= quality.QUALITY_MIN_OCR_COVERAGE, "OCR second-reader word coverage is too low.")
    require(bool(coverage.get("per_page")), "OCR per-page coverage is missing.")


def adversarial_cases() -> list[tuple[str, dict[int, str], str]]:
    dropped_amount = dict(ADVERSARIAL_SECONDARY_PAGES)
    dropped_amount[1] = dropped_amount[1].replace("Application fee ₱150.00 due", "Application fee due")
    removed_block = dict(ADVERSARIAL_SECONDARY_PAGES)
    removed_block[1] = removed_block[1].replace("Submit the application form and official receipt.", "")
    altered_number = dict(ADVERSARIAL_SECONDARY_PAGES)
    altered_number[1] = altered_number[1].replace("₱150.00", "₱1S0.00")
    missing_page = {1: ADVERSARIAL_SECONDARY_PAGES[1]}
    wrong_order = {1: " ".join(reversed(ADVERSARIAL_ORDERED_COLUMNS.split()))}
    return [
        ("dropped amount", dropped_amount, "value_missing"),
        ("removed block", removed_block, "coverage_below_min"),
        ("altered number", altered_number, "value_missing"),
        ("missing page", missing_page, "coverage_page_missing"),
        ("wrong column order", wrong_order, "reading_order_mismatch"),
    ]


def score_adversarial(pages: dict[int, str], secondary: dict[int, str]) -> dict:
    blocks = [
        {"type": "paragraph", "page": page, "text": text}
        for page, text in sorted(pages.items())
    ]
    return quality.finalize_result(
        {"blocks": blocks},
        source_format="pdf",
        source_text=" ".join(pages[page] for page in sorted(pages)),
        source_pages=pages,
        secondary_text=" ".join(secondary[page] for page in sorted(secondary)),
        secondary_pages=secondary,
        ocr=False,
        dehyphenate=True,
        extractor="pymupdf+pdfplumber",
    )


def print_adversarial_table(rows: list[dict[str, str]]) -> None:
    columns = (
        ("case", "case", 20),
        ("expected_issue", "expected_issue", 22),
        ("severity", "severity", 10),
        ("score", "score", 8),
        ("caught", "caught", 8),
    )
    widths = {
        key: max([len(title), minimum, *(len(str(row.get(key, ""))) for row in rows)])
        for key, title, minimum in columns
    }
    header = " | ".join(title.upper().ljust(widths[key]) for key, title, _ in columns)
    separator = "-+-".join("-" * widths[key] for key, _, _ in columns)
    print(header)
    print(separator)
    for row in rows:
        print(" | ".join(str(row.get(key, "")).ljust(widths[key]) for key, _, _ in columns))


def run_adversarial_checks(statuses: StatusBook) -> None:
    clean = score_adversarial(ADVERSARIAL_SECONDARY_PAGES, ADVERSARIAL_SECONDARY_PAGES)
    clean_ok = clean["quality"]["score"] == 100 and not clean["needs_confirmation"]
    statuses.add("adversarial:clean", "check", "OK" if clean_ok else "FAILED", "" if clean_ok else "clean case not clean")
    print()
    print("Adversarial scorer checks (corrupted extraction must be caught)")
    rows: list[dict[str, str]] = []
    for name, pages, expected_code in adversarial_cases():
        secondary = {1: ADVERSARIAL_ORDERED_COLUMNS} if name == "wrong column order" else ADVERSARIAL_SECONDARY_PAGES
        result = score_adversarial(pages, secondary)
        issue = next((item for item in result["issues"] if item["code"] == expected_code), None)
        score = float(result["quality"]["score"])
        caught = bool(
            issue
            and issue.get("severity") == "high"
            and score < float(clean["quality"]["score"])
            and result["needs_confirmation"]
        )
        if name == "missing page":
            caught = caught and result["quality"]["coverage"].get("missing_pages") == [2]
        status = "OK" if caught else "FAILED"
        statuses.add(f"adversarial:{name}", "check", status, "" if caught else "corruption not caught")
        rows.append({
            "case": name,
            "expected_issue": expected_code,
            "severity": str(issue.get("severity") or "-") if issue else "-",
            "score": f"{score:.1f}",
            "caught": "yes" if caught else "no",
        })
        print(f"{status} adversarial:{name} (caught: {'yes' if caught else 'no'})")
    print_adversarial_table(rows)


def run_generated_checks(statuses: StatusBook) -> None:
    checks = (
        ("generated:pdf", verify_pdf),
        ("generated:office", verify_office),
        ("generated:quality", verify_quality_logic),
    )
    for name, function in checks:
        try:
            function()
        except Exception as error:
            statuses.add(name, "check", "FAILED", str(error))
            print(f"FAIL {name}: {error}")
        else:
            statuses.add(name, "check", "OK")
            print(f"OK {name}")
    if not ocr.available():
        reason = "OCR unavailable (Tesseract disabled or not found)"
        statuses.add("generated:ocr", "check", "SKIPPED", reason)
        print(f"SKIPPED generated:ocr ({reason})")
        return
    try:
        verify_ocr()
    except Exception as error:
        statuses.add("generated:ocr", "check", "FAILED", str(error))
        print(f"FAIL generated:ocr: {error}")
    else:
        statuses.add("generated:ocr", "check", "OK")
        print("OK generated:ocr")


def suffix_format(path: Path) -> str:
    return path.suffix.lower().lstrip(".") or "unknown"


def libreoffice_available() -> bool:
    executable = config.libreoffice_cmd()
    if not executable:
        return False
    return Path(executable).is_file() or bool(shutil.which(executable))


def dependency_reason(source_format: str) -> str:
    if source_format in extract.IMAGE_FORMATS and not ocr.available():
        return "OCR unavailable (Tesseract disabled or not found)"
    if source_format == "odt" and importlib.util.find_spec("odf") is None and not libreoffice_available():
        return "LibreOffice unavailable and odfpy is not installed"
    if source_format in extract.LEGACY_FORMATS and source_format not in {"rtf", "odt"} and not libreoffice_available():
        return "LibreOffice unavailable"
    return ""


def blank_row(name: str, source_format: str) -> dict[str, str]:
    return {
        "file": name,
        "format": source_format,
        "extractor_version": "-",
        "pages": "-",
        "blocks_by_type": "-",
        "tables": "-",
        "char_coverage": "-",
        "word_coverage": "-",
        "values": "-",
        "quality_score": "-",
        "issues": "-",
        "determinism": "-",
        "ocr_used": "-",
        "time_ms": "-",
    }


def skip_row(name: str, source_format: str, reason: str, statuses: StatusBook, status: str = "SKIPPED") -> dict[str, str]:
    row = blank_row(name, source_format)
    row["format"] = f"{source_format} {status.lower()} ({reason})"
    for check in SAMPLE_CHECKS:
        statuses.add(name, check, status, reason)
        row_key = {
            "extraction": "format",
            "extractor_version": "extractor_version",
            "blocks": "blocks_by_type",
            "tables": "tables",
            "coverage": "char_coverage",
            "values": "values",
            "quality": "quality_score",
            "determinism": "determinism",
            "ocr": "ocr_used",
        }[check]
        row[row_key] = skipped(reason) if status == "SKIPPED" else failed(reason)
    row["word_coverage"] = row["char_coverage"]
    return row


def value_summary(check: dict) -> str:
    found = check.get("found") or []
    missing = check.get("missing") or []
    labels = [f"{item.get('kind')}:{item.get('value')}" for item in found]
    short = "; ".join(labels[:3])
    if len(labels) > 3:
        short += f"; +{len(labels) - 3} more"
    detail = f" [{short}]" if short else ""
    return f"{len(found)}/{len(missing)}{detail}"


def issue_summary(issues: list[dict]) -> str:
    counts = Counter(str(item.get("severity") or "low") for item in issues or [])
    if not counts:
        return "none"
    return ", ".join(f"{name}:{counts[name]}" for name in ("high", "medium", "low") if counts[name])


def block_summary(blocks: list[dict]) -> str:
    counts = Counter(str(block.get("type") or "unknown") for block in blocks or [])
    if not counts:
        return "none"
    return ", ".join(f"{name}:{counts[name]}" for name in sorted(counts))


def table_summary(blocks: list[dict], issues: list[dict]) -> tuple[str, str, str]:
    tables = [block for block in blocks or [] if block.get("type") == "table"]
    if not tables:
        return skipped("no tables in file"), "SKIPPED", "no tables in file"
    shapes: list[str] = []
    invalid = False
    for table in tables:
        rows = int(table.get("row_count") or len(table.get("cells") or []))
        columns = int(table.get("col_count") or 0)
        if rows < 1 or columns < 1:
            invalid = True
        shapes.append(f"{rows}x{columns}")
    if any(item.get("code") == "table_shape_mismatch" for item in issues or []):
        invalid = True
    if invalid:
        return failed("invalid table shape"), "FAILED", "invalid table shape"
    return ok(", ".join(shapes)), "OK", ""


def ratio(value: object) -> str:
    try:
        return f"{float(value):.4f}"
    except (TypeError, ValueError):
        return "n/a"


def verify_sample_file(path: Path, statuses: StatusBook) -> dict[str, str]:
    name = path.name
    source_format = suffix_format(path)
    try:
        detected = detect.detect_format(path.read_bytes())
        source_format = str(detected.get("format") or source_format)
    except Exception as error:
        return skip_row(name, source_format, str(error), statuses, "FAILED")

    reason = dependency_reason(source_format)
    if reason:
        return skip_row(name, source_format, reason, statuses)

    data = path.read_bytes()
    start = time.perf_counter()
    try:
        result = extract.extract_source(data, detected, name)
    except SourceProblem as error:
        if getattr(error, "code", "") in {"ocr_unavailable", "libreoffice_missing"}:
            return skip_row(name, source_format, str(error), statuses)
        return skip_row(name, source_format, str(error), statuses, "FAILED")
    except Exception as error:
        return skip_row(name, source_format, str(error), statuses, "FAILED")
    first_ms = (time.perf_counter() - start) * 1000

    start = time.perf_counter()
    try:
        repeat = extract.extract_source(data, detected, name)
    except Exception as error:
        repeat = None
        repeat_error = str(error)
    else:
        repeat_error = ""
    second_ms = (time.perf_counter() - start) * 1000

    row = blank_row(name, source_format)
    row["time_ms"] = f"{first_ms + second_ms:.1f}"

    version = result.get("extractor_version")
    if version and version == quality.EXTRACTOR_VERSION:
        statuses.add(name, "extractor_version", "OK")
        row["extractor_version"] = ok(version)
    else:
        statuses.add(name, "extractor_version", "FAILED", str(version))
        row["extractor_version"] = failed(str(version))

    pages = result.get("page_count")
    row["pages"] = str(pages) if pages else "n/a"

    blocks = result.get("blocks") or []
    if blocks:
        statuses.add(name, "blocks", "OK")
        row["blocks_by_type"] = ok(block_summary(blocks))
    else:
        statuses.add(name, "blocks", "FAILED", "no blocks")
        row["blocks_by_type"] = failed("no blocks")

    report = result.get("quality") or {}
    issues = result.get("issues") or report.get("issues") or []
    table_cell, table_status, table_reason = table_summary(blocks, issues)
    statuses.add(name, "tables", table_status, table_reason)
    row["tables"] = table_cell

    coverage = report.get("coverage") or {}
    if coverage.get("checked"):
        statuses.add(name, "coverage", "OK")
        row["char_coverage"] = ok(ratio(coverage.get("character_coverage")))
        row["word_coverage"] = ok(ratio(coverage.get("word_coverage")))
    else:
        reason = f"no second reader for {source_format}"
        statuses.add(name, "coverage", "SKIPPED", reason)
        row["char_coverage"] = skipped(reason)
        row["word_coverage"] = skipped(reason)

    value_check = report.get("value_check") or {}
    if value_check.get("missing"):
        statuses.add(name, "values", "FAILED", f"{len(value_check['missing'])} missing")
        row["values"] = failed(value_summary(value_check))
    else:
        statuses.add(name, "values", "OK")
        row["values"] = ok(value_summary(value_check))

    score = report.get("score")
    if score is None:
        statuses.add(name, "quality", "FAILED", "no quality score")
        row["quality_score"] = failed("no score")
    else:
        statuses.add(name, "quality", "OK")
        row["quality_score"] = ok(f"{float(score):.1f}")

    row["issues"] = issue_summary(issues)

    first_hash = result_hash(result)
    if repeat is not None and result_hash(repeat) == first_hash:
        statuses.add(name, "determinism", "OK")
        row["determinism"] = ok(f"yes {first_hash}")
    else:
        detail = repeat_error or f"no {first_hash}"
        statuses.add(name, "determinism", "FAILED", detail)
        row["determinism"] = failed(detail)

    if result.get("ocr_used"):
        statuses.add(name, "ocr", "OK")
        row["ocr_used"] = ok("yes")
    else:
        reason = "no OCR pages"
        statuses.add(name, "ocr", "SKIPPED", reason)
        row["ocr_used"] = skipped(reason)
    return row


def print_table(rows: list[dict[str, str]]) -> None:
    widths = {
        key: max([len(title), minimum, *(len(str(row.get(key, ""))) for row in rows)])
        for key, title, minimum in COLUMNS
    }
    header = " | ".join(title.upper().ljust(widths[key]) for key, title, _ in COLUMNS)
    separator = "-+-".join("-" * widths[key] for key, _, _ in COLUMNS)
    print(header)
    print(separator)
    for row in rows:
        print(" | ".join(str(row.get(key, "")).ljust(widths[key]) for key, _, _ in COLUMNS))


def main() -> None:
    statuses = StatusBook()
    run_generated_checks(statuses)
    run_adversarial_checks(statuses)
    print()
    print("Per-file extraction report (time_ms covers two runs for determinism)")
    if not SAMPLE_DIR.is_dir():
        print(f"FAILED sample directory not found: {SAMPLE_DIR}")
        statuses.add("sample_files", "directory", "FAILED", str(SAMPLE_DIR))
        rows = []
    else:
        paths = sorted(path for path in SAMPLE_DIR.iterdir() if path.is_file())
        if not paths:
            print(f"FAILED no sample files found in {SAMPLE_DIR}")
            statuses.add("sample_files", "directory", "FAILED", "no files")
        rows = [verify_sample_file(path, statuses) for path in paths]
    if rows:
        print_table(rows)
    else:
        print("No sample file rows.")

    print()
    print("Summary")
    print(
        f"OK: {statuses.counts['OK']}  "
        f"SKIPPED: {statuses.counts['SKIPPED']}  "
        f"FAILED: {statuses.counts['FAILED']}"
    )
    if statuses.failures:
        print("Failures:")
        for failure in statuses.failures:
            print(f"- {failure}")

    formats_seen = sorted({row["format"].split()[0].lower() for row in rows})
    print()
    print("Known limitations by format")
    for source_format in formats_seen:
        print(f"- {source_format}: {KNOWN_LIMITATIONS.get(source_format, 'no specific limitations documented')}")

    if statuses.failures:
        print("Extraction verification failed.")
        raise SystemExit(1)
    print("Extraction verification passed.")


if __name__ == "__main__":
    main()
