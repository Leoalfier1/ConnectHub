from app.db import supabase
from app.services.constants import Language


def decision_counts(decision: str, answered_with_context: bool = False) -> dict[str, int]:
    answered = str(decision) == "answered"
    return {
        "answered": int(answered),
        "answered_with_context": int(answered and answered_with_context),
        "insufficient": int(str(decision) == "insufficient"),
        "unsupported": int(str(decision) == "unsupported"),
    }


def log_query(
    question: str | None,
    detected_language: Language,
    response_ms: int,
    decision: str,
    reason_code: str | None = None,
    service_id: str | None = None,
    trace: dict | None = None,
    sarec_mode: str | None = None,
    thread_turn: int | None = None,
    is_followup: bool = False,
) -> None:
    try:
        payload: dict = {
            "question": question,
            "detected_language": detected_language,
            "decision": decision,
            "reason_code": reason_code,
            "service_id": service_id,
            "response_ms": response_ms,
            "thread_turn": thread_turn,
            "is_followup": is_followup,
        }
        if trace is not None:
            payload["trace"] = trace
        if sarec_mode is not None:
            payload["sarec_mode"] = sarec_mode
        supabase.table("query_logs").insert(payload).execute()
    except Exception:
        return
