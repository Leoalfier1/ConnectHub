import asyncio
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Awaitable, Callable

from app.services import repository
from app.services.answer_text import ANSWER_INTRO_I18N
from app.services.constants import Language
from app.services.jobs import (
    Job,
    ServiceRef,
    cancel_job,
    complete_job,
    complete_step,
    fail_job,
    get_job,
    is_cancelled,
    set_detected_language,
    set_evidence_summary,
    set_result,
    set_service,
    start_step,
    update_step,
)
from app.services.language import detect_language
from app.services.limitation_text import build_limitation_texts
from app.services.query_log import log_query
from app.services.referral import build_referral
from app.services.topic import detect_requested_topics

logger = logging.getLogger(__name__)

try:
    STEP_MIN_MS = int(os.getenv("STEP_MIN_MS", "800"))
except ValueError:
    STEP_MIN_MS = 800

APP_ENV = os.getenv("APP_ENV", "production")
STEP_HOLD_STEP: int | None = None
STEP_HOLD_MS = 0.0
if APP_ENV == "development":
    step_hold = os.getenv("STEP_HOLD", "")
    match = re.fullmatch(r"([1-4]):(\d+(?:\.\d+)?)", step_hold)
    if match:
        STEP_HOLD_STEP = int(match.group(1))
        STEP_HOLD_MS = float(match.group(2)) * 1000

PADDING_INCREMENTS = 8
WORD_PATTERN = re.compile(r"[^\W\d_]+", re.UNICODE)
NORMALIZE_PATTERN = re.compile(r"[^\w\s]+", re.UNICODE)
STOPWORDS = {
    "ang", "mga", "sa", "ug", "ni", "mao", "unsa", "unsay", "ano", "the", "what",
    "are", "is", "of", "for", "to", "and", "paano", "kinahanglan", "requirements",
    "requirement", "fees", "bayad", "gasto",
}
DEFAULT_REQUIRED_FIELDS = ["requirements", "office", "fees", "processing_time", "conditions"]

StepAction = Callable[[Job], Awaitable[None]]


async def _apply_step_hold(job_id: str, step_number: int) -> bool:
    if STEP_HOLD_STEP != step_number or STEP_HOLD_MS <= 0:
        return True

    remaining_ms = STEP_HOLD_MS
    while remaining_ms > 0:
        if await is_cancelled(job_id):
            await cancel_job(job_id)
            return False
        slice_ms = min(500.0, remaining_ms)
        await asyncio.sleep(slice_ms / 1000)
        remaining_ms -= slice_ms

    if await is_cancelled(job_id):
        await cancel_job(job_id)
        return False
    return True


async def _run_step(job: Job, step_number: int, action: StepAction) -> bool:
    started = time.monotonic()
    await start_step(job.id, step_number)
    await action(job)
    if not await _apply_step_hold(job.id, step_number):
        return False

    remaining_ms = max(0, STEP_MIN_MS - int((time.monotonic() - started) * 1000))
    if remaining_ms:
        for increment in range(1, PADDING_INCREMENTS + 1):
            if await is_cancelled(job.id):
                await cancel_job(job.id)
                return False
            await asyncio.sleep(remaining_ms / PADDING_INCREMENTS / 1000)
            await update_step(job.id, step_number, increment / PADDING_INCREMENTS)

    if await is_cancelled(job.id):
        await cancel_job(job.id)
        return False
    await complete_step(job.id, step_number)
    return True


def _normalize(text: str) -> str:
    return " ".join(NORMALIZE_PATTERN.sub(" ", text.casefold()).split())


def _has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def _field_has_evidence(value: object) -> bool:
    if isinstance(value, dict):
        return any(_has_value(item) for item in value.values())
    return _has_value(value)


def _localized(mapping: object, lang: str) -> tuple[object, bool]:
    if not isinstance(mapping, dict):
        return (mapping, False) if mapping is not None else ("", False)
    for key in (lang, "*", "en"):
        if key in mapping and _has_value(mapping[key]):
            return mapping[key], key == "en" and lang != "en"
    return "", False


def _answer_language(job: Job) -> str:
    return job.detected_language or job.ui_language or "en"


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _service_ref(service: dict | None) -> dict | None:
    if service is None:
        return None
    return {"id": str(service["id"]), "name": str(service.get("name", ""))}


def _service_payload(service: dict | None, lang: str) -> dict | None:
    if service is None:
        return None
    title, fallback = _localized(service.get("name_i18n"), lang)
    return {
        "id": str(service["id"]),
        "name": str(service.get("name", "")),
        "title": str(title or service.get("name", "")),
        "_fallback": fallback,
    }


def _portal_payload(service: dict | None, lang: str) -> dict | None:
    if service is None or not service.get("portal_url"):
        return None
    description, _ = _localized(service.get("portal_description_i18n"), lang)
    return {
        "name": str(service.get("portal_name", "")),
        "description": str(description),
        "url": str(service.get("portal_url", "")),
        "display_url": str(service.get("portal_display_url") or ""),
    }


async def understand_question(job: Job) -> None:
    await set_detected_language(job.id, detect_language(job.question))


