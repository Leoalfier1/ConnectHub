from pathlib import Path

import fitz

FONT_CANDIDATES = (
    Path(r"C:\Windows\Fonts\segoeui.ttf"),
    Path(r"C:\Windows\Fonts\arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
)
OUTPUT = Path(__file__).resolve().parents[1] / "sample_files" / "Business_Permit_Guide_v2.pdf"


def find_font() -> Path:
    for candidate in FONT_CANDIDATES:
        if candidate.exists():
            return candidate
    raise SystemExit("No Unicode font was found. Install Segoe UI, Arial, or DejaVu Sans.")


def build_pdf() -> bytes:
    font = find_font()
    document = fitz.open()
    for _ in range(4):
        page = document.new_page()
        page.insert_font(fontname="sample", fontfile=str(font))

    first = document.load_page(0)
    first.insert_text((48, 56), "BUSINESS PERMIT APPLICANT GUIDE", fontname="sample", fontsize=17)
    first.insert_text((48, 82), "Prototype sample | Licensing & Permits Division | v2", fontname="sample", fontsize=9)
    first.insert_textbox(
        fitz.Rect(48, 102, 548, 180),
        "Service: New business permit\nRequirements: completed application form; business registration; barangay clearance; valid identification.\nConditions: new sole proprietorship only; renewal requirements differ.",
        fontname="sample",
        fontsize=10,
    )

    columns = (60, 250, 548)
    rows = (
        ("Field", "Extracted value"),
        ("Sample base fee", "₱500 — example only"),
        ("Sample processing time", "3 working days after complete submission"),
        ("Sample validity", "17 Nov–31 Dec 2026"),
    )
    top = 196
    row_height = 34
    for index, row in enumerate(rows):
        y = top + index * row_height
        first.draw_rect(fitz.Rect(columns[0], y, columns[2], y + row_height), color=(0.35, 0.4, 0.45), width=0.8)
        first.draw_line((columns[1], y), (columns[1], y + row_height), color=(0.35, 0.4, 0.45), width=0.8)
        first.insert_text((columns[0] + 8, y + 21), row[0], fontname="sample", fontsize=9)
        first.insert_text((columns[1] + 8, y + 21), row[1], fontname="sample", fontsize=9)

    first.insert_text((48, 348), "Sample issue date: 17 Nov 2026", fontname="sample", fontsize=10)
    first.insert_textbox(
        fitz.Rect(48, 370, 548, 430),
        "Source: https://dapitancity.gov.ph/electronic-business-one-stop-shop-e-boss/\nTODO: replace with the official source before publication.",
        fontname="sample",
        fontsize=9,
    )

    sections = (
        (
            "How to apply",
            [
                "Complete the application form and attach the listed requirements.",
                "Submit the application to the Licensing & Permits Division.",
                "Pay the assessed fee and keep the official receipt.",
            ],
        ),
        (
            "Where to submit",
            [
                "Licensing & Permits Division, Dapitan City Hall.",
                "Submit during office hours on weekdays.",
                "Bring original copies for verification.",
            ],
        ),
        (
            "Notes",
            [
                "This is a prototype sample for interface and extraction testing.",
                "Fees and dates are illustrations only and must be verified before publication.",
                "Renewal applications follow a separate checklist.",
            ],
        ),
    )
    for page_index, (heading, body) in enumerate(sections, start=1):
        page = document.load_page(page_index)
        page.insert_text((48, 58), heading, fontname="sample", fontsize=17)
        y = 98
        for line in body:
            page.insert_textbox(
                fitz.Rect(48, y - 18, 548, y + 42),
                f"• {line}",
                fontname="sample",
                fontsize=10,
            )
            y += 54

    data = document.tobytes()
    document.close()
    return data


def verify(data: bytes) -> None:
    document = fitz.open(stream=data, filetype="pdf")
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


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    data = build_pdf()
    verify(data)
    OUTPUT.write_bytes(data)
    print(f"Wrote {OUTPUT} (4 pages, Unicode text verified).")


if __name__ == "__main__":
    main()
