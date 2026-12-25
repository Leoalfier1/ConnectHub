import argparse

from app.admin.indexing.config import embedding_backend, embedding_batch_size
from app.admin.indexing.embedder import EmbeddingProblem, embed_texts, get_embedder
from app.db import supabase

DOCUMENT_COLUMNS = "id, title, status, published_at"
CHUNK_COLUMNS = "id, document_id, content, position"


def _rows(response) -> list[dict]:
    return list(getattr(response, "data", None) or [])


def find_missing_chunks() -> tuple[dict[str, list[dict]], dict[str, str]]:
    documents = _rows(
        supabase.table("documents")
        .select(DOCUMENT_COLUMNS)
        .eq("status", "approved")
        .execute()
    )
    titles = {
        str(row["id"]): str(row.get("title") or "(untitled)")
        for row in documents
        if row.get("published_at") is not None
    }
    missing: dict[str, list[dict]] = {}
    if not titles:
        return missing, titles

    rows = _rows(supabase.table("chunks").select(CHUNK_COLUMNS).is_("embedding", None).execute())
    for row in rows:
        document_id = str(row.get("document_id") or "")
        if document_id in titles:
            missing.setdefault(document_id, []).append(row)
    return missing, titles


def run(apply: bool = False, embedder=None) -> tuple[int, int]:
    missing, titles = find_missing_chunks()
    items = [
        (document_id, row)
        for document_id, rows in missing.items()
        for row in rows
    ]
    mode = "APPLY" if apply else "DRY RUN"
    print(f"{mode}: {len(items)} missing chunk(s) across {len(missing)} document(s).")
    for document_id, rows in missing.items():
        print(f"- {titles[document_id]} ({document_id}): {len(rows)} chunk(s)")

    if not apply or not items:
        return len(items), len(missing)

    active = embedder or get_embedder()
    batch_size = max(1, embedding_batch_size())
    updated = 0
    for start in range(0, len(items), batch_size):
        batch = items[start:start + batch_size]
        vectors = embed_texts([str(row.get("content") or "") for _, row in batch], embedder=active)
        for (_, row), vector in zip(batch, vectors):
            supabase.table("chunks").update({"embedding": list(vector)}).eq("id", row["id"]).execute()
            updated += 1

    print(f"Embedded {updated} chunk(s).")
    return updated, len(missing)


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed missing passages for published documents.")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply and embedding_backend() == "stub":
        raise SystemExit("Refusing to apply stub embeddings.")

    try:
        run(apply=args.apply)
    except EmbeddingProblem as exc:
        raise SystemExit(exc.message) from exc
    except Exception:
        raise SystemExit("Embedding could not be completed.") from None


if __name__ == "__main__":
    main()
