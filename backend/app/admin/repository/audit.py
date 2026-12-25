from collections.abc import Callable
from typing import Any

from fastapi import Request

from app.admin.audit import write_audit


def write_publication_audit(
    admin: dict | None,
    publication: dict,
    version: dict,
    request: Request | None = None,
    writer: Callable[..., Any] | None = None,
) -> None:
    audit_write = writer or write_audit
    new_passages = int(publication.get("new_passages") or version.get("new_passages") or 0)
    retired_passages = int(publication.get("retired_passages") or version.get("retired_passages") or 0)
    sources = int(publication.get("sources") or version.get("sources") or 0)
    audit_write(
        admin,
        "repository_published",
        entity_type="repository",
        entity_id=str(version["id"]),
        entity_title=f"Repository {version['label']}",
        summary=f"{new_passages:,} new / {retired_passages:,} retired passages; {sources:,} sources",
        request=request,
    )
    items = publication.get("items")
    if not isinstance(items, list) or not items:
        items = [
            {
                "document_id": None,
                "title": item.get("title"),
                "action": item.get("action"),
                "passages": item.get("passages"),
            }
            for item in version.get("items", [])
            if item.get("action") in {"added", "replaced", "retired"}
        ]
    for item in items:
        if not isinstance(item, dict):
            continue
        action = str(item.get("action") or "")
        if action == "retired":
            audit_action = "document_retired"
            summary = f"{int(item.get('passages') or 0):,} passages retired."
        elif action in {"added", "replaced"}:
            audit_action = "document_published"
            summary = f"{int(item.get('passages') or 0):,} passages published."
        else:
            continue
        document_id = item.get("document_id")
        audit_write(
            admin,
            audit_action,
            entity_type="document",
            entity_id=str(document_id) if document_id else None,
            entity_title=str(item.get("title") or ""),
            summary=summary,
            request=request,
        )
