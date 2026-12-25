import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

from app.services.constants import Language

JobStatusValue = Literal["running", "completed", "failed", "cancelled"]
StepKey = Literal["understanding", "finding_service", "checking_evidence", "preparing_answer"]
StepState = Literal["pending", "in_progress", "done"]

TTL_SECONDS = 30 * 60
TOTAL_STEPS = 4
STEP_KEYS: tuple[StepKey, ...] = (
    "understanding",
    "finding_service",
    "checking_evidence",
    "preparing_answer",
)


@dataclass
class JobStep:
    key: StepKey
    status: StepState = "pending"


@dataclass
class ServiceRef:
    id: str
    name: str


@dataclass
class Job:
    id: str
    question: str
    ui_language: Language
    client_ip: str
    detected_language: Language | None = None
    status: JobStatusValue = "running"
    current_step: int = 1
    steps: list[JobStep] = field(default_factory=lambda: [JobStep(key) for key in STEP_KEYS])
    progress: int = 0
    message: str | None = None
    result: dict[str, object] | None = None
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None
    started_ms: float = field(default_factory=time.monotonic)
    fraction: float = 0.0
    service: ServiceRef | None = None
    evidence_summary: dict[str, object] = field(default_factory=dict)
    standalone_question: str | None = None
    thread_id: str | None = None
    turn_number: int | None = None
    is_followup: bool = False
    previous_language: Language | None = None
    focus_field: str | None = None
    focus_fields: list[str] = field(default_factory=list)
    context_carried: bool = False


_jobs: dict[str, Job] = {}
_idempotency: dict[tuple[str, str], tuple[str | dict[str, object], datetime]] = {}
_lock = asyncio.Lock()


def _progress_value(job: Job) -> int:
    if job.status == "completed":
        return 100
    completed = sum(1 for step in job.steps if step.status == "done")
    if job.status in ("failed", "cancelled"):
        return round(completed / TOTAL_STEPS * 100)
    fraction = job.fraction if job.current_step <= TOTAL_STEPS else 0.0
    return round((completed + fraction * 0.96) / TOTAL_STEPS * 100)


def _snapshot(job: Job) -> Job:
    return Job(
        id=job.id,
        question=job.question,
        ui_language=job.ui_language,
        client_ip=job.client_ip,
        detected_language=job.detected_language,
        status=job.status,
        current_step=job.current_step,
        steps=[JobStep(step.key, step.status) for step in job.steps],
        progress=job.progress,
        message=job.message,
        result=dict(job.result) if job.result is not None else None,
        error=job.error,
        created_at=job.created_at,
        finished_at=job.finished_at,
        started_ms=job.started_ms,
        fraction=job.fraction,
        service=job.service,
        evidence_summary=dict(job.evidence_summary),
        standalone_question=job.standalone_question,
        thread_id=job.thread_id,
        turn_number=job.turn_number,
        is_followup=job.is_followup,
        previous_language=job.previous_language,
        focus_field=job.focus_field,
        focus_fields=list(job.focus_fields),
        context_carried=job.context_carried,
    )


async def cleanup_expired() -> None:
    now = datetime.now(timezone.utc)
    async with _lock:
        expired = [job_id for job_id, job in _jobs.items() if (now - job.created_at).total_seconds() > TTL_SECONDS]
        for job_id in expired:
            del _jobs[job_id]
        expired_keys = [
            key
            for key, (_, created_at) in _idempotency.items()
            if (now - created_at).total_seconds() > TTL_SECONDS
        ]
        for key in expired_keys:
            del _idempotency[key]


def idempotency_key(client_ip: str, client_request_id: str) -> tuple[str, str]:
    return (client_ip, client_request_id)


async def get_idempotent_result(
    client_ip: str,
    client_request_id: str | None,
) -> Job | dict[str, object] | None:
    if not client_request_id:
        return None
    await cleanup_expired()
    key = idempotency_key(client_ip, client_request_id)
    async with _lock:
        entry = _idempotency.get(key)
        if entry is None:
            return None
        value = entry[0]
        if isinstance(value, dict):
            return dict(value)
        job = _jobs.get(value)
        if job is None:
            del _idempotency[key]
            return None
        return _snapshot(job)


async def get_idempotent_job(client_ip: str, client_request_id: str | None) -> Job | None:
    result = await get_idempotent_result(client_ip, client_request_id)
    return result if isinstance(result, Job) else None


async def store_idempotent_unsupported(
    client_ip: str,
    client_request_id: str,
    response: dict[str, object],
) -> None:
    await cleanup_expired()
    key = idempotency_key(client_ip, client_request_id)
    async with _lock:
        _idempotency[key] = (dict(response), datetime.now(timezone.utc))


