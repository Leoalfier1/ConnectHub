import unicodedata

from app.admin.sources.clean_text import build_clean_text
from app.admin.sources.quality import upgrade_blocks


def sample_blocks():
    return upgrade_blocks(
        [
            {"type": "heading", "page": 1, "text": "BUSINESS PERMIT APPLICANT GUIDE"},
            {
                "type": "table",
                "page": 1,
                "header": ["Field", "Extracted value"],
                "rows": [
                    ["Fee", "₱1,250.00"],
                    ["Processing time", "3 working days"],
                    ["Validity", "17 Nov–31 Dec 2026"],
                ],
            },
            {
                "type": "list_item",
                "page": 1,
                "text": "Valid identification",
                "marker": "•",
                "level": 1,
            },
            {"type": "footnote", "page": 1, "text": "Note 1: Barangay Clearance"},
            {"type": "paragraph", "page": 1, "text": "Page footer repeated"},
        ]
    )


def test_clean_text_is_deterministic():
    first = build_clean_text(sample_blocks(), [{"text": "Page footer repeated", "pages": [1]}])
    second = build_clean_text(sample_blocks(), [{"text": "Page footer repeated", "pages": [1]}])
    assert first == second
    assert first["text_sha256"] == second["text_sha256"]
    assert len(first["text_sha256"]) == 64


def test_furniture_excluded_and_footnote_kept_separate():
    result = build_clean_text(sample_blocks(), [{"text": "Page footer repeated", "pages": [1]}])
    assert "Page footer repeated" not in result["text"]
    assert result["normalisation_report"]["removed_furniture"] == 1
    footnotes = [block for block in result["blocks"] if block["type"] == "footnote"]
    assert len(footnotes) == 1
    assert "Note 1: Barangay Clearance" in result["text"]


def test_tables_flatten_with_header_labels_and_numbers_untouched():
    result = build_clean_text(sample_blocks(), [])
    assert "Field: Fee | Extracted value: ₱1,250.00" in result["text"]
    assert "Field: Validity | Extracted value: 17 Nov–31 Dec 2026" in result["text"]
    assert result["normalisation_report"]["flattened_tables"] == 1
    assert "₱1,250.00" in result["text"]
    assert "17 Nov–31 Dec 2026" in result["text"]


def test_offsets_are_stable_per_block():
    result = build_clean_text(sample_blocks(), [])
    for block in result["blocks"]:
        assert result["text"][block["offset_start"]:block["offset_end"]] == block["text"]
    starts = [block["offset_start"] for block in result["blocks"]]
    assert starts == sorted(starts)


def test_nfc_and_list_markers():
    raw = [
        {
            "type": "list_item",
            "page": 1,
            "text": "Café requirement",
            "marker": "1.",
            "ordered": True,
        },
        {"type": "paragraph", "page": 1, "text": "cafe\u0301"},
    ]
    blocks = upgrade_blocks(raw)
    result = build_clean_text(blocks, [])
    assert unicodedata.normalize("NFC", "Café requirement") in result["text"]
    assert result["text"].count("1. Café requirement") == 1


def test_dehyphenation_only_when_flagged():
    blocks = upgrade_blocks(
        [{"type": "paragraph", "page": 1, "text": "applica-\ntion deadline"}],
        dehyphenate=False,
    )
    plain = build_clean_text(blocks, [])
    joined = build_clean_text(blocks, [], dehyphenate=True)
    assert "applica- tion" in plain["text"]
    assert "application" in joined["text"]
    assert joined["normalisation_report"]["joined_hyphenations"] == 1
    assert plain["normalisation_report"]["joined_hyphenations"] == 0
