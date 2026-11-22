from pydantic import BaseModel

from app.services.constants import Language


class SourcePreviewOffice(BaseModel):
    name: str
    location: str | None = None


class SourcePreviewFees(BaseModel):
    amount: str
    note: str = ""


class SourcePreviewResponse(BaseModel):
    id: str
    title: str
    is_sample: bool
    language: Language
    language_fallback: bool
    office: SourcePreviewOffice | None
    service_title: str | None
    requirements: list[str] | None
    fees: SourcePreviewFees | None
    processing_time: str | None
    conditions: str | None
    issue_date: str | None
    valid_until: str | None
