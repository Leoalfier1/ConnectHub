import logging

from fastapi import Request

from app.admin import repository_admin
from app.admin.security import hash_ip

logger = logging.getLogger(__name__)


def write_audit(
    admin: dict | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    entity_title: str | None = None,
    summary: str | None = None,
    request: Request | None = None,
) -> None:
    client_ip = request.client.host if request is not None and request.client else "unknown"
    record = {
        "admin_id": str(admin["user_id"]) if admin and admin.get("user_id") else None,
        "admin_name": str(admin.get("full_name") or "") if admin else None,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "entity_title": entity_title,
        "summary": summary,
        "ip_hash": hash_ip(client_ip),
    }
    try:
        repository_admin.insert_audit_log(record)
    except Exception:
        logger.error("Administrator audit write failed")
