import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

from app.admin.sources import clean_text, detect, extract, ocr
from app.admin.sources import metadata as source_metadata
from app.admin.sources.field_extract import (
    FIELDS,
    REQUIRED_FIELDS,
    display_value,
    field_suggestion_api,
    is_placeholder,
    suggested_values,
    suggestion_rows,
)

SAMPLE_DIR = ROOT / "sample_files"
SAMPLE_LOOKUPS = {
    "services": [
        {
            "id": "00000000-0000-0000-0000-000000000001",
            "name": "Business Permit (New Application)",
            "short_name": "Business permit",
            "keywords": ["business permit", "mayor's permit", "business"],
            "exclude_keywords": [],
        },
        {
            "id": "00000000-0000-0000-0000-000000000002",
            "name": "Barangay Clearance",
            "short_name": "Barangay clearance",
            "keywords": ["barangay clearance", "clearance"],
            "exclude_keywords": [],
        },
    ],
    "offices": [
        {"code": "L&P", "name": "Licensing & Permits Division"},
        {"code": "BHO", "name": "Barangay Hall Office"},
    ],
    "categories": [
        {"code": "applicant_guide", "name": "Applicant guide"},
        {"code": "fee_schedule", "name": "Fee schedule"},
    ],
}
IMAGE_FORMATS = getattr(extract, "IMAGE_FORMATS", set())
LEGACY_FORMATS = getattr(extract, "LEGACY_FORMATS", set())
COLUMNS = (
    ("file", 34),
    ("chars", 9),
    ("found", 7),
    ("missing", 9),
    ("fees", 26),
    ("processing_time", 26),
    ("checks", 10),
)


class StatusBook:
    def __init__(self) -> None:
        self.counts = {"OK": 0, "SKIPPED": 0, "FAILED": 0}
        self.failures: list[str] = []

    def add(self, label: str, status: str, reason: str = "") -> None:
        self.counts[status] += 1
        if status == "FAILED":
            detail = label if not reason else f"{label} ({reason})"
            self.failures.append(detail)


