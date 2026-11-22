from uuid import UUID

from app.db import supabase
from app.schemas.voice_events import VoiceEventType
from app.services.constants import Language


def log_voice_event(
    event_type: VoiceEventType,
    language: Language,
    error_code: str | None = None,
    duration_ms: int | None = None,
    answer_request_id: UUID | None = None,
) -> None:
    try:
        supabase.table("voice_events").insert(
            {
                "event_type": event_type,
                "language": language,
                "error_code": error_code,
                "duration_ms": duration_ms,
                "answer_request_id": str(answer_request_id) if answer_request_id else None,
            }
        ).execute()
    except Exception:
        return
