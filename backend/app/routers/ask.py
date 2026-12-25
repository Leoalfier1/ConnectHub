import asyncio
import logging
import time

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.sarec import followup
from app.schemas.ask import (
    AskAcceptedResponse,
    AskRequest,
    AskResponse,
    AskResultResponse,
    AskUnsupportedResponse,
    CancelResponse,
    InsufficientResult,
    JobStatusResponse,
    StepStatus,
    SufficientResult,
    ThreadResponse,
)
from app.services import threads
from app.services.jobs import (
    Job,
    cancel_job,
    create_job,
    get_idempotent_result,
    get_job,
    store_idempotent_unsupported,
)
from app.services.language import detect_followup_language, detect_language
from app.services.pipeline import run_job
from app.services.privacy import contains_personal_details
from app.services.query_log import decision_counts, log_query
from app.services.rate_limit import enforce_rate_limit
from app.services.repository import get_service_keywords_cached
from app.services.scope import classify_scope
from app.services.topic import detect_focus_fields

router = APIRouter(prefix="/api", tags=["ask"])
_ask_lock = asyncio.Lock()
logger = logging.getLogger(__name__)

LANGUAGE_CODES = ("ceb", "fil", "en")
PRIVACY_MESSAGE = "Please remove personal details or passwords and try again."
NOT_FOUND_MESSAGE = "Job not found or expired."
THREAD_NOT_FOUND_MESSAGE = "Thread not found or expired."
THREAD_FULL_MESSAGE = "This conversation has reached its 10-turn limit."


def _safe_language(value: object, fallback: str) -> str:
    return value if value in LANGUAGE_CODES else fallback


def _detect_question_language(
    question: str,
    ui_language: str,
    previous_language: str | None,
) -> str:
    try:
        if previous_language:
            detection = detect_followup_language(question, ui_language, previous_language)
        else:
            detection = detect_language(question, ui_language)
        return _safe_language(detection.get("language"), _safe_language(ui_language, "en"))
    except Exception as exc:
        logger.warning("language detection failed type=%s", type(exc).__name__)
        return _safe_language(previous_language, _safe_language(ui_language, "en"))


def build_status_response(job: Job) -> JobStatusResponse:
    return JobStatusResponse(
        job_id=job.id,
        status=job.status,
        question=job.question,
        ui_language=job.ui_language,
        detected_language=job.detected_language,
        current_step=job.current_step,
        steps=[StepStatus(key=step.key, status=step.status) for step in job.steps],
        progress=job.progress,
        error=job.error,
        thread_id=job.thread_id,
        turn_number=job.turn_number,
        standalone_question=job.standalone_question,
        focus_field=job.focus_field,
        focus_fields=list(job.focus_fields),
    )