def require(condition: object, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def short(value: object, limit: int = 26) -> str:
    text = display_value(value)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def dependency_reason(path: Path, source_format: str) -> str:
    if source_format in IMAGE_FORMATS and not ocr.available():
        return "OCR unavailable"
    if source_format in {"doc", "xls", "ppt", "odt", "ods", "odp"}:
        return "legacy office format"
    return ""


def verify_pure_checks(statuses: StatusBook) -> None:
    text = (
        "DAPITAN CITY BUSINESS PERMIT GUIDE\n"
        "Application fee: PHP 500.00\n"
        "Processing time: 3 working days\n"
        "Valid from January 1, 2026 to December 31, 2026\n"
        "Requirements: Valid ID; Application form\n"
        "Conditions: New applications only\n"
    )
    blocks = [{"type": "paragraph", "page": 1, "text": text}]
    clean = clean_text.build_clean_text(blocks, [])
    require(clean["text"].strip(), "clean text is empty")
    require(len(clean["text_sha256"]) == 64, "clean text hash is missing")
    require(clean_text.build_clean_text(blocks, []) == clean, "clean text is not deterministic")
    statuses.add("clean_text:build", "OK")

    result = clean_text.build_clean_text(
        [
            {"type": "paragraph", "page": 1, "text": "DAPITAN CITY BUSINESS PERMIT GUIDE"},
            {"type": "paragraph", "page": 1, "text": "Fees: N/A"},
            {"type": "footnote", "page": 1, "text": "Footnote text"},
            {"type": "table", "page": 1, "cells": [["Fee", "Amount"], ["Total", "PHP 500"]]},
        ],
        [{"text": "DAPITAN CITY BUSINESS PERMIT GUIDE"}],
    )
    require(
        any(block["type"] == "footnote" for block in result["blocks"]),
        "footnote block type was not preserved",
    )
    require("DAPITAN CITY BUSINESS PERMIT GUIDE" not in result["text"], "furniture must be excluded")
    statuses.add("clean_text:furniture", "OK")

    from app.admin.sources.field_extract import extract_fields

    parsed = extract_fields(
        result,
        SAMPLE_LOOKUPS,
        doc_type="pdf",
        source_url="https://dapitancity.gov.ph/guide",
    )
    fields = parsed["fields"]
    require(set(fields) == set(FIELDS), "field extraction did not return every field")
    for field, entry in fields.items():
        value = entry.get("value")
        if entry.get("status") == "not_found":
            require(value is None, f"{field} is not_found but has a value")
        elif value is not None:
            require(not is_placeholder(value), f"{field} kept a placeholder value")
    statuses.add("field_extract:shape", "OK")

    api = field_suggestion_api(fields, {})
    for field, entry in api.items():
        require(entry["field"] == field, "field suggestion key mismatch")
        if entry["status"] == "not_found":
            require(entry["display"] == "N/A", f"{field} not_found display is not N/A")
            require(entry["value"] is None, f"{field} not_found value is not null")
    statuses.add("field_suggestions:not_found", "OK")

    for field in REQUIRED_FIELDS:
        absent = copy.deepcopy(fields)
        source_metadata._apply_admin_fields(
            absent,
            {},
            {field: "admin_confirmed_absent"},
        )
        entry = field_suggestion_api(absent, {field: "admin_confirmed_absent"})[field]
        require(entry["status"] == "not_found", f"{field} confirmed absent status is {entry['status']}")
        require(entry["display"] == "N/A", f"{field} confirmed absent display is not N/A")
        require(entry["confirmed_absent"] is True, f"{field} confirmed absent flag missing")
        require(field not in suggested_values(absent, {field: "admin_confirmed_absent"}), f"{field} absent was prefilled")
    statuses.add("field_suggestions:confirmed_absent", "OK")

    admin_fields = copy.deepcopy(fields)
    admin_fields["fees"] = {
        "value": "PHP 999.00",
        "status": "found",
        "method": "llm",
        "confidence": 0.91,
        "sources": [],
        "alternatives": [],
    }
    source_metadata._apply_admin_fields(admin_fields, {"fees": "PHP 750.00"}, {"fees": "admin_set"})
    fees = field_suggestion_api(admin_fields, {"fees": "admin_set"})["fees"]
    require(fees["value"] == "PHP 750.00", "admin_set value was not applied")
    require(fees["admin_set"] is True, "admin_set flag was not applied")
    require(fees["confidence"] == 1.0, "admin_set confidence is not 1.0")
    statuses.add("field_suggestions:admin_set", "OK")

    rows = suggestion_rows("00000000-0000-0000-0000-000000000000", 2, fields)
    require(len(rows) == len(FIELDS), "suggestion rows are incomplete")
    for row in rows:
        require(row["extraction_revision"] == 2, "suggestion row revision is wrong")
        require(row["status"] in {"found", "not_found", "conflict", "low_confidence"}, "suggestion row status is invalid")
        if row["status"] == "not_found":
            require(row["value"] is None, "not_found suggestion row kept a value")
        if row["value"] is not None:
            require(not is_placeholder(row["value"]), "suggestion row kept a placeholder")
    statuses.add("field_suggestions:rows", "OK")

    stored = source_metadata.stored_suggestion_api(rows, {"fees": "admin_confirmed_absent"})
    require(stored["fees"]["display"] == "N/A", "stored suggestion did not honour confirmed absent")
    statuses.add("field_suggestions:stored", "OK")


def verify_sample(path: Path, statuses: StatusBook) -> dict[str, str]:
    name = path.name
    source_format = path.suffix.lower().lstrip(".") or "unknown"
    row = {key: "-" for key, _ in COLUMNS}
    row["file"] = name
    try:
        detected = detect.detect_format(path.read_bytes())
        source_format = str(detected.get("format") or source_format)
    except Exception as error:
        statuses.add(name, "FAILED", str(error))
        row["checks"] = "FAILED"
        return row

    reason = dependency_reason(path, source_format)
    if reason:
        statuses.add(name, "SKIPPED", reason)
        row["checks"] = f"SKIP {reason}"
        return row

    try:
        result = extract.extract_source(path.read_bytes(), detected, name)
        clean = source_metadata.build_clean(result)
        require(clean["text"].strip(), "no clean text")
        from app.admin.sources.field_extract import extract_fields

        parsed = extract_fields(
            clean,
            SAMPLE_LOOKUPS,
            doc_type=source_format,
            source_url="https://dapitancity.gov.ph/guide",
        )
    except Exception as error:
        statuses.add(name, "FAILED", str(error))
        row["checks"] = "FAILED"
        return row

    fields = parsed["fields"]
    found = [field for field in FIELDS if fields[field].get("status") in {"found", "low_confidence"}]
    missing = [field for field in REQUIRED_FIELDS if fields[field].get("status") not in {"found", "low_confidence"}]
    invalid = [
        field
        for field, entry in fields.items()
        if entry.get("value") is not None and is_placeholder(entry.get("value"))
    ]
    if invalid:
        statuses.add(name, "FAILED", f"placeholder values: {', '.join(invalid)}")
        row["checks"] = "FAILED"
    else:
        statuses.add(name, "OK")
        row["checks"] = "OK"
    row["chars"] = str(len(clean["text"]))
    row["found"] = str(len(found))
    row["missing"] = str(len(missing))
    row["fees"] = short(fields["fees"].get("value"))
    row["processing_time"] = short(fields["processing_time"].get("value"))
    return row


def print_table(rows: list[dict[str, str]]) -> None:
    widths = {
        key: max([len(key), *(len(str(row.get(key, ""))) for row in rows)])
        for key, _ in COLUMNS
    }
    header = " | ".join(key.upper().ljust(widths[key]) for key, _ in COLUMNS)
    separator = "-+-".join("-" * widths[key] for key, _ in COLUMNS)
    print(header)
    print(separator)
    for row in rows:
        print(" | ".join(str(row.get(key, "")).ljust(widths[key]) for key, _ in COLUMNS))


def main() -> None:
    statuses = StatusBook()
    try:
        verify_pure_checks(statuses)
    except Exception as error:
        statuses.add("pure", "FAILED", str(error))
        print(f"FAIL pure checks: {error}")
    else:
        print("OK pure metadata checks")

    print()
    print("Per-file metadata report")
    if not SAMPLE_DIR.is_dir():
        print(f"FAILED sample directory not found: {SAMPLE_DIR}")
        statuses.add("sample_files", "FAILED", "directory missing")
        rows: list[dict[str, str]] = []
    else:
        paths = sorted(path for path in SAMPLE_DIR.iterdir() if path.is_file())
        rows = [verify_sample(path, statuses) for path in paths]
        if rows:
            print_table(rows)
        else:
            print("No sample files found.")

    print()
    print(
        f"OK: {statuses.counts['OK']}  "
        f"SKIPPED: {statuses.counts['SKIPPED']}  "
        f"FAILED: {statuses.counts['FAILED']}"
    )
    if statuses.failures:
        print("Failures:")
        for failure in statuses.failures:
            print(f"- {failure}")
        print("Metadata verification failed.")
        raise SystemExit(1)
    print("Metadata verification passed.")


if __name__ == "__main__":
    main()
