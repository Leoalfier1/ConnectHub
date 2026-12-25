"""Read-only: explain why a document is reported as stale or blocked.

Run from the backend folder (venv active):
    python -m scripts.diagnose_freshness <document_id>

It writes nothing. It prints, for one document:
  1. the stored run fingerprint and the freshly computed one,
  2. which inputs differ (using the same shared function the app uses),
  3. what the review page's "Before approving" list (approval_blockers) says,
  4. basic facts about the saved passages that feed the fingerprint.
"""

import json
import sys

from app.admin import repository_admin
from app.admin.repository import service as repository_service
from app.admin.review.checks import evaluate_submission
from app.admin.review.fingerprint import (
    diff_fingerprint_payloads,
    evaluate_index_freshness,
    fingerprint_components,
)


def _short(value: object) -> str:
    text = str(value or "")
    return text[:16] + "..." if len(text) > 16 else (text or "(none)")


def main(document_id: str) -> int:
    document = repository_admin.get_source_document(document_id)
    if document is None:
        print("Document not found.")
        return 1

    chunks = repository_admin.get_document_chunks(document_id)
    run = repository_admin.get_latest_index_run(document_id)
    extraction = repository_admin.get_source_extraction(document_id)
    clean = repository_admin.get_document_clean_text(document_id) or {}

    print("=== Document ===")
    print("title:", document.get("title"))
    print("status:", document.get("status"), "| wizard_step:", document.get("wizard_step"))
    print("updated_at:", document.get("updated_at"))

    print("\n=== Latest index run ===")
    if not run:
        print("No index run.")
    else:
        for key in ("id", "status", "phase", "error_code", "started_at", "finished_at", "chunker_version", "embedding_model"):
            print(f"{key}:", run.get(key))
        print("stored fingerprint:", _short(run.get("fingerprint")))
        print("run clean_text_sha256:", _short(run.get("clean_text_sha256")))

    print("\n=== Extraction ===")
    if extraction:
        for key in ("revision", "status", "extracted_at", "confirmed_at", "edited", "extractor_version"):
            print(f"{key}:", extraction.get(key))
    else:
        print("No extraction row.")
    print("clean text sha (text_sha256):", _short(clean.get("text_sha256")))
    print("clean text sha (sha256):", _short(clean.get("sha256")))
    print("document.clean_text_sha256:", _short(document.get("clean_text_sha256")))

    print("\n=== Saved passages ===")
    print("count:", len(chunks))
    print("with content_sha256:", sum(1 for row in chunks if row.get("content_sha256")))
    print("with content text:", sum(1 for row in chunks if row.get("content")))
    print("with extraction_revision:", sum(1 for row in chunks if row.get("extraction_revision") is not None))
    print("with clean_text_sha256:", sum(1 for row in chunks if row.get("clean_text_sha256")))
    print("with chunker_version:", sum(1 for row in chunks if row.get("chunker_version")))

    print("\n=== Freshness (review/submission path: text_sha256 only) ===")
    review_clean = str(clean.get("text_sha256") or "") or None
    review = evaluate_index_freshness(
        document, chunks, extraction=extraction, index_run=run, clean_text_sha256=review_clean
    )
    print("stale:", review["stale"], "| fresh:", review["fresh"])
    print("stale_components:", review["stale_components"])
    print("expected fingerprint:", _short(review["fingerprint"]))
    print("stored fingerprint:  ", _short(review["index_fingerprint"]))

    print("\n=== Freshness (indexing-state path: sha256 or text_sha256 or document value) ===")
    state_clean = (
        str(clean.get("sha256") or clean.get("text_sha256") or document.get("clean_text_sha256") or "") or None
    )
    state = evaluate_index_freshness(
        document, chunks, extraction=extraction, index_run=run, clean_text_sha256=state_clean
    )
    print("stale:", state["stale"], "| stale_components:", state["stale_components"])
    print("expected fingerprint:", _short(state["fingerprint"]))
    if review["fingerprint"] != state["fingerprint"]:
        print("!! The two paths compute DIFFERENT fingerprints for the same document.")

    print("\n=== Document view used by the Review page (get_review_document) ===")
    review_view = None
    try:
        review_view = repository_admin.get_review_document(document_id)
    except Exception as exc:  # report, never hide
        print("get_review_document raised:", type(exc).__name__, exc)
    if review_view is None:
        print("get_review_document returned nothing for this document.")
    else:
        missing = sorted(set(document) - set(review_view))
        print("keys in get_source_document but MISSING from get_review_document:", missing or "none")
        from_review = evaluate_index_freshness(
            review_view, chunks, extraction=extraction, index_run=run, clean_text_sha256=review_clean
        )
        print("fingerprint using get_source_document:", _short(review["fingerprint"]))
        print("fingerprint using get_review_document:", _short(from_review["fingerprint"]))
        if from_review["fingerprint"] != review["fingerprint"]:
            names = diff_fingerprint_payloads(review["expected_payload"], from_review["expected_payload"])
            print("!! SAME document, DIFFERENT fingerprint depending on which loader is used.")
            print("   Inputs that differ:", names)
            print("   Stored fingerprint matches the source view:", review["fresh"])
        else:
            print("Both loaders give the same fingerprint.")

    exp = fingerprint_components(review["expected_payload"])
    pinned = fingerprint_components(review["index_payload"])
    differing = [key for key in exp if exp.get(key) != pinned.get(key)]
    print("\n=== Inputs that differ (pinned-from-run vs current) ===")
    if not differing:
        print("None. If stale is True with no differences, the stored fingerprint was written")
        print("by older code (a different formula). One re-index will refresh it.")
    for key in differing:
        print(f"- {key}:\n    run/passages: {pinned.get(key)}\n    current:      {exp.get(key)}")

    print("\n=== evaluate_submission (Submit/Review checks) ===")
    submission = evaluate_submission(document, chunks, run, extraction, clean_text_sha256=review_clean)
    for item in submission["checks"]:
        if item["status"] != "ok":
            print(f"[{item['status']}] {item['code']}: {item['message']}")

    print("\n=== approval_blockers (the review page's 'Before approving' box) ===")
    try:
        blockers = repository_service.approval_blockers(document, chunks, run)
    except Exception as exc:  # report, never hide
        print("approval_blockers raised:", type(exc).__name__, exc)
    else:
        if not blockers:
            print("None.")
        for item in blockers:
            print(json.dumps(item, default=str))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python -m scripts.diagnose_freshness <document_id>")
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))