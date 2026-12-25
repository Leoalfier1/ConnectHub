import pytest

from app.admin.sources import quality

SECOND_READER_PAGES = {
    1: (
        "DAPITAN CITY BUSINESS GUIDE. Application fee ₱150.00 due 2026-07-01. "
        "Processing takes 15 working days. Submit the application form and official receipt."
    ),
    2: (
        "Permit issue PHP 500.00. Contact +63 917 555 0123. "
        "Reference BPC20260042 must be quoted at the counter."
    ),
}
ORDERED_COLUMNS = (
    "left alpha one left beta two left gamma three "
    "right delta one right epsilon two right zeta three"
)


def test_normalization_is_controlled_and_deterministic():
    value = "Na\xa0ﬁle\u200b\u00ad re-quired 12- 34 ₱1,200.00 – 5 days"
    normalized = quality.normalize_text(value)
    assert normalized == "Na file re-quired 12- 34 ₱1,200.00 – 5 days"
    assert quality.normalize_text("re-\nquired", dehyphenate=True) == "required"
    assert quality.normalize_text("12-\n34", dehyphenate=True) == "12- 34"
    assert quality.normalize_text("₱1,\n200.00", dehyphenate=True) == "₱1, 200.00"


def test_reading_order_orders_two_columns_left_then_right():
    lines = [
        {"page": 1, "text": "B1", "bbox": [300, 20, 500, 40]},
        {"page": 1, "text": "A2", "bbox": [20, 60, 200, 80]},
        {"page": 1, "text": "B2", "bbox": [300, 60, 500, 80]},
        {"page": 1, "text": "A1", "bbox": [20, 20, 200, 40]},
    ]
    ordered = [item["text"] for item in quality.reading_order(lines)]
    assert ordered == ["A1", "A2", "B1", "B2"]


def test_page_furniture_removed_from_each_page():
    pages = [
        [
            {"page": 1, "text": "City Government", "bbox": [20, 5, 200, 20]},
            {"page": 1, "text": "Body one", "bbox": [20, 100, 200, 120]},
        ],
        [
            {"page": 2, "text": "City Government", "bbox": [20, 5, 200, 20]},
            {"page": 2, "text": "Body two", "bbox": [20, 100, 200, 120]},
        ],
    ]
    cleaned, furniture = quality.remove_page_furniture(pages)
    assert [block["text"] for page in cleaned for block in page] == ["Body one", "Body two"]
    assert furniture == [{"text": "City Government", "pages": [1, 2]}]


def test_table_shape_and_continuation_merge():
    first = {
        "id": "t1", "type": "table", "page": 1, "order": 0,
        "cells": [
            [quality._cell("Fee", header=True), quality._cell("Amount", header=True)],
            [quality._cell("Permit"), quality._cell("₱100.00")],
        ],
        "continued_to": 2, "col_count": 2,
    }
    second = {
        "id": "t2", "type": "table", "page": 2, "order": 1,
        "cells": [
            [quality._cell("Fee", header=True), quality._cell("Amount", header=True)],
            [quality._cell("Clearance"), quality._cell("₱50.00")],
        ],
        "col_count": 2,
    }
    merged = quality.merge_table_continuations([first, second])
    assert len(merged) == 1
    assert merged[0]["row_count"] == 4
    assert merged[0]["pages"] == [1, 2]
    assert quality.verify_table_shape({"cells": [[_cell("a")], [_cell("b"), _cell("c")]]})


def _cell(text, **kwargs):
    return quality._cell(text, **kwargs)


def test_list_nesting_flags_skipped_level():
    blocks = [
        {"type": "list_item", "id": "l1", "level": 1, "text": "one", "marker": "-", "ordered": False},
        {"type": "list_item", "id": "l2", "level": 3, "text": "three", "marker": "-", "ordered": False},
    ]
    issues = quality.nest_lists(blocks)
    assert [issue["code"] for issue in issues] == ["list_level_jump"]


def test_cross_check_reports_coverage_and_missing_words():
    report = quality.cross_check("The fee is ₱100", "The fee is ₱100 today", label="xml")
    assert report["checked"] is True
    assert report["missing_words"] == ["today"]
    assert 0 < report["character_coverage"] < 1
    assert report["word_coverage"] < 1


def test_value_integrity_and_ocr_confusion():
    source = "Fee ₱1,250.00 due 12/31/2026 within 30 days. ID BC12345."
    extracted = "Fee ₱1,250.00 due 12/31/2026 within 3O days. ID BC12345."
    check = quality.value_integrity(source, extracted)
    assert [item["value"] for item in check["missing"]] == ["30 days"]
    assert quality.ocr_confusion_flags("3O days")