async def create_job(
    question: str,
    ui_language: Language,
    client_ip: str,
    client_request_id: str | None = None,
    *,
    standalone_question: str | None = None,
    thread_id: str | None = None,
    turn_number: int | None = None,
    is_followup: bool = False,
    previous_language: Language | str | None = None,
    focus_field: str | None = None,
    focus_fields: list[str] | None = None,
) -> Job:
    await cleanup_expired()
    key = idempotency_key(client_ip, client_request_id) if client_request_id else None
    async with _lock:
        if key is not None:
            entry = _idempotency.get(key)
            if entry is not None:
                value = entry[0]
                if isinstance(value, dict):
                    raise RuntimeError("Idempotency key belongs to an unsupported response")
                existing = _jobs.get(value)
                if existing is not None:
                    return _snapshot(existing)
                del _idempotency[key]
        job = Job(
            id=str(uuid.uuid4()),
            question=question,
            ui_language=ui_language,
            client_ip=client_ip,
            standalone_question=standalone_question,
            thread_id=thread_id,
            turn_number=turn_number,
            is_followup=is_followup,
            previous_language=previous_language if previous_language in ("ceb", "fil", "en") else None,
            focus_field=focus_field,
            focus_fields=list(focus_fields or []),
        )
        _jobs[job.id] = job
        if key is not None:
            _idempotency[key] = (job.id, job.created_at)
    return _snapshot(job)


async def get_job(job_id: str) -> Job | None:
    await cleanup_expired()
    async with _lock:
        job = _jobs.get(job_id)
        return _snapshot(job) if job is not None else None


async def is_cancelled(job_id: str) -> bool:
    async with _lock:
        job = _jobs.get(job_id)
        return job is None or job.status == "cancelled"


async def start_step(job_id: str, step_number: int) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is None or job.status != "running":
            return
        step_number = max(1, min(TOTAL_STEPS, step_number))
        job.current_step = step_number
        job.fraction = 0.0
        job.steps[step_number - 1].status = "in_progress"
        job.progress = _progress_value(job)


async def update_step(job_id: str, step_number: int, fraction: float) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is None or job.status != "running":
            return
        step_number = max(1, min(TOTAL_STEPS, step_number))
        job.current_step = step_number
        job.fraction = max(0.0, min(1.0, fraction))
        job.steps[step_number - 1].status = "in_progress"
        job.progress = _progress_value(job)


async def complete_step(job_id: str, step_number: int) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is None or job.status != "running":
            return
        step_number = max(1, min(TOTAL_STEPS, step_number))
        job.steps[step_number - 1].status = "done"
        job.current_step = min(TOTAL_STEPS, step_number + 1)
        job.fraction = 0.0
        job.progress = _progress_value(job)


async def set_detected_language(job_id: str, detected_language: Language) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is not None:
            job.detected_language = detected_language


async def set_service(job_id: str, service: ServiceRef | None) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is not None:
            job.service = service


async def set_standalone_question(job_id: str, standalone_question: str) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is not None:
            job.standalone_question = standalone_question


async def set_context_carried(job_id: str, carried: bool) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is not None:
            job.context_carried = carried


async def set_evidence_summary(job_id: str, summary: dict[str, object]) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is not None:
            job.evidence_summary = summary


async def set_result(job_id: str, result: dict[str, object]) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is not None:
            job.result = result


async def complete_job(job_id: str, message: str) -> int:
    async with _lock:
        job = _jobs.get(job_id)
        if job is None or job.status != "running":
            return 0
        response_ms = int((time.monotonic() - job.started_ms) * 1000)
        job.status = "completed"
        job.current_step = TOTAL_STEPS
        for step in job.steps:
            step.status = "done"
        job.fraction = 1.0
        job.progress = 100
        job.message = message
        job.finished_at = datetime.now(timezone.utc)
        if job.result is None:
            job.result = {
                "status": "insufficient",
                "reason_code": "missing_fields",
                "missing_fields": [],
                "question": job.question,
                "detected_language": job.detected_language or job.ui_language,
                "service": {"id": job.service.id, "name": job.service.name} if job.service else None,
                "official_portal": None,
                "checking_summary": {},
                "thread_id": job.thread_id,
                "turn_number": job.turn_number,
                "standalone_question": job.standalone_question,
                "focus_field": job.focus_field,
                "focus_fields": list(job.focus_fields),
            }
        return response_ms


async def fail_job(job_id: str, error: str) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is None or job.status != "running":
            return
        job.status = "failed"
        job.error = error
        job.finished_at = datetime.now(timezone.utc)


async def cancel_job(job_id: str) -> None:
    async with _lock:
        job = _jobs.get(job_id)
        if job is None or job.status != "running":
            return
        job.status = "cancelled"
        job.finished_at = datetime.now(timezone.utc)
