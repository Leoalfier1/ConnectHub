import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.language import detect_language  # noqa: E402

LANGUAGES = ("ceb", "fil", "en")
DEFAULT_CSV = Path(__file__).with_name("dev_questions.csv")


def load_rows(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            question = (row.get("question") or "").strip()
            language = (row.get("language") or "").strip().casefold()
            if question and language in LANGUAGES:
                yield (row.get("id") or "").strip(), question, language


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate language identification on a labelled dev set.")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="CSV with id, question, language columns")
    args = parser.parse_args()

    rows = list(load_rows(args.csv))
    if not rows:
        print(f"No usable rows found in {args.csv}")
        return

    confusion = {actual: Counter() for actual in LANGUAGES}
    methods: Counter[str] = Counter()
    row_methods: list[tuple[str, str, str, str]] = []
    for row_id, question, actual in rows:
        detection = detect_language(question, "en")
        confusion[actual][detection["language"]] += 1
        methods[detection["method"]] += 1
        row_methods.append((row_id, actual, detection["language"], detection["method"]))

    print(f"Language identification: {len(rows)} questions from {args.csv.name}")
    for actual in LANGUAGES:
        total = sum(confusion[actual].values())
        correct = confusion[actual][actual]
        rate = correct / total if total else 0.0
        print(f"  {actual}: {correct}/{total} = {rate:.3f}")

    print("\nConfusion matrix (rows = actual, columns = predicted)")
    print(f"{'':>9}" + "".join(f"{predicted:>8}" for predicted in LANGUAGES))
    for actual in LANGUAGES:
        print(f"{actual:>9}" + "".join(f"{confusion[actual][predicted]:>8}" for predicted in LANGUAGES))

    print("\nRows (id, actual, predicted, method):")
    for row_id, actual, predicted, method in row_methods:
        marker = "" if actual == predicted else "  <-- mismatch"
        print(f"  {row_id or '-':>8} {actual:>4} {predicted:>4} {method:<16}{marker}")

    print("\nMethods: " + ", ".join(f"{name}={count}" for name, count in sorted(methods.items())))
    if methods["heuristic"] or methods["ui_language"]:
        print("Note: model output was unavailable for some rows; see LANGUAGE_* settings in backend/.env.example.")


if __name__ == "__main__":
    main()