async def find_service(job: Job) -> None:
    # TODO: replace with LLM-based Service & Requirement Mapping (SAREC step 1).
    question = _normalize(job.question)
    best_service = None
    best_score = 0
    matched_keywords: list[str] = []

    for service in repository.get_services():
        keywords = [str(keyword) for keyword in (service.get("keywords") or []) if keyword]
        excluded = [_normalize(str(keyword)) for keyword in (service.get("exclude_keywords") or []) if keyword]
        if any(keyword and keyword in question for keyword in excluded):
            continue

        score = 0
        matches: list[str] = []
        for keyword in keywords:
            normalized = _normalize(keyword)
            if normalized and normalized in question:
                score += len(normalized)
                matches.append(keyword)
        if score > best_score:
            best_service = service
            best_score = score
            matched_keywords = matches

    if best_service is not None:
        await set_service(
            job.id,
            ServiceRef(id=str(best_service["id"]), name=str(best_service.get("name", ""))),
        )
    else:
        await set_service(job.id, None)

    await set_evidence_summary(
        job.id,
        {
            "mapping": {
                "service": _service_ref(best_service),
                "service_title": str(best_service.get("name", "")) if best_service else None,
                "required_fields": list(
                    best_service.get("required_fields") or DEFAULT_REQUIRED_FIELDS
                )
                if best_service
                else [],
                "matched_keywords": matched_keywords,
                "score": best_score,
            }
        },
    )


async def check_evidence(job: Job) -> None:
    # TODO: replace with Conditional Semantic Retrieval, Field-Level Evidence Assessment, Selective Retrieval and Evidence Completion Decision (SAREC steps 2-5).
    mapping = job.evidence_summary.get("mapping") if isinstance(job.evidence_summary, dict) else {}
    required_fields = list(mapping.get("required_fields") or DEFAULT_REQUIRED_FIELDS)
    service = repository.get_service_by_id(job.service.id) if job.service else None

    if service is None:
        assessment = [{"field": field, "status": "missing", "source_title": None, "section": None} for field in required_fields]
        summary = {
            "service": None,
            "required_fields": required_fields,
            "mapping": mapping,
            "retrieval": {"approved_passages": 0},
            "assessment": assessment,
            "sources": [],
            "missing_fields": required_fields,
            "reason_code": "no_service_match",
            "selective_retrieval": {"needed": False, "missing_fields": required_fields},
            "decision": {"status": "insufficient", "reason_code": "no_service_match", "all_fields_supported": False},
        }
        await set_evidence_summary(job.id, summary)
        return

    all_documents = repository.get_documents_for_service(job.service.id)
    documents = repository.get_approved_documents_for_service(job.service.id)
    reason_code = None
    if not documents:
        reason_code = "expired_source" if all_documents else "no_approved_documents"

    supported: dict[str, dict] = {}
    sources: dict[str, dict] = {}
    approved_passages = 0

    for document in documents:
        document_id = str(document["id"])
        chunks = repository.get_chunks_for_document(document_id)
        approved_passages += len(chunks)
        section_by_chunk = {str(chunk["id"]): str(chunk.get("section", "")) for chunk in chunks}
        sources[document_id] = {
            "id": document_id,
            "title": str(document.get("title", "")),
            "office": str(document.get("office", "")),
            "status": "approved",
            "is_sample": bool(document.get("is_sample", False)),
            "issue_date": str(document.get("effective_date") or "")[:10] or None,
            "valid_until": str(document.get("validity_until") or "")[:10] or None,
            "referenced_fields": [],
            "description": document.get("description"),
        }

        # Evidence criteria: a required field is supported only when an approved,
        # non-expired document has a non-empty value for it.
        for row in repository.get_document_fields(document_id):
            field = str(row.get("field_key", ""))
            if field not in required_fields or field in supported:
                continue
            if not _field_has_evidence(row.get("value")):
                continue
            chunk_id = str(row.get("evidence_chunk_id") or "")
            supported[field] = {
                "status": "supported",
                "value": row.get("value"),
                "document_id": document_id,
                "source_title": str(document.get("title", "")),
                "chunk_id": chunk_id or None,
                "section": section_by_chunk.get(chunk_id),
            }
            sources[document_id]["referenced_fields"].append(field)

    assessment = []
    missing_fields = []
    for field in required_fields:
        evidence = supported.get(field)
        if evidence is None:
            assessment.append({"field": field, "status": "missing", "source_title": None, "section": None})
            missing_fields.append(field)
        else:
            assessment.append(
                {
                    "field": field,
                    "status": "supported",
                    "source_title": evidence["source_title"],
                    "section": evidence["section"],
                }
            )

    if reason_code is None and missing_fields:
        reason_code = "missing_fields"
    all_supported = not missing_fields and reason_code is None

    summary = {
        "service": service,
        "required_fields": required_fields,
        "mapping": mapping,
        "retrieval": {"approved_passages": approved_passages},
        "assessment": assessment,
        "sources": list(sources.values()),
        "fields": supported,
        "missing_fields": missing_fields,
        "reason_code": reason_code,
        "selective_retrieval": {"needed": bool(missing_fields), "missing_fields": missing_fields},
        "decision": {
            "status": "sufficient" if all_supported else "insufficient",
            "reason_code": reason_code,
            "all_fields_supported": all_supported,
        },
    }
    await set_evidence_summary(job.id, summary)


