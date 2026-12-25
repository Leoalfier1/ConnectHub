import csv
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.sarec.mapping import map_question
from app.services.repository import get_services


def resolve_expected(expected: str, services: list[dict]) -> str | None:
    needle = expected.strip().casefold()
    if not needle:
        return None
    for service in services:
        candidates = [str(service.get("name") or "")]
        names = service.get("name_i18n")
        if isinstance(names, dict):
            candidates.extend(str(value) for value in names.values())
        keywords = service.get("keywords")
        if isinstance(keywords, list):
            candidates.extend(str(keyword) for keyword in keywords)
        if any(needle == value.casefold() or needle in value.casefold() for value in candidates):
            return str(service["id"])
    return expected.strip()


def main() -> None:
    path = ROOT / "eval" / "dev_questions.csv"
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    services = get_services()
    if not services:
        print("No services available; seed services before running this evaluation.")
        return

    languages: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    methods: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    total = [0, 0]

    for row in rows:
        language = str(row.get("language") or "en")
        expected = resolve_expected(str(row.get("expected_service") or ""), services)
        result = map_question(str(row.get("question") or ""), language, services)
        correct = (result.get("service_id") or None) == expected
        total[0] += 1
        total[1] += int(correct)
        languages[language][0] += 1
        languages[language][1] += int(correct)
        method = str(result.get("method") or "none")
        methods[method][0] += 1
        methods[method][1] += int(correct)

    print(f"Overall: {total[1]}/{total[0]} correct")
    print("By language:")
    for language in sorted(languages):
        count, correct = languages[language]
        print(f"  {language}: {correct}/{count}")
    print("By method:")
    for method in sorted(methods):
        count, correct = methods[method]
        print(f"  {method}: {correct}/{count}")


if __name__ == "__main__":
    main()
