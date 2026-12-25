import argparse
from datetime import datetime, timezone

from app.admin import repository_admin
from app.admin.indexing.chunker import CHUNKER_VERSION, build_passages, text_sha256
from app.admin.indexing.config import embedding_backend, embedding_batch_size
from app.admin.indexing.embedder import EmbeddingProblem, embed_texts, get_embedder
from app.admin.indexing.integrity import evaluate_integrity
from app.admin.indexing.runner import _document_facts
from app.admin.review.fingerprint import document_fingerprint
from app.db import supabase

DOCUMENT_COLUMNS = (
    "id, title, status, published_at, metadata, service_id, doc_category, office_code, "
    "source_url, effective_date, validity_until, service_fields"
)
CHUNK_COLUMNS = (
    "id, document_id, section, page_number, content, position, metadata, char_count, content_sha256, "
    "char_start, char_end, token_count, chunker_version, extraction_revision, clean_text_sha256, "
    "field_keys, quality, block_ids"
)
FIELD_COLUMNS = "id, field_key, evidence_chunk_id"
SERVICE_COLUMNS = "id, name, name_i18n"


def _rows(response) -> list[dict]:
    return list(getattr(response, "data", None) or [])


def _metadata(document: dict) -> dict:
    value = document.get("metadata")
    return dict(value) if isinstance(value, dict) else {}


def _chunk_digest(chunk: dict) -> str:
    return str(chunk.get("content_sha256") or "") or text_sha256(str(chunk.get("content") or ""))


def _source_text(chunk: dict) -> str:
    text = str(chunk.get("content") or "")
    return text.rsplit(" | ", 1)[-1]


def _matches_old_content(old_content: str, new_content: str) -> bool:
    old = str(old_content or "").strip()
    new = str(new_content or "").strip()
    if not old or not new:
        return False
    if new.endswith(old):
        return True
    tail = old.split(" | ", 1)[1] if " | " in old else old
    return bool(tail) and new.endswith(tail)


def _service_name(document: dict) -> str:
    service_id = str(document.get("service_id") or "")
    if not service_id:
        return ""
    rows = _rows(
        supabase.table("services")
        .select(SERVICE_COLUMNS)
        .eq("id", service_id)
        .limit(1)
        .execute()
    )
    if not rows:
        return ""
    names = rows[0].get("name_i18n")
    if isinstance(names, dict):
        for key in ("en", "*"):
            value = str(names.get(key) or "").strip()
            if value:
                return value
    return str(rows[0].get("name") or "")


def find_documents() -> list[dict]:
    rows = _rows(supabase.table("documents").select(DOCUMENT_COLUMNS).eq("status", "approved").execute())
    return [row for row in rows if row.get("published_at") is not None]


def get_chunks(document_id: str) -> list[dict]:
    return _rows(
        supabase.table("chunks")
        .select(CHUNK_COLUMNS)
        .eq("document_id", document_id)
        .order("position")
        .execute()
    )


def _clean_text_sha256(document_id: str) -> str | None:
    clean = repository_admin.get_document_clean_text(document_id) or {}
    return str(clean.get("text_sha256") or "") or None


def needs_reindex(document: dict, chunks: list[dict]) -> bool:
    document_id = str(document["id"])
    metadata = _metadata(document)
    if metadata.get("needs_reindex") is True:
        return True
    if metadata.get("chunker_version") not in (None, CHUNKER_VERSION):
        return True
    if not chunks:
        return True
    if any(
        str(chunk.get("chunker_version") or "") != CHUNKER_VERSION for chunk in chunks
    ):
        return True
    clean_sha = _clean_text_sha256(document_id)
    if any(
        clean_sha and str(chunk.get("clean_text_sha256") or "") not in ("", clean_sha)
        for chunk in chunks
    ):
        return True
    run = repository_admin.get_latest_index_run(document_id)
    if run is not None and str(run.get("status") or "") == "completed":
        if str(run.get("chunker_version") or "") not in ("", CHUNKER_VERSION):
            return True
        if clean_sha and str(run.get("clean_text_sha256") or "") not in ("", clean_sha):
            return True
        integrity = run.get("integrity")
        if isinstance(integrity, dict) and integrity and not integrity.get("ok", True):
            return True
    return False


