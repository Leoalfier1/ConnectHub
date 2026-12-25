import io
import json

import pymupdf
import pytest
import pytesseract
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw
from pptx import Presentation

from app.admin.sources import extract as extract_module
from app.admin.sources import image_extract, ocr, pdf_extract, quality

GOLDEN_TEXT = (
    "DAPITAN CITY BUSINESS PERMIT OFFICE APPLICATION GUIDE. "
    "Application fee PHP 1,250.00 and surcharge 12.5% effective 2026-07-01. "
    "Processing takes 15 working days. Contact +63 917 555 0123. "
    "Reference BPC20260042 must be quoted at the counter. "
    "Submit the accomplishment report, the official receipt, and a valid identification card. "
    "Keep copies for inspection and present them when requested by the records officer."
)
OTHER_TEXT = (
    "Business operations may begin only after inspection and clearance. "
    "The office records all payments on the same working day and issues a receipt. "
    "Renewals are accepted thirty calendar days before expiration. "
    "Late submissions require an additional explanation letter. "
    "Applicants should bring original documents and two photocopies. "
    "Fees are subject to review by the city treasurer at any time."
)


def _lines(text: str, width: int = 78) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _fitz_page(page: pymupdf.Page, page_number: int) -> None:
    page.insert_text((235, 24), "DAPITAN CITY BUSINESS BULLETIN", fontsize=10, fontname="hebo")
    page.insert_text((235, 758), "DAPITAN CITY PUBLIC COPY", fontsize=8, fontname="helv")
    if page_number == 1:
        for index, line in enumerate(_lines(GOLDEN_TEXT, 60)[:5]):
            page.insert_text((40, 90 + index * 24), line, fontsize=9, fontname="helv")
        for index, line in enumerate(_lines(OTHER_TEXT, 55)[:5]):
            page.insert_text((340, 90 + index * 24), line, fontsize=9, fontname="helv")
        page.insert_text((40, 390), "1. Submit application form", fontsize=9, fontname="helv")
        page.insert_text((40, 414), "- Attach valid ID BPC20260042", fontsize=9, fontname="helv")
        page.insert_text((40, 438), "- Include proof of payment", fontsize=9, fontname="helv")
        page.insert_text((340, 520), "Fee | Amount", fontsize=9, fontname="helv")
        page.insert_text((340, 544), "Application fee | PHP 1,250.00", fontsize=9, fontname="helv")
        page.insert_text((340, 568), "Processing | 15 working days", fontsize=9, fontname="helv")
        return
    page.insert_text((40, 90), "Fee | Amount", fontsize=9, fontname="helv")
    page.insert_text((40, 114), "Permit issue | PHP 500.00", fontsize=9, fontname="helv")
    page.insert_text((40, 138), "Contact | +63 917 555 0123", fontsize=9, fontname="helv")
    page.insert_text((40, 180), "Table 1: Permit fee schedule", fontsize=9, fontname="helv")
    page.insert_text((40, 204), "Footnote 1) Fees are subject to review", fontsize=9, fontname="helv")
    for index, line in enumerate(_lines(OTHER_TEXT, 70)):
        page.insert_text((40, 300 + index * 24), line, fontsize=9, fontname="helv")


def make_golden_pdf() -> bytes:
    document = pymupdf.open()
    try:
        for page_number in (1, 2):
            _fitz_page(document.new_page(width=612, height=792), page_number)
        return document.tobytes()
    finally:
        document.close()


def make_golden_docx() -> bytes:
    document = Document()
    document.add_heading("Business Permit Guide", level=1)
    document.add_paragraph("1. Submit application form", style="List Number")
    document.add_paragraph("Attach valid ID BPC20260042", style="List Bullet 2")
    document.add_paragraph("Include proof of payment", style="List Bullet 2")
    document.add_paragraph(GOLDEN_TEXT)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Fee"
    table.rows[0].cells[1].text = "Amount"
    for label, value in (
        ("Application fee", "PHP 1,250.00"),
        ("Surcharge", "12.5%"),
        ("Processing", "15 working days"),
    ):
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = value
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def make_golden_xlsx() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Permit fees"
    sheet.append(["Field", "Value"])
    sheet.append(["Application fee", "PHP 1,250.00"])
    sheet.append(["Surcharge", "12.5%"])
    sheet.append(["Effective date", "2026-07-01"])
    sheet.append(["Processing", "15 working days"])
    sheet.append(["Contact", "+63 917 555 0123"])
    sheet.append(["Reference", "BPC20260042"])
    sheet.append(["Notes", GOLDEN_TEXT])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def make_golden_pptx() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Business Permit Guide"
    slide.placeholders[1].text = GOLDEN_TEXT
    output = io.BytesIO()
    presentation.save(output)
    return output.getvalue()


