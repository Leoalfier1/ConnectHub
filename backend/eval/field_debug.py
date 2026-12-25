import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.sarec.assessment import assess_field
from app.sarec.field_specs import FIELD_ORDER, settings_snapshot
from app.sarec.mapping import map_question
from app.sarec.retrieval import retrieve_for_field
from app.services.document_evidence import select_service_evidence
from app.services.language import detect_language
from app.services.repository import get_services


def _collapse(value: object) -> str:
    return " ".join(str(value or "").split())


def _candidate_values(service_id: str) -> dict:
    return select_service_evidence(service_id).candidates


def _required_fields(service: dict) -> list[str]:
    fields = service.get("required_fields")
    if isinstance(fields, (list, tuple)) and fields:
        return [str(field) for field in fields]
    return list(FIELD_ORDER)


def _display(value: object, limit: int = 160) -> str:
    text = _collapse(value)
    if len(text) <= limit:
        return text or "<empty>"
    return f"{text[:limit]}..."


def _checks(outcome: dict) -> str:
    checks = outcome.get("checks") or {}
    names = ("similarity_ok", "type_ok", "corroborated", "validity_ok")
    return " ".join(f"{name}={'P' if checks.get(name) else 'F'}" for name in names)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Debug SAREC field evidence for one question.")
    parser.add_argument("question", help="Question to map and inspect")
    parser.add_argument("--service-id", help="Override the mapped service id")
    parser.add_argument("--language", help="Language code for mapping; auto-detected when omitted")
    parser.add_argument("--top-k", type=int, default=5, help="Passages to show per field")
    args = parser.parse_args(argv)

    language = str(args.language or detect_language(args.question, "en")["language"] or "en")
    services = get_services()
    if not services:
        print("No services available; seed services before running this evaluation.")
        return

    mapping = map_question(args.question, language, services)
    service_id = str(args.service_id or mapping.get("service_id") or "")
    service = next(
        (item for item in services if str(item.get("id") or "") == service_id),
        None,
    )
    print("Thresholds:", settings_snapshot())
    print(
        f"Question language={language} mapped_service={service_id or '<none>'} "
        f"method={mapping.get('method') or 'none'}"
    )
    if service is None:
        print("No matched service; pass --service-id to inspect one manually.")
        return

    candidates = _candidate_values(service_id)
    top_k = max(1, int(args.top_k))

    for field in _required_fields(service):
        candidate = candidates.get(field)
        passages = retrieve_for_field(service, field, top_k, question=args.question)
        overall = assess_field(field, passages, candidate)
        print(
            f"\n{field}: status={overall['status']} reason={overall['reason']} "
            f"passed_rank={overall.get('passed_rank')} "
            f"candidate={_display(candidate)}"
        )
        if getattr(passages, "error", None) is not None:
            print("  retrieval_error: search failed after retries; passages are unavailable")
        if not passages:
            print("  no passages retrieved")
            continue
        for rank, passage in enumerate(passages, start=1):
            outcome = assess_field(field, [passage], candidate)
            text = _display(passage.get("content"), 120)
            print(
                f"  [{rank}] similarity={float(passage.get('similarity') or 0.0):.3f} "
                f"section={_collapse(passage.get('section')) or '-'} "
                f"page={passage.get('page') or '-'} checks={_checks(outcome)} "
                f"text={_display(text, 120)}"
            )


if __name__ == "__main__":
    main()
