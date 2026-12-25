import argparse
import json
import sys

from app.admin import repository_admin
from app.admin.indexing.chunker import CHUNKER_VERSION
from app.admin.indexing.integrity import evaluate_integrity, integrity_summary
from app.admin.review.fingerprint import document_fingerprint, fingerprint_document
from app.db import supabase


def _rows(response) -> list[dict]:
    return list(getattr(response, "data", None) or [])


def _documents(args) -> list[dict]:
    columns = (
        "id, title, status, published_at, metadata, service_id, doc_category, office_code, "
        "source_url, effective_date, validity_until, service_fields, updated_at"
    )
    query = supabase.table("documents").select(columns)
    if args.document:
        query = query.eq("id", args.document)
    elif not args.all:
        query = query.eq("status", "approved").not_.is_("published_at", None)
    response = query.order("published_at", desc=True).limit(args.limit).execute()
    return _rows(response)


def verify_document(document: dict) -> dict:
    document_id = str(document["id"])
    run = repository_admin.get_latest_index_run(document_id)
    chunks = repository_admin.get_document_chunks(document_id)
    extraction = repository_admin.get_source_extraction(document_id)
    clean = repository_admin.get_document_clean_text(document_id) or {}
    public_integrity = (run or {}).get("integrity") if isinstance(run, dict) else None
    integrity = (
        public_integrity
        if isinstance(public_integrity, dict) and public_integrity
        else evaluate_integrity(
            chunks=chunks,
            run=run,
            clean_text=str(clean.get("text") or "") or None,
            facts=None,
        )
    )
    fingerprint_source = dict(document)
    if run:
        fingerprint_source.setdefault("chunker_version", run.get("chunker_version"))
        fingerprint_source.setdefault("clean_text_sha256", run.get("clean_text_sha256"))
        fingerprint_source.setdefault("embedding_model", run.get("embedding_model"))
    expected_fingerprint = document_fingerprint(
        fingerprint_document(fingerprint_source, extraction), chunks
    )
    clean_sha = str(clean.get("text_sha256") or "") or None
    run_sha = str((run or {}).get("clean_text_sha256") or "") or None
    reasons: list[str] = []
    if run is None:
        reasons.append("index_missing")
    elif str(run.get("status") or "") != "completed":
        reasons.append("index_not_completed")
    if run is not None and str(run.get("fingerprint") or "") != expected_fingerprint:
        reasons.append("index_stale")
    if run is not None and run_sha and clean_sha and run_sha != clean_sha:
        reasons.append("clean_text_stale")
    if run is not None and str(run.get("chunker_version") or "") not in ("", CHUNKER_VERSION):
        reasons.append("chunker_version_mismatch")
    if any(str(chunk.get("chunker_version") or "") != CHUNKER_VERSION for chunk in chunks):
        reasons.append("chunk_chunker_version_mismatch")
    if not chunks:
        reasons.append("no_passages")
    if not integrity.get("ok", True):
        reasons.extend(str(key) for key in (integrity.get("failed") or []))
    return {
        "document_id": document_id,
        "title": str(document.get("title") or ""),
        "status": str(document.get("status") or ""),
        "published_at": document.get("published_at"),
        "run_id": (run or {}).get("id"),
        "run_status": (run or {}).get("status"),
        "indexed_at": (run or {}).get("finished_at"),
        "chunker_version": (run or {}).get("chunker_version"),
        "expected_chunker_version": CHUNKER_VERSION,
        "passages": len(chunks),
        "integrity": integrity_summary(integrity),
        "reasons": sorted(set(reasons)),
        "ok": not reasons,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify stored index integrity for documents.")
    parser.add_argument("--document", help="Verify a single document id.")
    parser.add_argument("--all", action="store_true", help="Include unpublished documents.")
    parser.add_argument("--limit", type=int, default=500, help="Maximum documents to inspect.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 1 when any document fails verification.",
    )
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be 1 or greater")

    results = [verify_document(document) for document in _documents(args)]
    failed = [item for item in results if not item["ok"]]

    if args.json:
        print(json.dumps({"items": results, "failed": len(failed)}, indent=2))
    else:
        for item in results:
            state = "OK" if item["ok"] else "FAIL"
            print(
                f"[{state}] {item['title'] or '(untitled)'} "
                f"({item['document_id']}): {item['passages']} passage(s), "
                f"chunker={item['chunker_version'] or '-'}"
            )
            for reason in item["reasons"]:
                print(f"    - {reason}")
            integrity = item["integrity"]
            if integrity.get("warnings"):
                for warning in integrity["warnings"]:
                    print(f"    ! {warning}")
        print(f"Checked {len(results)} document(s): {len(results) - len(failed)} ok, {len(failed)} failed.")
    return 1 if args.strict and failed else 0


if __name__ == "__main__":
    sys.exit(main())
