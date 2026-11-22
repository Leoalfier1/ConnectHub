import argparse
from datetime import datetime, timedelta, timezone

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.sources import storage


def parse_updated_at(value: object) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean up old source-registration drafts.")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.days < 1:
        raise SystemExit("--days must be 1 or greater.")

    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    candidates = []
    for row in repository_admin.list_expired_source_drafts():
        updated = parse_updated_at(row.get("updated_at"))
        if updated is not None and updated < cutoff:
            candidates.append(row)

    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"{mode}: {len(candidates)} expired source draft(s).")
    for row in candidates:
        document = repository_admin.get_source_document(str(row["id"])) or {}
        print(f"- {row['id']} | {document.get('title') or '(untitled)'}")

    if not args.apply:
        return

    for row in candidates:
        document_id = str(row["id"])
        title = str((repository_admin.get_source_document(document_id) or {}).get("title") or "")
        repository_admin.delete_source_extraction(document_id)
        storage.remove_file(str(row.get("file_path") or "") or None)
        repository_admin.delete_source_document(document_id)
        write_audit(
            None,
            "source_draft_discarded",
            "document",
            document_id,
            title,
            f"Expired draft cleanup ({args.days} days)",
        )
    print(f"Removed {len(candidates)} expired source draft(s).")


if __name__ == "__main__":
    main()