def make_golden_image() -> bytes:
    image = Image.new("RGB", (900, 420), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(
        [
            "OFFICE OF THE CITY CLERK",
            "Application reference BPC20260042",
            "Permit 1O2 fee PHP 1,250.00 paid on 2026-07-01",
            "Processing takes 15 working days",
            "Contact +63 917 555 0123",
            "Submit the accomplished application form",
            "Keep this receipt for your records",
            "Valid until 2027-07-01",
        ]
    ):
        draw.text((40, 30 + index * 45), line, fill="black")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _ocr_data(lines: list[str], top_offset: int = 0) -> dict:
    return {
        "text": lines,
        "left": [50] * len(lines),
        "top": [30 + top_offset + index * 30 for index in range(len(lines))],
        "width": [720] * len(lines),
        "height": [20] * len(lines),
        "conf": [94] * len(lines),
        "level": [5] * len(lines),
    }


def snapshot(result: dict) -> str:
    return json.dumps(
        {
            "blocks": result["blocks"],
            "page_furniture": result["page_furniture"],
            "quality": result["quality"],
            "extractor_version": result["extractor_version"],
        },
        ensure_ascii=False,
        sort_keys=True,
    )


def test_reading_order_is_deterministic_for_multicolumns() -> None:
    lines = [
        {"text": "left one", "bbox": [0, 0, 100, 10], "page": 1},
        {"text": "right one", "bbox": [300, 0, 400, 10], "page": 1},
        {"text": "left two", "bbox": [0, 20, 100, 30], "page": 1},
        {"text": "right two", "bbox": [300, 20, 400, 30], "page": 1},
    ]
    ordered = quality.reading_order(lines)
    assert [item["text"] for item in ordered] == ["left one", "left two", "right one", "right two"]
    assert [item["order"] for item in ordered] == [0, 1, 2, 3]


def test_golden_pdf_structure_integrity_and_determinism() -> None:
    result = pdf_extract.extract_pdf(make_golden_pdf())
    furniture_text = [item["text"] for item in result["page_furniture"]]
    assert "DAPITAN CITY BUSINESS BULLETIN" in furniture_text
    assert "DAPITAN CITY PUBLIC COPY" in furniture_text
    assert all("DAPITAN CITY BUSINESS BULLETIN" not in str(block.get("text") or "") for block in result["blocks"])

    tables = [block for block in result["blocks"] if block["type"] == "table"]
    assert len(tables) == 1
    table = tables[0]
    assert table["continued_to"] == 2
    assert table["header"] == ["Fee", "Amount"]
    assert any("Application fee" in cell for row in table["cells"] for cell in [row[0]["text"]])
    assert any("Contact" in cell for row in table["cells"] for cell in [row[0]["text"]])

    lists = [block for block in result["blocks"] if block["type"] == "list_item"]
    assert any("Submit application form" in block["text"] for block in lists)
    assert any(block.get("marker") for block in lists)

    assert any(block["type"] == "caption" for block in result["blocks"])
    assert any(block["type"] == "footnote" for block in result["blocks"])

    report = result["quality"]
    assert report["coverage"]["checked"] is True
    assert report["coverage"]["word_coverage"] >= 0.8
    assert report["value_check"]["missing"] == []
    assert not any(item["code"] == "table_shape_mismatch" for item in result["issues"])

    assert result["schema_version"] == 2
    assert result["extractor_version"] == quality.EXTRACTOR_VERSION
    assert snapshot(result) == snapshot(pdf_extract.extract_pdf(make_golden_pdf()))


@pytest.mark.parametrize(
    "source_format,factory",
    [
        ("docx", make_golden_docx),
        ("xlsx", make_golden_xlsx),
        ("pptx", make_golden_pptx),
    ],
)
def test_office_golden_corpus_xml_cross_check(source_format: str, factory) -> None:
    result = extract_module.extract_source(factory(), {"format": source_format}, filename=f"golden.{source_format}")
    report = result["quality"]
    assert report["coverage"]["checked"] is True
    assert report["coverage"]["label"] == "second_reader"
    assert report["coverage"]["word_coverage"] >= 0.7
    assert report["value_check"]["missing"] == []
    assert not any(item["code"] == "table_shape_mismatch" for item in result["issues"])
    assert result["schema_version"] == 2
    assert result["extractor_version"] == quality.EXTRACTOR_VERSION


def test_docx_golden_corpus_preserves_nested_lists() -> None:
    result = extract_module.extract_source(make_golden_docx(), {"format": "docx"}, filename="golden.docx")
    items = [block for block in result["blocks"] if block["type"] == "list_item"]
    first = next(item for item in items if "Submit application form" in item["text"])
    nested = next(item for item in items if "valid ID" in item["text"])
    assert first["ordered"] is True
    assert first["marker"] == "1."
    assert nested["ordered"] is False
    assert nested["marker"] == "•"
    assert nested["level"] == 2


def test_image_golden_corpus_flags_ocr_confusion(monkeypatch) -> None:
    primary_lines = _ocr_data(
        [
            "OFFICE OF THE CITY CLERK",
            "Application reference BPC20260042",
            "Permit 1O2 fee PHP 1,250.00 paid on 2026-07-01",
            "Processing takes 15 working days",
            "Contact +63 917 555 0123",
            "Submit the accomplished application form",
            "Keep this receipt for your records",
            "Valid until 2027-07-01",
        ]
    )
    secondary_lines = _ocr_data(primary_lines["text"], top_offset=2)

    def fake_image_to_data(image, lang=None, config="", output_type=None, timeout=None):
        return secondary_lines if "--psm 6" in str(config) else primary_lines

    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "language_string", lambda: "eng")
    monkeypatch.setattr(pytesseract, "image_to_data", fake_image_to_data)

    result = image_extract.extract_image(make_golden_image(), "golden.png")
    assert result["ocr_used"] is True
    assert result["quality"]["coverage"]["checked"] is True
    assert result["quality"]["coverage"]["label"] == "second_reader"
    confusion = next(item for item in result["issues"] if item["code"] == "ocr_confusion_risk")
    assert "1O2" in confusion["values"]
    assert result["schema_version"] == 2
    assert result["extractor_version"] == quality.EXTRACTOR_VERSION