def test_quality_score_formula_and_gate():
    coverage = {"character_coverage": 1.0, "word_coverage": 1.0, "missing_words": []}
    clean = quality.quality_report(
        blocks=[], coverage=coverage,
        value_check={"found": [], "missing": []},
        issues=[{"code": "medium", "severity": "medium", "message": ""}],
    )
    assert clean["score"] == 95
    assert clean["needs_confirmation"] is False
    shortfall = quality.quality_report(
        blocks=[], coverage={"character_coverage": 0.9, "word_coverage": 1.0, "missing_words": []},
        value_check={"found": [], "missing": []}, issues=[],
    )
    assert shortfall["coverage_penalty"] == 7
    assert shortfall["score"] == 93
    blocked = quality.quality_report(
        blocks=[], coverage=coverage, value_check={"found": [], "missing": []},
        issues=[{"code": "value_missing", "severity": "low", "message": ""}],
    )
    assert blocked["score"] == 85
    assert blocked["needs_confirmation"] is True


def test_finalize_result_stamps_schema_and_is_deterministic():
    result = {
        "blocks": [
            {"type": "heading", "page": 1, "text": "Business permit"},
            {"type": "paragraph", "page": 1, "text": "Fee ₱100.00"},
            {"type": "table", "page": 1, "header": ["Fee"], "rows": [["₱100.00"]]},
        ],
    }
    first = quality.finalize_result(dict(result), source_format="pdf", source_text="Fee ₱100.00")
    second = quality.finalize_result(dict(result), source_format="pdf", source_text="Fee ₱100.00")
    assert first["schema_version"] == 2
    assert first["extractor_version"] == quality.EXTRACTOR_VERSION
    assert first["blocks"][0]["id"] == second["blocks"][0]["id"]
    assert first["quality"] == second["quality"]


def _result_from_pages(pages: dict[int, str]) -> dict:
    return {
        "blocks": [
            {"type": "paragraph", "page": page, "text": text}
            for page, text in sorted(pages.items())
        ]
    }


def _score_pages(pages: dict[int, str], secondary: dict[int, str] | None = None) -> dict:
    reader = secondary if secondary is not None else SECOND_READER_PAGES
    return quality.finalize_result(
        _result_from_pages(pages),
        source_format="pdf",
        source_text=" ".join(pages[page] for page in sorted(pages)),
        source_pages=pages,
        secondary_text=" ".join(reader[page] for page in sorted(reader)),
        secondary_pages=reader,
        ocr=False,
        dehyphenate=True,
        extractor="pymupdf+pdfplumber",
    )


def _adversarial_cases():
    dropped_amount = dict(SECOND_READER_PAGES)
    dropped_amount[1] = dropped_amount[1].replace("Application fee ₱150.00 due", "Application fee due")
    removed_block = dict(SECOND_READER_PAGES)
    removed_block[1] = removed_block[1].replace("Submit the application form and official receipt.", "")
    altered_number = dict(SECOND_READER_PAGES)
    altered_number[1] = altered_number[1].replace("₱150.00", "₱1S0.00")
    missing_page = {1: SECOND_READER_PAGES[1]}
    wrong_order = {1: " ".join(reversed(ORDERED_COLUMNS.split()))}
    return [
        ("dropped amount", dropped_amount, "value_missing"),
        ("removed block", removed_block, "coverage_below_min"),
        ("altered number", altered_number, "value_missing"),
        ("missing page", missing_page, "coverage_page_missing"),
        ("wrong column order", wrong_order, "reading_order_mismatch"),
    ]


def test_clean_second_reader_pages_score_full_marks():
    result = _score_pages(SECOND_READER_PAGES)
    assert result["quality"]["coverage"]["checked"] is True
    assert result["quality"]["score"] == 100
    assert result["needs_confirmation"] is False


@pytest.mark.parametrize("case,pages,expected_code", _adversarial_cases())
def test_adversarial_corruption_is_caught_and_blocks_confirmation(case, pages, expected_code):
    clean = _score_pages(SECOND_READER_PAGES)
    result = _score_pages(pages, {1: ORDERED_COLUMNS} if case == "wrong column order" else None)
    issue = next(item for item in result["issues"] if item["code"] == expected_code)
    assert result["quality"]["score"] < clean["quality"]["score"]
    assert issue["severity"] == "high"
    assert result["needs_confirmation"] is True
    if case == "missing page":
        missing = result["quality"]["coverage"]["missing_pages"]
        assert missing == [2]
        assert any(item["page"] == 2 and item["word_coverage"] == 0
                   for item in result["quality"]["coverage"]["per_page"])
