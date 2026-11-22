from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.services.constants import Language

VoiceEventType = Literal["started", "offline", "timeout", "error", "submitted", "cancelled"]


class VoiceEventRequest(BaseModel):
    event_type: VoiceEventType
    language: Language
    error_code: str | None = Field(default=None, max_length=80)
    duration_ms: int | None = Field(default=None, ge=0, le=120_000)
    answer_request_id: UUID | None = None


class VoiceEventResponse(BaseModel):
    status: str
