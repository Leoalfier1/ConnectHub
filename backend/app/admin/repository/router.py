from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.admin.audit import write_audit
from app.admin.repository import service
from app.admin.repository.schemas import RepositoryPublishRequest
from app.admin.security import (
    admin_http_exception,
    enforce_admin_rate_limit,
    require_admin,
)

router = APIRouter(prefix="/api/admin/repository", tags=["admin-repository"])


def _invalid(message: str):
    raise admin_http_exception(422, "invalid_query", message)


def _parse_uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        _invalid("ID must be a valid UUID.")


def _write_publication_audit(admin: dict, publication: dict, version: dict, request: Request) -> None:
    new_passages = int(publication.get("new_passages") or version.get("new_passages") or 0)
    retired_passages = int(publication.get("retired_passages") or version.get("retired_passages") or 0)
    sources = int(publication.get("sources") or version.get("sources") or 0)
    write_audit(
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
            {"document_id": None, "title": item.get("title"), "action": item.get("action"), "passages": item.get("passages")}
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
        write_audit(
            admin,
            audit_action,
            entity_type="document",
            entity_id=str(document_id) if document_id else None,
            entity_title=str(item.get("title") or ""),
            summary=summary,
            request=request,
        )


@router.get("")
def overview(admin: dict = Depends(require_admin)) -> dict:
    enforce_admin_rate_limit(admin, "repository_overview")
    return service.get_overview()


@router.get("/history")
def history(offset: int = 0, limit: int = 20, admin: dict = Depends(require_admin)) -> dict:
    if offset < 0:
        _invalid("Offset must be 0 or greater.")
    if limit < 1 or limit > 50:
        _invalid("Limit must be between 1 and 50.")
    enforce_admin_rate_limit(admin, "repository_overview")
    return service.get_history(offset, limit)


@router.get("/versions/{version_id}")
def version_detail(version_id: str, admin: dict = Depends(require_admin)) -> dict:
    version_id = _parse_uuid(version_id)
    enforce_admin_rate_limit(admin, "repository_overview")
    version = service.get_version(version_id)
    if version is None:
        raise admin_http_exception(404, "not_found", "Version not found.")
    return version


@router.post("/publish")
def publish(
    payload: RepositoryPublishRequest,
    request: Request,
    admin: dict = Depends(require_admin),
) -> dict:
    enforce_admin_rate_limit(admin, "publish")
    try:
        result = service.publish_repository(
            payload.plan_token, str(payload.client_request_id), admin
        )
    except service.PublishRefused as exc:
        raise admin_http_exception(exc.status_code, exc.code, exc.message)
    _write_publication_audit(admin, result["publication"], result["version"], request)
    return {"version": result["version"], "already_applied": result["already_applied"]}
