from app.db import supabase
from app.services.constants import Language


def log_query(
    question: str | None,
    detected_language: Language,
    response_ms: int,
    decision: str,
    reason_code: str | None = None,
    service_id: str | None = None,
) -> None:
    try:
        supabase.table("query_logs").insert(
            {
                "question": question,
                "detected_language": detected_language,
                "decision": decision,
                "reason_code": reason_code,
                "service_id": service_id,
                "response_ms": response_ms,
            }
        ).execute()
    except Exception:
        return