def mark_legacy_documents(apply: bool = False) -> tuple[int, int]:
    documents = find_documents()
    marked = 0
    scanned = 0
    for document in documents:
        chunks = get_chunks(str(document["id"]))
        if not chunks or not needs_reindex(document, chunks):
            continue
        metadata = _metadata(document)
        if metadata.get("needs_reindex") is True and metadata.get("chunker_version") == "legacy":
            continue
        scanned += 1
        print(f"- {document.get('title') or '(untitled)'}: marked as legacy")
        if not apply:
            continue
        metadata["needs_reindex"] = True
        metadata["chunker_version"] = "legacy"
        supabase.table("documents").update({"metadata": metadata}).eq("id", document["id"]).execute()
        marked += 1
    mode = "APPLY" if apply else "DRY RUN"
    print(f"{mode}: marked {marked} of {scanned} legacy document(s).")
    return marked, scanned


def plan_document(document: dict) -> dict | None:
    document_id = str(document["id"])
    chunks = get_chunks(document_id)
    extraction = repository_admin.get_source_extraction(document_id)
    clean = repository_admin.get_document_clean_text(document_id) or {}
    clean_sha = str(clean.get("text_sha256") or "") or None
    blocks = list(clean.get("blocks") or [])
    if not blocks:
        blocks = list((extraction or {}).get("blocks") or [])
    if not blocks:
        blocks = []
        service_name = _service_name(document)
        if service_name:
            blocks.append({"type": "heading", "page": 1, "text": service_name})
        blocks.extend(
            [
                {
                    "type": "paragraph",
                    "page": int(chunk.get("page_number") or 1),
                    "text": _source_text(chunk),
                }
                for chunk in chunks
            ]
        )
    if not blocks:
        return None
    facts = _document_facts(document, extraction or {}, clean_sha)
    passages = build_passages(blocks, extraction=extraction, facts=facts)
    old_digests = {_chunk_digest(chunk) for chunk in chunks}
    new_digests = {str(passage["content_sha256"]) for passage in passages}
    return {
        "document": document,
        "extraction": extraction,
        "clean": clean,
        "facts": facts,
        "passages": passages,
        "chunks": chunks,
        "added": len(new_digests - old_digests),
        "removed": len(old_digests - new_digests),
    }


def _embed_passages(passages: list[dict], embedder) -> list[dict]:
    if not passages:
        return []
    batch_size = max(1, embedding_batch_size())
    vectors: list[list[float]] = []
    for start in range(0, len(passages), batch_size):
        batch = passages[start:start + batch_size]
        vectors.extend(embed_texts([str(item["content"]) for item in batch], embedder=embedder))
    records: list[dict] = []
    for passage, vector in zip(passages, vectors):
        record = dict(passage)
        record["embedding"] = list(vector)
        records.append(record)
    return records