@router.post(
    "/ask",
    response_model=AskResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={200: {"model": AskUnsupportedResponse}},
)
async def ask(
    question_request: AskRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> AskAcceptedResponse | JSONResponse:
    started = time.perf_counter()
    if contains_personal_details(question_request.question):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=PRIVACY_MESSAGE)

    client_ip = request.client.host if request.client else "unknown"
    client_request_id = (
        str(question_request.client_request_id) if question_request.client_request_id else None
    )
    enforce_rate_limit(request)
    async with _ask_lock:
        existing = await get_idempotent_result(client_ip, client_request_id)
        if isinstance(existing, Job):
            return AskAcceptedResponse(
                job_id=existing.id,
                status="running",
                thread_id=existing.thread_id or "",
                turn_number=existing.turn_number or 1,
            )
        if isinstance(existing, dict):
            return JSONResponse(status_code=status.HTTP_200_OK, content=existing)

        thread = None
        if question_request.thread_id:
            thread = threads.get_thread(question_request.thread_id)
            if thread is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=THREAD_NOT_FOUND_MESSAGE,
                )
            if len(thread.turns) >= threads.MAX_THREAD_TURNS:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=THREAD_FULL_MESSAGE,
                )

        previous_language = thread.turns[-1].language if thread and thread.turns else None
        detected_language = _detect_question_language(
            question_request.question,
            question_request.ui_language,
            previous_language,
        )
        scope = classify_scope(
            question_request.question,
            detected_language,
            get_service_keywords_cached(),
        )

        is_followup = thread is not None
        turn_number = len(thread.turns) + 1 if thread is not None else None

        if not scope["supported"]:
            if thread is not None:
                threads.add_turn(
                    thread.id,
                    question=question_request.question,
                    standalone_question=question_request.question,
                    language=detected_language,
                    decision="unsupported",
                )
            response = AskUnsupportedResponse(
                status="unsupported",
                reason_code=str(scope["reason_code"]),
                question=question_request.question,
                detected_language=detected_language,
                suggested_question_key="business_permit_requirements",
                thread_id=thread.id if thread is not None else None,
                turn_number=turn_number,
            )
            payload = response.model_dump()
            response_ms = int((time.perf_counter() - started) * 1000)
            unsupported_trace = {
                "decision": "unsupported",
                "answered_with_context": False,
                "decision_counts": decision_counts("unsupported"),
            }
            try:
                if thread is not None:
                    log_query(
                        None,
                        detected_language,
                        response_ms,
                        "unsupported",
                        str(scope["reason_code"]),
                        trace=unsupported_trace,
                        thread_turn=turn_number,
                        is_followup=True,
                    )
                else:
                    log_query(
                        None,
                        detected_language,
                        response_ms,
                        "unsupported",
                        str(scope["reason_code"]),
                        trace=unsupported_trace,
                    )
            except Exception:
                pass
            if client_request_id:
                await store_idempotent_unsupported(client_ip, client_request_id, payload)
            return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

        standalone_question = question_request.question
        if thread is not None:
            standalone_question = followup.rewrite(
                question_request.question,
                thread.turns[-3:],
                detected_language,
            )
        focus_fields = detect_focus_fields(
            [question_request.question, standalone_question],
            detected_language,
        )

        created_thread = thread is None
        if created_thread:
            thread = threads.create_thread(question_request.ui_language)
            turn_number = 1
        assert thread is not None
        assert turn_number is not None

        job = await create_job(
            question=question_request.question,
            ui_language=question_request.ui_language,
            client_ip=client_ip,
            client_request_id=client_request_id,
            standalone_question=standalone_question,
            thread_id=thread.id,
            turn_number=turn_number,
            is_followup=is_followup,
            previous_language=previous_language,
            focus_field=focus_fields[0] if len(focus_fields) == 1 else None,
            focus_fields=focus_fields,
        )
        threads.add_turn(
            thread.id,
            question=question_request.question,
            standalone_question=standalone_question,
            job_id=job.id,
            language=detected_language,
        )
        background_tasks.add_task(run_job, job.id)
        return AskAcceptedResponse(
            job_id=job.id,
            status="running",
            thread_id=thread.id,
            turn_number=turn_number,
        )


@router.get("/ask/{job_id}/status", response_model=JobStatusResponse)
async def get_status(job_id: str) -> JobStatusResponse:
    job = await get_job(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_MESSAGE)
    return build_status_response(job)


@router.get("/ask/{job_id}/result", response_model=AskResultResponse)
async def get_result(job_id: str) -> AskResultResponse:
    job = await get_job(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_MESSAGE)
    if job.status != "completed" or job.result is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Answer is not ready yet.")
    if job.result.get("status") == "sufficient":
        return SufficientResult(**job.result)
    return InsufficientResult(**job.result)


@router.post("/ask/{job_id}/cancel", response_model=CancelResponse)
async def cancel(job_id: str) -> CancelResponse:
    job = await get_job(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_MESSAGE)
    await cancel_job(job_id)
    return CancelResponse(status="cancelled")


@router.get("/threads/{thread_id}", response_model=ThreadResponse)
async def get_thread(thread_id: str) -> ThreadResponse:
    thread = threads.get_thread(thread_id)
    if thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=THREAD_NOT_FOUND_MESSAGE)
    return ThreadResponse(**thread.payload())
