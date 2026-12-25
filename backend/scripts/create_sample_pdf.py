import io
from pathlib import Path

import pymupdf
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation

FONT_CANDIDATES = (
    Path(r"C:\Windows\Fonts\segoeui.ttf"),
    Path(r"C:\Windows\Fonts\arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
)
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "sample_files"

SAMPLE_TEXT = (
    "Prototype sample from the Licensing & Permits Division. New business permit requirements "
    "and conditions for applicants. Requirements include a completed application form, business "
    "registration, barangay clearance, and valid identification. Processing continues after the "
    "complete submission has been checked."
)
SAMPLE_ROWS = (
    ("Field", "Extracted value"),
    ("Sample base fee", "₱500 — example only"),
    ("Sample processing time", "3 working days after complete submission"),
    ("Sample validity", "17 Nov–31 Dec 2026"),
    ("Requirements", SAMPLE_TEXT),
    ("Conditions", SAMPLE_TEXT),
)
SAMPLE_LINES = (
    "Complete the application form and attach the listed requirements.",
    "Submit the application to the Licensing & Permits Division.",
    "Pay the assessed fee and keep the official receipt.",
    "Renewal applications follow a separate checklist.",
)


def find_font() -> Path:
    for candidate in FONT_CANDIDATES:
        if candidate.exists():
            return candidate
    raise SystemExit("No Unicode font was found. Install Segoe UI, Arial, or DejaVu Sans.")


def build_pdf() -> bytes:
    font = find_font()
    document = pymupdf.open()
    for _ in range(4):
        page = document.new_page()
        page.insert_font(fontname="sample", fontfile=str(font))

    first = document.load_page(0)
    first.insert_text((48, 56), "BUSINESS PERMIT APPLICANT GUIDE", fontname="sample", fontsize=17)
    first.insert_text((48, 82), "Prototype sample | Licensing & Permits Division | v2", fontname="sample", fontsize=9)
    first.insert_textbox(
        pymupdf.Rect(48, 102, 548, 180),
        f"Service: New business permit\n{SAMPLE_TEXT}",
        fontname="sample",
        fontsize=10,
    )

    columns = (60, 250, 548)
    top = 196
    row_height = 34
    for index, row in enumerate(SAMPLE_ROWS[:4]):
        y = top + index * row_height
        first.draw_rect(pymupdf.Rect(columns[0], y, columns[2], y + row_height), color=(0.35, 0.4, 0.45), width=0.8)
        first.draw_line((columns[1], y), (columns[1], y + row_height), color=(0.35, 0.4, 0.45), width=0.8)
        first.insert_text((columns[0] + 8, y + 21), row[0], fontname="sample", fontsize=9)
        first.insert_text((columns[1] + 8, y + 21), row[1], fontname="sample", fontsize=9)

    first.insert_text((48, 348), "Sample issue date: 17 Nov 2026", fontname="sample", fontsize=10)
    first.insert_textbox(
        pymupdf.Rect(48, 370, 548, 430),
        "Source: https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/\nTODO: replace with the official source before publication.",
        fontname="sample",
        fontsize=9,
    )

    sections = (
        ("How to apply", SAMPLE_LINES[:3]),
        ("Where to submit", SAMPLE_LINES[:3]),
        ("Notes", (*SAMPLE_LINES[3:], SAMPLE_TEXT)),
    )
    for page_index, (heading, body) in enumerate(sections, start=1):
        page = document.load_page(page_index)
        page.insert_text((48, 58), heading, fontname="sample", fontsize=17)
        y = 98
        for line in body:
            page.insert_textbox(
                pymupdf.Rect(48, y - 18, 548, y + 62),
                f"• {line}",
                fontname="sample",
                fontsize=10,
            )
            y += 72

    data = document.tobytes()
    document.close()
    return data


def build_docx() -> bytes:
    document = Document()
    document.add_heading("BUSINESS PERMIT APPLICANT GUIDE", level=1)
    document.add_paragraph(SAMPLE_TEXT)
    document.add_heading("How to apply", level=2)
    for line in SAMPLE_LINES:
        document.add_paragraph(line, style="List Bullet")
    table = document.add_table(rows=0, cols=2)
    for field, value in SAMPLE_ROWS:
        cells = table.add_row().cells
        cells[0].text = field
        cells[1].text = value
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def build_xlsx() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sample fees"
    for row in SAMPLE_ROWS:
        sheet.append(row)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def build_pptx() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "BUSINESS PERMIT APPLICANT GUIDE"
    slide.placeholders[1].text = "\n".join((SAMPLE_TEXT, *SAMPLE_LINES))
    output = io.BytesIO()
    presentation.save(output)
    return output.getvalue()


def build_png() -> bytes:
    font_path = find_font()
    image = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(image)
    heading = ImageFont.truetype(str(font_path), 44)
    body = ImageFont.truetype(str(font_path), 26)
    draw.text((80, 80), "BUSINESS PERMIT APPLICANT GUIDE", fill="black", font=heading)
    y = 160
    for line in (SAMPLE_TEXT, *SAMPLE_LINES):
        words = line.split()
        wrapped = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if len(candidate) > 58:
                wrapped.append(current)
                current = word
            else:
                current = candidate
        if current:
            wrapped.append(current)
        for wrapped_line in wrapped:
            draw.text((80, y), wrapped_line, fill="black", font=body)
            y += 42
        y += 18
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def build_text_files() -> dict[str, bytes]:
    lines = (
        "BUSINESS PERMIT APPLICANT GUIDE",
        f"Prototype sample | Licensing & Permits Division | v2\n{SAMPLE_TEXT}",
        *SAMPLE_LINES,
    )
    html = (
        "<!doctype html><html><head><title>BUSINESS PERMIT APPLICANT GUIDE</title></head>"
        "<body><main><h1>BUSINESS PERMIT APPLICANT GUIDE</h1>"
        f"<p>{SAMPLE_TEXT}</p>"
        f"<ul>{''.join(f'<li>{line}</li>' for line in SAMPLE_LINES)}</ul>"
        "</main></body></html>"
    )
    markdown = "# BUSINESS PERMIT APPLICANT GUIDE\n\n" + SAMPLE_TEXT + "\n\n" + "\n".join(
        f"- {line}" for line in SAMPLE_LINES
    )
    rtf = "{\\rtf1\\ansi BUSINESS PERMIT APPLICANT GUIDE " + SAMPLE_TEXT + "}"
    return {
        "Business_Permit_Guide_v2.txt": "\n".join(lines).encode("utf-8"),
        "Business_Permit_Guide_v2.md": markdown.encode("utf-8"),
        "Business_Permit_Guide_v2.html": html.encode("utf-8"),
        "Business_Permit_Guide_v2.rtf": rtf.encode("ascii", "replace"),
        "Business_Permit_Fees_v2.csv": "\n".join(",".join(f'"{cell}"' for cell in row) for row in SAMPLE_ROWS).encode("utf-8"),
    }


def verify_pdf(data: bytes) -> None:
    document = pymupdf.open(stream=data, filetype="pdf")
    try:
        if document.page_count != 4:
            raise SystemExit(f"Expected 4 pages, got {document.page_count}.")
        text = "\n".join(page.get_text() for page in document)
        if "₱500" not in text:
            raise SystemExit("The peso sign was not embedded in the generated PDF.")
        if "Prototype sample" not in text:
            raise SystemExit("The prototype sample marker was not found.")
    finally:
        document.close()


def verify_docx(data: bytes) -> None:
    document = Document(io.BytesIO(data))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    if "BUSINESS PERMIT APPLICANT GUIDE" not in text or not document.tables:
        raise SystemExit("The generated DOCX is missing headings or its table.")


def verify_xlsx(data: bytes) -> None:
    from openpyxl import load_workbook

    loaded = load_workbook(io.BytesIO(data))
    values = [str(cell.value or "") for row in loaded.active.iter_rows() for cell in row]
    if "Sample base fee" not in values:
        raise SystemExit("The generated XLSX is missing the fee row.")


def verify_pptx(data: bytes) -> None:
    presentation = Presentation(io.BytesIO(data))
    text = "\n".join(shape.text for slide in presentation.slides for shape in slide.shapes if shape.has_text_frame)
    if "BUSINESS PERMIT APPLICANT GUIDE" not in text:
        raise SystemExit("The generated PPTX is missing its title.")


def verify_png(data: bytes) -> None:
    with Image.open(io.BytesIO(data)) as image:
        if image.format != "PNG" or image.size != (1200, 1600):
            raise SystemExit("The generated PNG has an unexpected size or format.")


def verify_text(data: bytes) -> None:
    text = data.decode("utf-8", "replace")
    if "BUSINESS PERMIT APPLICANT GUIDE" not in text and "Sample base fee" not in text:
        raise SystemExit("The generated text file is missing its title.")


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    files: dict[str, bytes] = {
        "Business_Permit_Guide_v2.pdf": build_pdf(),
        "Business_Permit_Guide_v2.docx": build_docx(),
        "Business_Permit_Fees_v2.xlsx": build_xlsx(),
        "Business_Permit_Slides_v2.pptx": build_pptx(),
        "Business_Permit_Scanned_Page_v2.png": build_png(),
        **build_text_files(),
    }
    for name, data in files.items():
        if name.endswith(".pdf"):
            verify_pdf(data)
        elif name.endswith(".docx"):
            verify_docx(data)
        elif name.endswith(".xlsx"):
            verify_xlsx(data)
        elif name.endswith(".pptx"):
            verify_pptx(data)
        elif name.endswith(".png"):
            verify_png(data)
        else:
            verify_text(data)
        (OUTPUT_DIR / name).write_bytes(data)
    print(f"Wrote {len(files)} sample files to {OUTPUT_DIR}.")


if __name__ == "__main__":
    main()
