import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.sarec.assessment import assess_field
from app.sarec.field_specs import FIELD_ORDER, settings_snapshot
from app.sarec.mapping import map_question
from app.sarec.retrieval import retrieve_for_field
from app.services.document_evidence import select_service_evidence
from app.services.repository import get_services


def _required_fields(service: dict) -> list[str]:
    fields = service.get("required_fields")
    if isinstance(fields, (list, tuple)) and fields:
        return [str(field) for field in fields]
    return list(FIELD_ORDER)


def main() -> None:
    path = ROOT / "eval" / "dev_questions.csv"
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    services = get_services()
    if not services:
        print("No services available; seed services before running this evaluation.")
        return

    print("Thresholds:", settings_snapshot())
    mapped = 0

    for index, row in enumerate(rows, start=1):
        question = str(row.get("question") or "")
        language = str(row.get("language") or "en")
        mapping = map_question(question, language, services)
        service_id = str(mapping.get("service_id") or "") or None
        service = next(
            (item for item in services if str(item.get("id") or "") == service_id),
            None,
        )
        if service is None:
            continue

        mapped += 1
        candidates = select_service_evidence(str(service["id"])).candidates
        print(f"\nQuestion {index} ({language}) -> {service.get('name', '')}")
        for field in _required_fields(service):
            passages = retrieve_for_field(service, field, question=question)
            outcome = assess_field(field, passages, candidates.get(field))
            print(
                f"  {field}: similarity={float(outcome['similarity']):.3f} "
                f"status={outcome['status']} coverage={float(outcome['coverage']):.3f} "
                f"reason={outcome['reason']}"
            )

    if mapped == 0:
        print("No dev questions mapped to a service.")


if __name__ == "__main__":
    main()