def rebuild_document(document: dict, plan: dict, embedder) -> int:
    document_id = str(document["id"])
    passages = _embed_passages(plan["passages"], embedder)
    old_chunks = plan["chunks"]

    old_by_digest: dict[str, dict] = {}
    for chunk in old_chunks:
        old_by_digest.setdefault(_chunk_digest(chunk), chunk)

    reused_ids: set[str] = set()
    temporary_positions: dict[str, int] = {}
    for index, passage in enumerate(passages):
        old_chunk = old_by_digest.get(str(passage["content_sha256"]))
        if old_chunk is None:
            new_content = str(passage["content"])
            old_chunk = next(
                (
                    chunk
                    for chunk in old_chunks
                    if str(chunk["id"]) not in reused_ids
                    and _matches_old_content(str(chunk.get("content") or ""), new_content)
                ),
                None,
            )
        if old_chunk is None:
            continue
        old_id = str(old_chunk["id"])
        passage["id"] = old_id
        passage["_reused_old_id"] = old_id
        reused_ids.add(old_id)
        temporary_positions[old_id] = -(1_000_000 + index)

    deleted_ids = [str(chunk["id"]) for chunk in old_chunks if str(chunk["id"]) not in reused_ids]
    evidence_rows = _rows(
        supabase.table("document_fields")
        .select(FIELD_COLUMNS)
        .eq("document_id", document_id)
        .execute()
    )
    old_digest_by_id = {str(chunk["id"]): _chunk_digest(chunk) for chunk in old_chunks}

    for chunk_id, position in temporary_positions.items():
        supabase.table("chunks").update({"position": position}).eq("id", chunk_id).execute()
    if deleted_ids:
        supabase.table("chunks").delete().eq("document_id", document_id).in_("id", deleted_ids).execute()

    extraction = plan.get("extraction") or {}
    clean = plan.get("clean") or {}
    revision = int(extraction.get("revision") or clean.get("extraction_revision") or 1)
    clean_sha = str(clean.get("text_sha256") or "") or None
    for index, passage in enumerate(passages):
        passage["position"] = index
        passage["chunker_version"] = CHUNKER_VERSION
        passage["extraction_revision"] = revision
        passage["clean_text_sha256"] = clean_sha
        payload = {
            "document_id": document_id,
            "section": passage.get("section"),
            "page_number": passage.get("page_number") or 1,
            "content": passage["content"],
            "position": index,
            "metadata": passage.get("metadata") or {},
            "char_count": passage["char_count"],
            "content_sha256": passage["content_sha256"],
            "embedding": passage["embedding"],
            "char_start": passage.get("char_start"),
            "char_end": passage.get("char_end"),
            "token_count": passage.get("token_count"),
            "block_ids": passage.get("block_ids") or [],
            "chunker_version": CHUNKER_VERSION,
            "extraction_revision": revision,
            "clean_text_sha256": clean_sha,
            "field_keys": passage.get("field_keys") or [],
            "quality": passage.get("quality") or {},
        }
        chunk_id = passage.get("id")
        if chunk_id is not None:
            supabase.table("chunks").update(payload).eq("id", chunk_id).execute()
            continue
        inserted = _rows(
            supabase.table("chunks")
            .insert(payload)
            .select("id, content_sha256")
            .execute()
        )
        if not inserted:
            raise RuntimeError("chunk insert returned no id")
        passage["id"] = str(inserted[0]["id"])

    new_id_by_digest = {
        str(passage["content_sha256"]): str(passage["id"]) for passage in passages
    }
    for row in evidence_rows:
        old_id = str(row.get("evidence_chunk_id") or "") or None
        if old_id is None or old_id not in deleted_ids:
            continue
        digest = old_digest_by_id.get(old_id)
        new_id = new_id_by_digest.get(digest or "")
        if new_id is not None:
            supabase.table("document_fields").update({"evidence_chunk_id": new_id}).eq(
                "id", row["id"]
            ).execute()

    metadata = _metadata(document)
    metadata["needs_reindex"] = False
    metadata["chunker_version"] = CHUNKER_VERSION
    supabase.table("documents").update({"metadata": metadata}).eq("id", document_id).execute()

    latest_run = repository_admin.get_latest_index_run(document_id)
    if latest_run is not None and str(latest_run.get("status") or "") == "completed":
        integrity = evaluate_integrity(
            chunks=passages,
            run=latest_run,
            clean_text=str(clean.get("text") or "") or None,
            embedder=embedder,
            facts=plan.get("facts"),
        )
        repository_admin.update_index_run(
            str(latest_run["id"]),
            {
                "status": "completed",
                "phase": "completed",
                "chunk_count": len(passages),
                "fingerprint": document_fingerprint(document, passages),
                "embedding_model": str(getattr(embedder, "name", "")),
                "embedding_dim": int(getattr(embedder, "dim", 0) or 0),
                "is_stub": bool(getattr(embedder, "is_stub", False)),
                "chunker_version": CHUNKER_VERSION,
                "clean_text_sha256": clean_sha,
                "integrity": integrity,
                "warnings": integrity.get("warnings") or [],
                "finished_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    return len(passages)


def run(apply: bool = False, embedder=None) -> tuple[int, int]:
    documents = find_documents()
    plans: list[dict] = []
    for document in documents:
        chunks = get_chunks(str(document["id"]))
        if not needs_reindex(document, chunks):
            continue
        plan = plan_document(document)
        if plan is None:
            print(f"- {document.get('title') or '(untitled)'}: no source extraction; skipped")
            continue
        plans.append(plan)
        print(
            f"- {document.get('title') or '(untitled)'}: "
            f"{len(plan['chunks'])} -> {len(plan['passages'])} passage(s), "
            f"+{plan['added']} / -{plan['removed']}"
        )

    mode = "APPLY" if apply else "DRY RUN"
    print(f"{mode}: {len(plans)} published document(s) need re-indexing.")
    if not apply or not plans:
        return 0, len(plans)

    active = embedder or get_embedder()
    rebuilt = 0
    for plan in plans:
        rebuilt += rebuild_document(plan["document"], plan, active)
    print(f"Rebuilt {rebuilt} passage(s) across {len(plans)} document(s).")
    return rebuilt, len(plans)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild labelled-fact chunks for published documents.")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--mark-legacy", action="store_true")
    args = parser.parse_args()
    if args.apply and embedding_backend() == "stub":
        raise SystemExit("Refusing to apply stub embeddings.")

    try:
        if args.mark_legacy:
            mark_legacy_documents(apply=args.apply)
            if args.apply:
                return
        run(apply=args.apply)
    except EmbeddingProblem as exc:
        raise SystemExit(exc.message) from exc
    except Exception:
        raise SystemExit("Re-indexing could not be completed.") from None


if __name__ == "__main__":
    main()