async def prepare_answer(job: Job) -> None:
    lang = _answer_language(job)
    summary = job.evidence_summary if isinstance(job.evidence_summary, dict) else {}
    service = summary.get("service") if isinstance(summary.get("service"), dict) else None
    service_payload = _service_payload(service, lang)
    portal = _portal_payload(service, lang)
    checking_summary = {
        "mapping": summary.get("mapping") or {},
        "retrieval": summary.get("retrieval") or {},
        "assessment": summary.get("assessment") or [],
        "selective_retrieval": summary.get("selective_retrieval") or {},
        "decision": summary.get("decision") or {},
    }
    service_result = None
    if service_payload:
        service_result = {
            "id": service_payload["id"],
            "name": service_payload["name"],
            "title": service_payload["title"],
        }

    if summary.get("decision", {}).get("status") == "sufficient":
        fields = summary.get("fields") or {}
        intro, fallback = _localized(ANSWER_INTRO_I18N, lang)
        requirements, requirement_fallback = _localized(
            (fields.get("requirements") or {}).get("value"), lang
        )
        office_value, office_fallback = _localized((fields.get("office") or {}).get("value"), lang)
        fees_value, fees_fallback = _localized((fields.get("fees") or {}).get("value"), lang)
        processing_time, time_fallback = _localized(
            (fields.get("processing_time") or {}).get("value"), lang
        )
        conditions, conditions_fallback = _localized((fields.get("conditions") or {}).get("value"), lang)

        office = office_value if isinstance(office_value, dict) else {"name": str(office_value), "location": ""}
        fees = fees_value if isinstance(fees_value, dict) else {"amount": str(fees_value), "note": ""}
        language_fallback = any(
            [fallback, requirement_fallback, office_fallback, fees_fallback, time_fallback, conditions_fallback]
        ) or bool(service_payload and service_payload.get("_fallback"))

        result = {
            "status": "sufficient",
            "question": job.question,
            "detected_language": job.detected_language or job.ui_language or "en",
            "answer_language": lang,
            "language_fallback": language_fallback,
            "service": service_result,
            "answer": {
                "intro": str(intro),
                "requirements": [str(item) for item in requirements] if isinstance(requirements, list) else [],
                "office": {"name": str(office.get("name", "")), "location": str(office.get("location", ""))},
                "fees": {"amount": str(fees.get("amount", "")), "note": str(fees.get("note", ""))},
                "processing_time": str(processing_time),
                "conditions": str(conditions),
            },
            "is_sample": any(bool(source.get("is_sample")) for source in (summary.get("sources") or [])),
            "sources": summary.get("sources") or [],
            "official_portal": portal,
            "checking_summary": checking_summary,
            "generated_at": _timestamp(),
        }
    else:
        reason_code = str(summary.get("reason_code") or "missing_fields")
        requested_topics = detect_requested_topics(job.question, lang)
        subject = ""
        if isinstance(service, dict):
            subject, _ = _localized(service.get("name_i18n"), lang)
        texts = build_limitation_texts(
            reason_code,
            requested_topics,
            str(subject) if subject else None,
        )
        result = {
            "status": "insufficient",
            "reason_code": reason_code,
            "missing_fields": list(summary.get("missing_fields") or []),
            "question": job.question,
            "detected_language": job.detected_language or job.ui_language or "en",
            "answer_language": lang,
            "service": service_result,
            "requested_topics": requested_topics,
            "limitation": {"texts": texts},
            "referral": build_referral(service if isinstance(service, dict) else None),
            "official_portal": portal,
            "checking_summary": checking_summary,
            "generated_at": _timestamp(),
        }

    await set_result(job.id, result)


async def run_job(job_id: str) -> None:
    actions: list[StepAction] = [understand_question, find_service, check_evidence, prepare_answer]
    try:
        for step_number, action in enumerate(actions, start=1):
            if await is_cancelled(job_id):
                return
            current = await get_job(job_id)
            if current is None:
                return
            if not await _run_step(current, step_number, action):
                return

        response_ms = await complete_job(job_id, "Answer is ready.")
        if response_ms:
            final = await get_job(job_id)
            if final is not None:
                decision = (
                    "answered"
                    if final.result and final.result.get("status") == "sufficient"
                    else "insufficient"
                )
                reason_code = None
                service_id = None
                if final.result and final.result.get("status") == "insufficient":
                    reason_code = str(final.result.get("reason_code") or "missing_fields")
                    matched_service = final.result.get("service")
                    if isinstance(matched_service, dict):
                        service_id = str(matched_service.get("id") or "") or None
                log_query(
                    final.question,
                    final.detected_language or final.ui_language or "en",
                    response_ms,
                    decision,
                    reason_code,
                    service_id,
                )
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Pipeline failed for job %s", job_id)
        await fail_job(job_id, "We could not finish checking.")
