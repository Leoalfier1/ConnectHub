# Text Extraction & Structure Preservation Acceptance Criteria

## Block schema v2

- Every extraction result carries a top-level `"schema_version": 2` marker.
- Every block has a stable `id`, deterministic `order`, `page`, and `source` object with `bbox`, `extractor`, `ocr`, and `confidence`.
- Table blocks carry `cells` (`text`, `rowspan`, `colspan`, `is_header`), `row_count`, `col_count`, `header_rows`, and `continued_from` / `continued_to`.
- List blocks carry `marker`, `level`, and `ordered`.
- Heading blocks carry `level` in the range 1–6.
- Footnote and caption block types are supported.
- Legacy (schema v1) blocks remain loadable and are upgraded in memory without losing text.

## Quality model

- Text is normalised with Unicode NFC, ligature expansion, soft-hyphen removal, zero-width character removal, and NBSP-to-space conversion.
- Dehyphenation is controlled by an explicit flag and must never alter numbers, currency values, dashes, or other significant punctuation.
- Quality starts at `100`.
- Each high-severity issue subtracts `15`; medium subtracts `5`; low subtracts `1`.
- Coverage shortfall subtracts `100 * shortfall`, capped at `30`, where shortfall is the amount by which character or word coverage falls below the applicable minimum.
- `QUALITY_MIN_COVERAGE = 0.97`; OCR uses `QUALITY_MIN_OCR_COVERAGE = 0.90`.
- `QUALITY_MIN_SCORE = 85`.
- A high-severity issue or a score below `QUALITY_MIN_SCORE` sets `needs_confirmation`.
- Results include a quality report with scores, coverage ratios, missing words, and an issues list with stable issue codes and severities.

## Extraction integrity

- Multi-column PDFs use deterministic reading order.
- Repeated running headers and footers are removed from body blocks and retained as `page_furniture`.
- Table shape verification and cross-page table continuation are deterministic.
- Nested lists preserve marker, level, and ordered state.
- Second-reader cross-checks compare pdfplumber with PyMuPDF, OCR with a second page-segmentation mode, and Office formats with raw XML text, reporting character/word coverage and missing words.
- Currency, percent, dates, durations, phone numbers, and ID-like tokens found in source content must appear in extracted text.
- OCR digit/letter confusion risks are flagged.
- Every extractor stamps a deterministic `extractor_version`; identical inputs and configuration produce byte-identical blocks and quality output across runs and restarts.

## Confirmation and editing

- Any active administrator may confirm extraction quality; confirmation records the confirming administrator's display name.
- Confirmation is refused while blocking issues remain unless each acknowledged issue code is explicitly acknowledged.
- Edits advance the extraction revision, record the editor, and invalidate downstream fingerprints.
