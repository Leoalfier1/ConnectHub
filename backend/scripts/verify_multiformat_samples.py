import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.admin.sources import detect, extract, ocr

SAMPLE_DIR = ROOT / "sample_files"
BLOCK_TYPES = {"heading", "paragraph", "list_item", "table"}


def verify_blocks(result: dict) -> None:
    blocks = result.get("blocks") or []
    if not blocks:
        raise SystemExit("Extraction produced no blocks.")
    for block in blocks:
        if block.get("type") not in BLOCK_TYPES:
            raise SystemExit(f"Unexpected block type: {block.get('type')}")
        page = block.get("page")
        if not isinstance(page, int) or page < 1:
            raise SystemExit("A block has an invalid page number.")
        if block["type"] == "table":
            if not isinstance(block.get("header"), list) or not isinstance(block.get("rows"), list):
                raise SystemExit("A table block has an invalid shape.")
        elif not isinstance(block.get("text"), str):
            raise SystemExit("A text block has invalid text.")


def main() -> None:
    if not SAMPLE_DIR.is_dir():
        raise SystemExit(f"Sample directory not found: {SAMPLE_DIR}")

    files = sorted(path for path in SAMPLE_DIR.iterdir() if path.is_file())
    if not files:
        raise SystemExit(f"No sample files found in {SAMPLE_DIR}")

    checked = 0
    skipped: list[str] = []
    for path in files:
        data = path.read_bytes()
        detected = detect.detect_format(data)
        if detected["format"] in extract.IMAGE_FORMATS and not ocr.available():
            skipped.append(path.name)
            continue
        result = extract.extract_source(data, detected, path.name)
        verify_blocks(result)
        checked += 1
        print(
            f"OK {path.name}: {detected['format']} · "
            f"{len(result['blocks'])} blocks · {result['page_count']} pages"
        )

    print(f"Verified {checked} sample files.")
    if skipped:
        print("Skipped OCR files: " + ", ".join(skipped))


if __name__ == "__main__":
    main()
