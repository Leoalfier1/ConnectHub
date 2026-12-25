from pathlib import Path

import pymupdf

FONT_CANDIDATES = (
    Path(r"C:\Windows\Fonts\segoeui.ttf"),
    Path(r"C:\Windows\Fonts\arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
)
MARKER = "Prototype sample · fictional values, not an official document"
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "sample_files"

SPECS = [
    {
        "filename": "PWD_ID_Guide_Sample.pdf",
        "service": "PWD ID Renewal",
        "office": "CSWDO",
        "office_detail": "City Social Welfare and Development Office (CSWDO)",
        "fee": "₱100 sample fee",
        "processing": "2 working days, sample",
        "issue_date": "17 Nov 2026",
        "validity": "17 Nov 2026–31 Dec 2026, sample",
        "requirements": "completed renewal form; expired PWD ID; one recent ID photo; valid identification",
        "conditions": "renewal only; new PWD ID applications use a different checklist",
        "sections": [
            (
                "How to renew",
                [
                    "Bring the completed renewal form to the CSWDO desk.",
                    "Attach the expired PWD ID and one recent ID photo.",
                    "Present valid identification for verification.",
                    "Pay the sample fee and keep the sample receipt.",
                ],
            ),
            (
                "Where to submit",
                [
                    "CSWDO, Dapitan City Hall (prototype location).",
                    "Submit on weekdays during office hours.",
                    "Bring original copies for verification.",
                ],
            ),
            (
                "Notes",
                [
                    "This is a prototype sample for interface and extraction testing.",
                    "All fees, dates and durations are fictional.",
                    "New PWD ID applications use a different checklist.",
                    "Replace this file with a verified source before publication.",
                ],
            ),
        ],
    },
    {
        "filename": "Barangay_Clearance_Guide_Sample.pdf",
        "service": "Barangay Clearance",
        "office": "Barangay Affairs Office",
        "office_detail": "Barangay Affairs Office, Dapitan City",
        "fee": "₱100 sample fee",
        "processing": None,
        "issue_date": "17 Nov 2026",
        "validity": "17 Nov 2026–31 Dec 2026, sample",
        "requirements": "completed clearance form; valid identification; sample barangay residence paper",
        "conditions": "local residents only; business clearances use a separate checklist",
        "sections": [
            (
                "How to apply",
                [
                    "Fill out the sample clearance form.",
                    "Bring valid identification and the listed residence paper.",
                    "Submit at the Barangay Affairs Office desk.",
                    "Pay the sample fee and keep the sample receipt.",
                ],
            ),
            (
                "Where to submit",
                [
                    "Barangay Affairs Office, Dapitan City (prototype location).",
                    "Submit on weekdays during office hours.",
                    "Bring original documents for verification.",
                ],
            ),
            (
                "Notes",
                [
                    "This is a prototype sample for interface and extraction testing.",
                    "No processing time is stated in this sample.",
                    "Business clearances use a separate checklist.",
                    "Replace this file with a verified source before publication.",
                ],
            ),
        ],
    },
    {
        "filename": "Sanitary_Permit_Guide_Sample.pdf",
        "service": "Sanitary Permit",
        "office": "City Health Office",
        "office_detail": "City Health Office, Dapitan City",
        "fee": "₱150 sample fee",
        "processing": "4 working days, sample",
        "issue_date": "17 Nov 2026",
        "validity": "17 Nov 2026–31 Dec 2026, sample",
        "requirements": "completed sanitary permit form; sample food safety seminar certificate; valid identification",
        "conditions": "food establishments only; renewal follows a different checklist in this prototype",
        "sections": [
            (
                "How to apply",
                [
                    "Complete the sample sanitary permit form.",
                    "Attach the sample food safety seminar certificate.",
                    "Bring valid identification for verification.",
                    "Pay the sample fee and keep the sample receipt.",
                ],
            ),
            (
                "Where to submit",
                [
                    "City Health Office, Dapitan City (prototype location).",
                    "Submit on weekdays during office hours.",
                    "Bring original documents for verification.",
                ],
            ),
            (
                "Notes",
                [
                    "This is a prototype sample for interface and extraction testing.",
                    "All fees, dates and durations are fictional.",
                    "Renewal follows a different checklist in this prototype.",
                    "Replace this file with a verified source before publication.",
                ],
            ),
        ],
    },
]


def find_font() -> Path:
    for candidate in FONT_CANDIDATES:
        if candidate.exists():
            return candidate
    raise SystemExit("No Unicode font was found. Install Segoe UI, Arial, or DejaVu Sans.")


def table_rows(spec: dict) -> list[tuple[str, str]]:
    rows = [
        ("Field", "Extracted value"),
        ("Service", spec["service"]),
        ("Office", spec["office"]),
        ("Sample fee", spec["fee"]),
    ]
    if spec["processing"]:
        rows.append(("Sample processing time", spec["processing"]))
    rows.extend(
        [
            ("Validity range", spec["validity"]),
            ("Sample issue date", spec["issue_date"]),
        ]
    )
    return rows


def add_first_line(page: pymupdf.Page, font_path: Path) -> None:
    page.insert_font(fontname="sample", fontfile=str(font_path))
    page.insert_text((48, 34), MARKER, fontname="sample", fontsize=9)


def add_bullets(page: pymupdf.Page, lines: list[str], start_y: float) -> float:
    y = start_y
    for line in lines:
        page.insert_textbox(
            pymupdf.Rect(48, y - 18, 548, y + 42),
            f"• {line}",
            fontname="sample",
            fontsize=10,
        )
        y += 56
    return y


def build_pdf(spec: dict, font_path: Path) -> bytes:
    document = pymupdf.open()
    for _ in range(3):
        add_first_line(document.new_page(), font_path)

    first = document.load_page(0)
    first.insert_text((48, 62), f"{spec['service'].upper()} APPLICANT GUIDE", fontname="sample", fontsize=17)
    first.insert_text((48, 88), f"Prototype sample | {spec['office']} | v1", fontname="sample", fontsize=9)

    labels = [
        f"Service: {spec['service']}",
        f"Requirements: {spec['requirements']}",
        f"Office: {spec['office']}",
        f"Sample fee: {spec['fee']}",
    ]
    if spec["processing"]:
        labels.append(f"Sample processing time: {spec['processing']}")
    labels.extend(
        [
            f"Conditions: {spec['conditions']}",
            f"Validity range: {spec['validity']}",
            f"Sample issue date: {spec['issue_date']}",
        ]
    )
    if first.insert_textbox(
        pymupdf.Rect(48, 108, 548, 232),
        "\n".join(labels),
        fontname="sample",
        fontsize=9,
        lineheight=1.25,
    ) < 0:
        raise SystemExit(f"Labelled lines do not fit on page 1 of {spec['filename']}.")

    rows = table_rows(spec)
    columns = (60, 300, 548)
    top = 242
    row_height = 30
    first.draw_rect(
        pymupdf.Rect(columns[0], top, columns[2], top + len(rows) * row_height),
        color=(0.35, 0.4, 0.45),
        width=0.8,
    )
    for index, (left_text, right_text) in enumerate(rows):
        y = top + index * row_height
        if index:
            first.draw_line((columns[0], y), (columns[2], y), color=(0.35, 0.4, 0.45), width=0.6)
        first.draw_line(
            (columns[1], y), (columns[1], y + row_height), color=(0.35, 0.4, 0.45), width=0.6
        )
        first.insert_text(
            (columns[0] + 8, y + 20),
            f"{left_text:<38} | {right_text}",
            fontname="sample",
            fontsize=9,
        )
    first.insert_text(
        (48, top + len(rows) * row_height + 22),
        "Sample source: fictional prototype; replace with a verified source before publication.",
        fontname="sample",
        fontsize=9,
    )

    second = document.load_page(1)
    second.insert_text((48, 62), spec["sections"][0][0].upper(), fontname="sample", fontsize=17)
    y = add_bullets(second, spec["sections"][0][1], 100)
    second.insert_text((48, y + 20), spec["sections"][1][0].upper(), fontname="sample", fontsize=17)
    add_bullets(second, spec["sections"][1][1], y + 60)

    third = document.load_page(2)
    third.insert_text((48, 62), spec["sections"][2][0].upper(), fontname="sample", fontsize=17)
    y = add_bullets(third, spec["sections"][2][1], 100)
    third.insert_text((48, y + 20), "SAMPLE VALUES RECAP", fontname="sample", fontsize=17)
    recap = [f"Sample fee: {spec['fee']}"]
    if spec["processing"]:
        recap.append(f"Sample processing time: {spec['processing']}")
    recap.append(f"Validity range: {spec['validity']}")
    for index, line in enumerate(recap):
        third.insert_text((48, y + 58 + index * 22), line, fontname="sample", fontsize=10)

    data = document.tobytes()
    document.close()
    return data


def verify(data: bytes, spec: dict) -> None:
    document = pymupdf.open(stream=data, filetype="pdf")
    try:
        if document.page_count != 3:
            raise SystemExit(f"Expected 3 pages, got {document.page_count}.")
        texts: list[str] = []
        for page in document:
            text = page.get_text()
            first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
            if first_line != MARKER:
                raise SystemExit(f"Missing prototype marker as first line in {spec['filename']}.")
            texts.append(text)
        text = "\n".join(texts)
        required = [
            "₱",
            spec["service"],
            spec["office"],
            "Sample fee:",
            "Conditions:",
            "Validity range:",
            "Sample issue date:",
        ]
        for value in required:
            if value not in text:
                raise SystemExit(f"Missing {value!r} in {spec['filename']}.")
        if spec["processing"]:
            if "Sample processing time:" not in text or spec["processing"] not in text:
                raise SystemExit(f"Missing processing time in {spec['filename']}.")
        elif "Sample processing time:" in text:
            raise SystemExit(f"Barangay sample must omit the processing time label.")
        if len([line for line in text.splitlines() if "|" in line]) < len(table_rows(spec)):
            raise SystemExit(f"Two-column table text was not found in {spec['filename']}.")
    finally:
        document.close()


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    font_path = find_font()
    for spec in SPECS:
        data = build_pdf(spec, font_path)
        verify(data, spec)
        path = OUTPUT_DIR / spec["filename"]
        path.write_bytes(data)
        print(f"Wrote {path} (3 pages, Unicode text verified).")


if __name__ == "__main__":
    main()
