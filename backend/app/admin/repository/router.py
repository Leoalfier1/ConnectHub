from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.admin.audit import write_audit
from app.admin.repository import service
from app.admin.repository.audit import write_publication_audit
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
    write_publication_audit(admin, publication, version, request, writer=write_audit)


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
    if not result["already_applied"]:
        _write_publication_audit(admin, result["publication"], result["version"], request)
    return {"version": result["version"], "already_applied": result["already_applied"]}
