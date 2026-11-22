from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.sources import SourcePreviewResponse
from app.services.constants import Language
from app.services.repository import get_document_preview

router = APIRouter(prefix="/api", tags=["sources"])

NOT_FOUND_DETAIL = {
    "code": "source_not_found",
    "message": "This source is not available.",
}


@router.get("/sources/{document_id}/preview", response_model=SourcePreviewResponse)
async def preview_source(document_id: str, lang: Language = Query(default="en")) -> SourcePreviewResponse:
    try:
        UUID(document_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)

    preview = get_document_preview(document_id, lang)
    if preview is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    return SourcePreviewResponse(**preview)
