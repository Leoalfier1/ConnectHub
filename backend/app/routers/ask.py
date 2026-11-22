import asyncio
import time

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from fastapi.responses import JSONResponse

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
)
from app.services.jobs import (
    Job,
    cancel_job,
    create_job,
    get_idempotent_result,
    get_job,
    store_idempotent_unsupported,
)
from app.services.language import detect_language
from app.services.pipeline import run_job
from app.services.privacy import contains_personal_details
from app.services.query_log import log_query
from app.services.rate_limit import enforce_rate_limit
from app.services.repository import get_service_keywords_cached
from app.services.scope import classify_scope

router = APIRouter(prefix="/api", tags=["ask"])
_ask_lock = asyncio.Lock()

PRIVACY_MESSAGE = "Please remove personal details or passwords and try again."
NOT_FOUND_MESSAGE = "Job not found or expired."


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
            return AskAcceptedResponse(job_id=existing.id, status="running")
        if isinstance(existing, dict):
            return JSONResponse(status_code=status.HTTP_200_OK, content=existing)

        detected_language = detect_language(question_request.question)
        scope = classify_scope(
            question_request.question,
            detected_language,
            get_service_keywords_cached(),
        )
        if not scope["supported"]:
            response = AskUnsupportedResponse(
                status="unsupported",
                reason_code=str(scope["reason_code"]),
                question=question_request.question,
                detected_language=detected_language,
                suggested_question_key="business_permit_requirements",
            )
            payload = response.model_dump()
            response_ms = int((time.perf_counter() - started) * 1000)
            try:
                log_query(
                    None,
                    detected_language,
                    response_ms,
                    "unsupported",
                    str(scope["reason_code"]),
                )
            except Exception:
                pass
            if client_request_id:
                await store_idempotent_unsupported(client_ip, client_request_id, payload)
            return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

        job = await create_job(
            question=question_request.question,
            ui_language=question_request.ui_language,
            client_ip=client_ip,
            client_request_id=client_request_id,
        )
        background_tasks.add_task(run_job, job.id)
        return AskAcceptedResponse(job_id=job.id, status="running")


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
