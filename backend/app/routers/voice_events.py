from fastapi import APIRouter, Request, Response, status

from app.schemas.voice_events import VoiceEventRequest, VoiceEventResponse
from app.services.rate_limit import enforce_voice_event_rate_limit
from app.services.voice_events import log_voice_event

router = APIRouter(prefix="/api", tags=["voice-events"])


@router.post(
    "/voice-events",
    response_model=VoiceEventResponse,
    status_code=status.HTTP_200_OK,
)
def record_voice_event(
    event: VoiceEventRequest,
    request: Request,
    response: Response,
) -> VoiceEventResponse:
    enforce_voice_event_rate_limit(request)
    log_voice_event(
        event_type=event.event_type,
        language=event.language,
        error_code=event.error_code,
        duration_ms=event.duration_ms,
        answer_request_id=event.answer_request_id,
    )
    response.headers["Cache-Control"] = "no-store"
    return VoiceEventResponse(status="ok")
