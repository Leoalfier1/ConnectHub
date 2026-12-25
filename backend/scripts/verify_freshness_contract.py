import argparse
import json
import sys

from app.admin import repository_admin
from app.admin.indexing import router as indexing_router
from app.admin.indexing import runner
from app.admin.repository import service as repository_service
from app.admin.review.checks import evaluate_submission
from app.admin.review.fingerprint import evaluate_index_freshness
from app.db import supabase

PUBLISHED_COLUMNS = (
    "id, title, status, doc_category, source_format, doc_type, service_id, office_code, "
    "wizard_step, updated_at"
)


def _rows(response) -> list[dict]:
    return list(getattr(response, "data", None) or [])


def _documents(args) -> list[dict]:
    query = supabase.table("documents").select(PUBLISHED_COLUMNS)
    if args.document:
        query = query.in_("id", args.document)
    response = query.order("updated_at", desc=True).limit(args.limit).execute()
    return _rows(response)


def verify_document(document: dict) -> dict:
    document_id = str(document["id"])
    document = repository_admin.get_source_document(document_id) or document
    run = repository_admin.get_latest_index_run(document_id)
    chunks = repository_admin.get_document_chunks(document_id)
    extraction = repository_admin.get_source_extraction(document_id)
    clean = repository_admin.get_document_clean_text(document_id) or {}
    clean_sha = str(clean.get("text_sha256") or "") or None

    fingerprint = evaluate_index_freshness(
        document,
        chunks,
        extraction=extraction,
        index_run=run,
        clean_text_sha256=clean_sha,
    )
    submission = evaluate_submission(
        document,
        chunks,
        run,
        extraction,
        clean_text_sha256=clean_sha,
    )
    state = indexing_router._state_response(
        document,
        run,
        repository_admin.count_document_chunks(document_id),
    )
    blockers = repository_service.approval_blockers(document, chunks, run)
    blocker_codes = [item["code"] for item in blockers]
    blocker_components = sorted(
        {
            str(component)
            for item in blockers
            for component in (item.get("components") or [])
        }
    )
    submit_codes = [
        item["code"]
        for item in submission["checks"]
        if item["status"] == "error"
    ]
    consistent = (
        bool(fingerprint["stale"]) == bool(state["stale"])
        and bool(fingerprint["stale"]) == ("index_not_fresh" in blocker_codes)
        and sorted(fingerprint["stale_components"]) == sorted(state["stale_components"])
        and sorted(fingerprint["stale_components"]) == sorted(submission["stale_components"])
        and (
            not fingerprint["stale"]
            or sorted(fingerprint["stale_components"]) == sorted(blocker_components)
        )
    )
    return {
        "document_id": document_id,
        "title": document.get("title"),
        "status": document.get("status"),
        "doc_category": document.get("doc_category"),
        "source_format": document.get("source_format") or document.get("doc_type"),
        "extraction": {
            "revision": (extraction or {}).get("revision"),
            "extractor_version": (extraction or {}).get("extractor_version"),
            "confirmed": bool((extraction or {}).get("confirmed_at")),
        },
        "run": {
            "id": (run or {}).get("id"),
            "status": (run or {}).get("status"),
            "chunker_version": (run or {}).get("chunker_version"),
            "embedding_model": (run or {}).get("embedding_model"),
            "clean_text_sha256": (run or {}).get("clean_text_sha256"),
        },
        "current_clean_text_sha256": clean_sha,
        "fingerprint": fingerprint["fingerprint"],
        "index_fingerprint": fingerprint["index_fingerprint"],
        "stale": fingerprint["stale"],
        "stale_components": fingerprint["stale_components"],
        "clean_text_stale": fingerprint["clean_text_stale"],
        "indexing_state": {
            "reason_code": state["reason_code"],
            "fresh": state["fresh"],
            "continue_allowed": state["continue_allowed"],
            "stale_components": state["stale_components"],
        },
        "submission": {
            "blocking": submission["blocking"],
            "codes": submit_codes,
            "stale_components": submission["stale_components"],
        },
        "approval_blockers": {
            "codes": blocker_codes,
            "components": blocker_components,
        },
        "consistent": consistent,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only freshness contract check across indexing, submit, review, and approval."
    )
    parser.add_argument(
        "--document",
        action="append",
        help="Document id to inspect. Repeat for more than one. Defaults to every document.",
    )
    parser.add_argument("--limit", type=int, default=500, help="Maximum documents to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 1 when a document reports inconsistent freshness.",
    )
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be 1 or greater")

    results = [verify_document(document) for document in _documents(args)]
    inconsistent = [item for item in results if not item["consistent"]]

    if args.json:
        print(json.dumps({"items": results, "inconsistent": len(inconsistent)}, indent=2))
    else:
        for item in results:
            state = "OK" if item["consistent"] else "FAIL"
            print(
                f"[{state}] {item['title'] or '(untitled)'} ({item['document_id']}) "
                f"status={item['status']} format={item['source_format'] or '-'}"
            )
            print(
                f"    index: fresh={not item['stale']} reason={item['indexing_state']['reason_code']} "
                f"components={','.join(item['stale_components']) or '-'}"
            )
            print(
                f"    submit: blocking={item['submission']['blocking']} "
                f"codes={','.join(item['submission']['codes']) or '-'}"
            )
            print(
                f"    approval: codes={','.join(item['approval_blockers']['codes']) or '-'} "
                f"components={','.join(item['approval_blockers']['components']) or '-'}"
            )
        print(f"Checked {len(results)} document(s): {len(results) - len(inconsistent)} consistent, {len(inconsistent)} inconsistent.")
    return 1 if args.strict and inconsistent else 0


if __name__ == "__main__":
    sys.exit(main())
