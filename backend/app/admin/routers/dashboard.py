from fastapi import APIRouter, Depends

from app.admin import repository_admin
from app.admin.security import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin-dashboard"])

EXCLUDED_ACTIVITY_ACTIONS = {"document_published", "document_retired"}

ACTION_LABELS = {
    "document_submitted": "submitted",
    "document_approved": "approved",
    "document_changes_requested": "changes requested",
    "document_rejected": "rejected",
    "document_index_started": "indexing started",
    "document_index_completed": "indexed",
    "document_index_failed": "indexing failed",
    "document_index_cancelled": "indexing cancelled",
    "document_metadata_updated": "metadata updated",
    "document_archived": "archived",
    "document_restored": "restored",
    "document_published": "published",
    "document_retired": "retired",
    "repository_published": "published",
    "source_uploaded": "uploaded",
    "source_url_registered": "registered",
    "source_draft_saved": "draft saved",
    "source_metadata_saved": "metadata saved",
    "source_draft_discarded": "draft discarded",
}


@router.get("/dashboard")
def dashboard(admin: dict = Depends(require_admin)) -> dict:
    stats = repository_admin.get_dashboard_stats(30)
    answered = int(stats.get("answered") or 0)
    limitations = int(stats.get("limitations") or 0)
    total = answered + limitations
    recent_activity = [
        {
            "id": str(row.get("id") or ""),
            "document_title": str(row.get("entity_title") or ""),
            "action": str(row.get("action") or ""),
            "action_label": ACTION_LABELS.get(str(row.get("action") or ""), str(row.get("action") or "")),
            "admin_name": str(row.get("admin_name") or ""),
            "created_at": row.get("created_at"),
        }
        for row in repository_admin.get_recent_activity(4)
        if str(row.get("action") or "") not in EXCLUDED_ACTIVITY_ACTIONS
    ][:4]
    return {
        "stats": {
            "total_documents": stats.get("total_documents", 0),
            "services_with_documents": stats.get("services_with_documents", 0),
            "pending": stats.get("pending", 0),
            "approved": stats.get("approved", 0),
            "approved_not_published": stats.get("approved_not_published", 0),
            "recently_updated": stats.get("recently_updated", 0),
            "recent_days": 30,
        },
        "coverage": {
            "answered": answered,
            "limitations": limitations,
            "total": total,
            "grounded_percent": round(answered / total * 100, 1) if total else 0,
            "days": 30,
            "unsupported_excluded": stats.get("unsupported", 0),
        },
        "has_sample_data": stats.get("has_sample_data", False),
        "recent_activity": recent_activity,
    }
