import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.sarec import field_specs
from app.sarec import fields as sarec_fields
from app.sarec.assessment import assess_field
from app.sarec.field_specs import FIELD_ORDER
from app.sarec.retrieval import retrieve_for_field
from app.services import repository
from app.services.document_evidence import select_service_evidence


def _service_label(service: dict) -> str:
    localized = sarec_fields.localized_value(service.get("name_i18n"))
    return sarec_fields.collapse(localized or service.get("name") or "unknown")


def _find_service(name: str) -> dict | None:
    needle = sarec_fields.normalize(name)
    services = repository.get_services()
    exact = [
        service
        for service in services
        if needle == sarec_fields.normalize(_service_label(service))
        or needle == sarec_fields.normalize(service.get("name"))
    ]
    if exact:
        return exact[0]
    return next(
        (
            service
            for service in services
            if needle in sarec_fields.normalize(_service_label(service))
            or needle in sarec_fields.normalize(service.get("name"))
        ),
        None,
    )


def _display(value: Any, limit: int = 70) -> str:
    text = sarec_fields.collapse(value)
    return text if len(text) <= limit else f"{text[:limit]}..."


def check_service(name: str) -> int:
    service = _find_service(name)
    if service is None:
        print(f"Service not found: {name}")
        return 2

    service_id = str(service["id"])
    label = _service_label(service)
    evidence = select_service_evidence(service_id)
    document = evidence.document
    candidates = evidence.candidates
    chunk_count = repository.count_approved_chunks(service_id)
    vector_count = repository.count_embedded_chunks_for_service(service_id)
    vector_label = "unavailable" if vector_count is None else vector_count

    print(f"Service: {label} ({service_id})")
    if document is None:
        print("Published document: <none>")
    else:
        print(
            f"Published document: {_display(document.get('title'), 90)} ({document['id']})"
        )
    print(f"Chunks: {chunk_count} Vectors: {vector_label}")
    print(f"{'Field':18} {'Status':10} {'Reason':28} Candidate")
    print("-" * 100)

    required = service.get("required_fields")
    fields_to_check = [str(field) for field in required] if isinstance(required, (list, tuple)) and required else list(FIELD_ORDER)
    unsupported: list[str] = []
    for field in fields_to_check:
        if document is None:
            outcome = {
                "status": "missing",
                "reason": "no_approved_documents",
            }
        else:
            question = f"What are the {field.replace('_', ' ')} for {label}?"
            passages = retrieve_for_field(
                service,
                field,
                field_specs.top_k_round2(),
                question=question,
            )
            outcome = assess_field(field, passages, candidates.get(field))
        status = str(outcome["status"])
        reason = str(outcome["reason"])
        if status != "supported":
            unsupported.append(field)
        print(
            f"{field:18} {status:10} {reason:28} {_display(candidates.get(field))}"
        )

    if unsupported:
        print(f"Unsupported fields: {', '.join(unsupported)}")
        return 1
    print("All required fields supported.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check whether a published service can answer every required field.")
    parser.add_argument("service", help="Service name or a unique part of it")
    args = parser.parse_args(argv)
    return check_service(args.service)


if __name__ == "__main__":
    raise SystemExit(main())
