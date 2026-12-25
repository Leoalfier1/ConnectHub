import asyncio
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Awaitable, Callable

from app.sarec import followup
from app.services import repository, threads
from app.services.answer_text import ANSWER_INTRO_I18N
from app.services.constants import Language
from app.services.document_evidence import localized_candidate, select_service_evidence
from app.services.jobs import (
    Job,
    ServiceRef,
    cancel_job,
    complete_job,
    complete_step,
    fail_job,
    get_job,
    is_cancelled,
    set_context_carried,
    set_detected_language,
    set_evidence_summary,
    set_result,
    set_service,
    set_standalone_question,
    start_step,
    update_step,
)
from app.sarec import field_specs
from app.sarec.assessment import assess_field, has_candidate_value
from app.sarec.decision import decide
from app.sarec.mapping import map_question, mapping_stats
from app.sarec.question_coverage import TOPIC_NOT_COVERED_REASON, topic_not_covered
from app.sarec.retrieval import (
    DEFAULT_TOP_K,
    build_field_queries,
    embed_field_queries,
    retrieve_for_field,
)
from app.sarec.selective import run_selective
from app.services.language import detect_followup_language, detect_language
from app.services.limitation_text import build_limitation_texts
from app.services.query_embedder import wait_for_model_ready
from app.services.query_log import decision_counts, log_query
from app.services.referral import build_compact_referral, build_referral
from app.services.short_answer import build_short_answer, build_short_notice
from app.services.topic import TOPIC_ORDER, detect_focus_fields, detect_requested_topics

logger = logging.getLogger(__name__)

CHECK_TIMING_KEYS = (
    "documents_ms",
    "fields_ms",
    "chunks_ms",
    "query_embedding_ms",
    "rpc_ms",
    "assessment_ms",
)

try:
    STEP_MIN_MS = int(os.getenv("STEP_MIN_MS", "800"))
except ValueError:
    STEP_MIN_MS = 800

MODEL_READY_TIMEOUT_SECONDS = 180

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


def _has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def _localized(mapping: object, lang: str) -> tuple[object, bool]:
    if not isinstance(mapping, dict):
        return (mapping, False) if mapping is not None else ("", False)
    for key in (lang, "*", "en"):
        if key in mapping and _has_value(mapping[key]):
            return mapping[key], key == "en" and lang != "en"
    if any(str(key) in (lang, "*", "en") for key in mapping):
        return "", False
    return mapping, False


def _answer_language(job: Job) -> str:
    return job.detected_language or job.ui_language or "en"


def _evidence_question(job: Job) -> str:
    return job.standalone_question or job.question


def _focus_fields(job: Job) -> list[str]:
    fields = list(job.focus_fields)
    if job.focus_field:
        fields.append(job.focus_field)
    detected = [field for field in fields if field in TOPIC_ORDER]
    if detected:
        return [field for field in TOPIC_ORDER if field in detected]
    lang = job.detected_language or job.ui_language or "en"
    return detect_focus_fields([job.question, _evidence_question(job)], lang)


def _detection_payload(job: Job) -> dict:
    summary = job.evidence_summary if isinstance(job.evidence_summary, dict) else {}
    detection = summary.get("detection")
    return detection if isinstance(detection, dict) else {}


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


def document_gate_reason(documents: list[dict]) -> str | None:
    if not documents:
        return "no_approved_documents"
    approved = [item for item in documents if item.get("status") == "approved"]
    if not approved:
        return "not_approved"
    published = [item for item in approved if item.get("published_at")]
    if not published:
        return "not_published"
    if not any(repository.is_public_document(item) for item in published):
        return "expired_source"
    return None


def _english_candidate(value: object) -> object:
    return localized_candidate(value)


def _candidate_values(documents: list[dict], service_id: str) -> tuple[dict, dict, str | None]:
    evidence = select_service_evidence(service_id, documents)
    return evidence.candidates, evidence.rows, evidence.document_id


async def _retrieve_field(
    service: dict,
    field: str,
    question: str,
    *,
    queries: list[str] | None = None,
    query_vectors: list[list[float]] | None = None,
    rpc_timings: dict[str, float | int] | None = None,
) -> tuple[list[dict], float, str | None]:
    started = time.perf_counter()
    passages = await asyncio.to_thread(
        retrieve_for_field,
        service,
        field,
        DEFAULT_TOP_K,
        question=question,
        queries=queries,
        query_vectors=query_vectors,
        rpc_timings=rpc_timings,
    )
    return passages, (time.perf_counter() - started) * 1000, getattr(passages, "error", None)


async def _assess_candidate(field: str, passages: list[dict], candidate: object) -> tuple[dict, float]:
    started = time.perf_counter()
    outcome = await asyncio.to_thread(assess_field, field, passages, candidate)
    return outcome, (time.perf_counter() - started) * 1000


def _english_service_name(service: dict) -> str:
    names = service.get("name_i18n")
    if isinstance(names, dict):
        for key in ("en", "*"):
            value = " ".join(str(names.get(key) or "").split())
            if value:
                return value
    return " ".join(str(service.get("name") or "").split()) or "service"


def _passage_metadata(passage: object) -> dict | None:
    if not isinstance(passage, dict):
        return None
    return {key: value for key, value in passage.items() if key != "content"} or None


def _skipped_assessment_outcome(
    field: str,
    passages: list[dict],
    candidate: object,
    *,
    reason_code: str | None = None,
) -> dict:
    best = max(
        (passage for passage in passages or [] if isinstance(passage, dict)),
        key=lambda passage: float(passage.get("similarity") or 0.0),
        default=None,
    )
    supported = has_candidate_value(candidate) and reason_code is None
    checks = {
        "similarity_ok": supported,
        "type_ok": supported,
        "corroborated": supported,
        "validity_ok": supported,
    }
    return {
        "status": "supported" if supported else "missing",
        "best_passage": best,
        "similarity": float(best.get("similarity") or 0.0) if best else 0.0,
        "coverage": 1.0 if supported else 0.0,
        "checks": checks,
        "reason": reason_code or ("ok" if supported else "no_candidate_value"),
        "assessment_skipped": True,
    }


def _retrieval_error_outcome(field: str) -> dict:
    return {
        "status": "missing",
        "best_passage": None,
        "similarity": 0.0,
        "coverage": 0.0,
        "checks": {
            "similarity_ok": False,
            "type_ok": False,
            "corroborated": False,
            "validity_ok": False,
        },
        "reason": "retrieval_error",
        "passed_rank": None,
        "evaluated_count": 0,
    }


def _check_timings(**overrides: float | int) -> dict:
    timings = {key: 0.0 for key in CHECK_TIMING_KEYS}
    timings["rpc_calls"] = 0
    for key, value in overrides.items():
        timings[key] = round(float(value), 2)
    return timings


def _unavailable_summary(
    job: Job,
    service: dict | None,
    mapping: dict,
    required_fields: list[str],
    reason_code: str,
    mode: str,
    max_rounds: int,
    top_k_round2: int,
) -> dict:
    assessment = [
        _skipped_assessment_outcome(field, [], None, reason_code=reason_code)
        for field in required_fields
    ]
    decision_started = time.perf_counter()
    decision = decide(service, assessment, public_gate_reason=reason_code)
    decision_ms = (time.perf_counter() - decision_started) * 1000
    decision["mode"] = mode
    return {
        "service": service,
        "required_fields": required_fields,
        "detection": _detection_payload(job),
        "mapping": mapping,
        "mapping_stats": mapping_stats(),
        "mode": mode,
        "retrieval": {
            "approved_passages": 0,
            "retrieved_passages": 0,
            "fields": {},
            "total_ms": 0.0,
            "top_k": DEFAULT_TOP_K,
            "top_k_round2": top_k_round2,
            "max_rounds": max_rounds,
            "errors": [],
        },
        "assessment": assessment,
        "sources": [],
        "fields": {},
        "missing_fields": list(decision["missing_fields"]),
        "reason_code": decision["reason_code"],
        "selective_retrieval": {
            "needed": False,
            "attempted": False,
            "max_rounds": max_rounds,
            "top_k": top_k_round2,
            "rounds": [],
            "resolved_fields": [],
            "remaining_fields": list(decision["missing_fields"]),
            "reason": reason_code,
        },
        "decision": decision,
        "timings": {
            **_check_timings(),
            "total_ms": 0.0,
            "retrieval_ms": 0.0,
            "selective_ms": 0.0,
            "decision_ms": round(decision_ms, 2),
        },
    }


def _mark_retrieval_unavailable(summary: dict) -> dict:
    summary["reason_code"] = "retrieval_unavailable"
    summary["decision"]["reason_code"] = "retrieval_unavailable"
    summary["selective_retrieval"]["reason"] = "retrieval_unavailable"
    return summary


def _model_timeout_summary(
    job: Job,
    service: dict | None,
    mapping: dict,
    required_fields: list[str],
    mode: str,
    max_rounds: int,
    top_k_round2: int,
) -> dict:
    summary = _unavailable_summary(
        job,
        service,
        mapping,
        required_fields,
        "retrieval_unavailable",
        mode,
        max_rounds,
        top_k_round2,
    )
    return _mark_retrieval_unavailable(summary)


async def understand_question(job: Job) -> None:
    if job.previous_language:
        detection = detect_followup_language(
            job.question,
            job.ui_language,
            job.previous_language,
        )
    else:
        detection = detect_language(job.question, job.ui_language)
    await set_detected_language(job.id, detection["language"])
    await set_evidence_summary(job.id, {"detection": detection})


async def find_service(job: Job) -> None:
    services = repository.get_services()
    language = _answer_language(job)
    mapping = await asyncio.to_thread(
        map_question,
        _evidence_question(job),
        language,
        services,
    )
    service_id = str(mapping.get("service_id") or "") or None
    best_service = next(
        (service for service in services if str(service.get("id") or "") == service_id),
        None,
    )
    context_carried = False

    if best_service is None and job.is_followup and job.thread_id:
        thread = threads.get_thread(job.thread_id)
        if thread is not None:
            carried = followup.carry_context(
                job.question,
                thread.turns[-3:],
                language,
                services=services,
            )
            if carried is not None:
                previous_service, carried_question = carried
                retry = await asyncio.to_thread(
                    map_question,
                    carried_question,
                    language,
                    services,
                )
                retry_id = str(retry.get("service_id") or "") or None
                retry_service = next(
                    (
                        service
                        for service in services
                        if str(service.get("id") or "") == retry_id
                    ),
                    None,
                )
                if retry_service is not None and str(retry_service.get("id")) != str(
                    previous_service.get("id")
                ):
                    carried = None
                elif retry_service is not None:
                    mapping = retry
                    best_service = retry_service
                    context_carried = True
                else:
                    mapping = dict(mapping)
                    mapping["method"] = "context_carry_over"
                    mapping["service_id"] = str(previous_service.get("id") or "") or None
                    best_service = previous_service
                    context_carried = True
                if carried is not None:
                    job.standalone_question = carried_question
                    await set_standalone_question(job.id, carried_question)

    await set_context_carried(job.id, context_carried)

    if best_service is not None:
        await set_service(
            job.id,
            ServiceRef(id=str(best_service["id"]), name=str(best_service.get("name", ""))),
        )
    else:
        await set_service(job.id, None)

    mapping_summary = {
        "service": _service_ref(best_service),
        "service_title": str(best_service.get("name", "")) if best_service else None,
        "required_fields": list(
            best_service.get("required_fields") or DEFAULT_REQUIRED_FIELDS
        )
        if best_service
        else [],
        "matched_keywords": list(mapping.get("matched_keywords") or []),
        "score": mapping.get("score", 0),
        "timings": dict(mapping.get("timings") or {}),
        "method": str(mapping.get("method") or "none"),
        "confidence": mapping.get("confidence", 0.0),
        "requested_fields": list(mapping.get("requested_fields") or []),
        "ambiguous": bool(mapping.get("ambiguous")),
        "alternatives": list(mapping.get("alternatives") or []),
        "context_carried": context_carried,
    }
    await set_evidence_summary(
        job.id,
        {
            "detection": _detection_payload(job),
            "mapping": mapping_summary,
        },
    )


async def check_evidence(job: Job) -> None:
    started_step = time.perf_counter()
    mode = field_specs.current_mode()
    max_rounds = field_specs.max_rounds()
    top_k_round2 = field_specs.top_k_round2()
    mapping = job.evidence_summary.get("mapping") if isinstance(job.evidence_summary, dict) else {}
    required_fields = list(mapping.get("required_fields") or DEFAULT_REQUIRED_FIELDS)
    service = repository.get_service_by_id(job.service.id) if job.service else None

    if not await wait_for_model_ready(MODEL_READY_TIMEOUT_SECONDS):
        summary = _model_timeout_summary(
            job,
            service,
            mapping,
            required_fields,
            mode,
            max_rounds,
            top_k_round2,
        )
        await set_evidence_summary(job.id, summary)
        return

    if service is None:
        assessment = [
            {
                "field": field,
                "status": "missing",
                "source_title": None,
                "section": None,
                "similarity": 0.0,
                "coverage": 0.0,
                "checks": {
                    "similarity_ok": False,
                    "type_ok": False,
                    "corroborated": False,
                    "validity_ok": False,
                },
                "reason": "no_service_match",
                "best_passage": None,
                "retrieval_ms": 0.0,
                "assessment_ms": 0.0,
                "queries": [],
                "attempts": [],
                "rounds": 0,
            }
            for field in required_fields
        ]
        decision_started = time.perf_counter()
        decision = decide(None, assessment)
        decision_ms = (time.perf_counter() - decision_started) * 1000
        decision["mode"] = mode
        summary = {
            "service": None,
            "required_fields": required_fields,
            "detection": _detection_payload(job),
            "mapping": mapping,
            "mapping_stats": mapping_stats(),
            "mode": mode,
            "retrieval": {"approved_passages": 0, "retrieved_passages": 0, "fields": {}, "total_ms": 0.0},
            "assessment": assessment,
            "sources": [],
            "fields": {},
            "missing_fields": required_fields,
            "reason_code": "no_service_match",
            "selective_retrieval": {
                "needed": False,
                "attempted": False,
                "max_rounds": max_rounds,
                "top_k": top_k_round2,
                "rounds": [],
                "resolved_fields": [],
                "remaining_fields": required_fields,
                "reason": "no_service_match",
            },
            "decision": decision,
            "timings": {
                **_check_timings(),
                "total_ms": 0.0,
                "retrieval_ms": 0.0,
                "selective_ms": 0.0,
                "decision_ms": round(decision_ms, 2),
            },
        }
        await set_evidence_summary(job.id, summary)
        return

    if topic_not_covered(
        _evidence_question(job),
        _answer_language(job),
        service=service,
        mapping=mapping,
    ):
        summary = _unavailable_summary(
            job,
            service,
            mapping,
            required_fields,
            TOPIC_NOT_COVERED_REASON,
            mode,
            max_rounds,
            top_k_round2,
        )
        summary["mapping"]["mapping_stats"] = mapping_stats()
        await set_evidence_summary(job.id, summary)
        return

    check_timings = _check_timings()
    documents_started = time.perf_counter()
    all_documents = repository.get_documents_for_service(job.service.id)
    documents = repository.get_approved_documents_for_service(job.service.id)
    check_timings["documents_ms"] = round((time.perf_counter() - documents_started) * 1000, 2)
    reason_code = document_gate_reason(all_documents)
    if not documents:
        if reason_code is None:
            reason_code = "expired_source"
    else:
        embedded_chunks = repository.count_embedded_chunks_for_service(job.service.id)
        if embedded_chunks is None:
            reason_code = "retrieval_unavailable"
        elif embedded_chunks == 0 and reason_code is None:
            reason_code = "no_approved_documents"

    if reason_code is not None:
        summary = _unavailable_summary(
            job,
            service,
            mapping,
            required_fields,
            reason_code,
            mode,
            max_rounds,
            top_k_round2,
        )
        if reason_code == "retrieval_unavailable":
            summary = _mark_retrieval_unavailable(summary)
        summary["mapping"]["mapping_stats"] = mapping_stats()
        await set_evidence_summary(job.id, summary)
        return

    fields_started = time.perf_counter()
    candidates, source_rows, candidate_document_id = _candidate_values(
        documents, str(job.service.id)
    )
    check_timings["fields_ms"] = round((time.perf_counter() - fields_started) * 1000, 2)
    sources: dict[str, dict] = {}
    approved_passages = 0

    chunks_started = time.perf_counter()
    chunks_by_document = repository.get_chunks_for_documents(
        [str(document["id"]) for document in documents if document.get("id")]
    )
    for document in documents:
        document_id = str(document["id"])
        chunks = chunks_by_document.get(document_id, [])
        approved_passages += len(chunks)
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
    check_timings["chunks_ms"] = round((time.perf_counter() - chunks_started) * 1000, 2)

    question = _evidence_question(job)
    planned_queries: dict[str, list[str]] = {
        field: build_field_queries(service, field, question) for field in required_fields
    }
    initial_queries: dict[str, list[str]] = {
        field: queries[:1] for field, queries in planned_queries.items()
    }
    embedding_started = time.perf_counter()
    try:
        initial_vectors = embed_field_queries(service, required_fields, question)
    except Exception as exc:
        logger.warning("Field query embedding unavailable: %s", type(exc).__name__)
        initial_vectors = {field: [[] for _ in queries] for field, queries in planned_queries.items()}
    finally:
        check_timings["query_embedding_ms"] = round(
            (time.perf_counter() - embedding_started) * 1000, 2
        )

    rpc_timings: dict[str, float | int] = {"rpc_ms": 0.0, "rpc_calls": 0}

    async def process_field(field: str) -> dict:
        queries = list(planned_queries.get(field) or [])
        passages, retrieval_ms, retrieval_error = await _retrieve_field(
            service,
            field,
            question,
            queries=queries,
            query_vectors=initial_vectors.get(field),
            rpc_timings=rpc_timings,
        )
        if retrieval_error is not None:
            outcome = _retrieval_error_outcome(field)
            assessment_ms = 0.0
        elif mode == "no_assessment":
            outcome = _skipped_assessment_outcome(
                field, passages, candidates.get(field), reason_code=reason_code
            )
            assessment_ms = 0.0
        else:
            outcome, assessment_ms = await _assess_candidate(field, passages, candidates.get(field))
            if reason_code is not None and str(outcome.get("status") or "missing") != "supported":
                outcome = dict(outcome)
                outcome["reason"] = reason_code
        return {
            "field": field,
            "queries": list(initial_queries.get(field) or []),
            "passages": passages,
            "outcome": outcome,
            "retrieval_ms": retrieval_ms,
            "assessment_ms": assessment_ms,
            "retrieval_error": retrieval_error,
        }

    retrieval_started = time.perf_counter()
    results = await asyncio.gather(*(process_field(field) for field in required_fields))
    retrieval_ms_total = (time.perf_counter() - retrieval_started) * 1000

    outcomes: dict[str, dict] = {}
    attempts_by_field: dict[str, list[dict]] = {}
    retrieval_fields: dict[str, dict] = {}
    retrieved_passages = 0
    assessment_ms_total = 0.0
    selective_ms_total = 0.0

    for result in results:
        field = str(result["field"])
        passages = list(result["passages"])
        outcome = dict(result["outcome"])
        queries = list(result["queries"])
        retrieval_ms = float(result["retrieval_ms"])
        assessment_ms = float(result["assessment_ms"])
        retrieval_error = result.get("retrieval_error")
        retrieved_passages += len(passages)
        assessment_ms_total += assessment_ms
        outcomes[field] = outcome
        attempts_by_field[field] = [
            {
                "round": 0,
                "queries": queries,
                "passages": len(passages),
                "retrieval_ms": round(retrieval_ms, 2),
                "assessment_ms": round(assessment_ms, 2),
                "status": str(outcome.get("status") or "missing"),
                "reason": str(outcome.get("reason") or "missing"),
                "similarity": float(outcome.get("similarity") or 0.0),
                "coverage": float(outcome.get("coverage") or 0.0),
                "checks": dict(outcome.get("checks") or {}),
                "best_passage": _passage_metadata(outcome.get("best_passage")),
            }
        ]
        retrieval_fields[field] = {
            "queries": queries,
            "passages": len(passages),
            "attempts": 1,
            "retrieval_ms": round(retrieval_ms, 2),
            "assessment_ms": round(assessment_ms, 2),
            "error": retrieval_error,
        }

    missing_fields = [
        field for field in required_fields if outcomes.get(field, {}).get("status") != "supported"
    ]
    selective = {
        "needed": bool(missing_fields),
        "attempted": False,
        "max_rounds": max_rounds,
        "top_k": top_k_round2,
        "rounds": [],
        "resolved_fields": [],
        "remaining_fields": list(missing_fields),
        "reason": None,
    }

    selective_reason: str | None = None
    if mode != "full":
        selective_reason = "disabled_by_mode"
    elif not missing_fields:
        selective_reason = "no_unresolved_fields"
    elif approved_passages < DEFAULT_TOP_K:
        selective_reason = "all_chunks_retrieved"

    if selective_reason is not None:
        selective["reason"] = selective_reason
    else:
        selective_started = time.perf_counter()
        selective_result = await run_selective(
            service,
            missing_fields,
            candidates,
            initial_queries,
            rpc_timings=rpc_timings,
            max_rounds=max_rounds,
            top_k=top_k_round2,
        )
        selective_ms_total = (time.perf_counter() - selective_started) * 1000
        for key in ("attempted", "rounds", "resolved_fields", "remaining_fields"):
            selective[key] = selective_result[key]
        selective["reason"] = selective_result.get("reason")
        for round_result in selective_result["rounds"]:
            for trace in round_result["results"]:
                field = str(trace["field"])
                attempts_by_field.setdefault(field, []).append(trace)
                stats = retrieval_fields.setdefault(
                    field,
                    {"queries": [], "passages": 0, "attempts": 0, "retrieval_ms": 0.0, "assessment_ms": 0.0},
                )
                stats["passages"] = int(stats.get("passages") or 0) + int(trace.get("passages") or 0)
                stats["attempts"] = int(stats.get("attempts") or 0) + 1
                stats["retrieval_ms"] = round(
                    float(stats.get("retrieval_ms") or 0.0) + float(trace.get("retrieval_ms") or 0.0), 2
                )
                stats["assessment_ms"] = round(
                    float(stats.get("assessment_ms") or 0.0) + float(trace.get("assessment_ms") or 0.0), 2
                )
                retrieved_passages += int(trace.get("passages") or 0)
        selective_timings = selective_result.get("timings") or {}
        retrieval_ms_total += float(selective_timings.get("retrieval_ms") or 0.0)
        assessment_ms_total += float(selective_timings.get("assessment_ms") or 0.0)
        check_timings["query_embedding_ms"] = round(
            check_timings["query_embedding_ms"] + float(selective_timings.get("embedding_ms") or 0.0), 2
        )
        outcomes.update(selective_result["outcomes"])
        missing_fields = [
            field for field in required_fields if outcomes.get(field, {}).get("status") != "supported"
        ]
        selective["remaining_fields"] = list(missing_fields)

    assessment: list[dict] = []
    fields: dict[str, dict] = {}
    for field in required_fields:
        outcome = outcomes.get(field, {})
        best = outcome.get("best_passage") if isinstance(outcome.get("best_passage"), dict) else {}
        best_payload = _passage_metadata(best)
        document_id = str(best.get("document_id") or "") or str(candidate_document_id or "")
        source = sources.get(document_id)
        if source is None and isinstance(best.get("document"), dict):
            document = dict(best["document"])
            source = {
                "id": document_id,
                "title": str(document.get("title") or ""),
                "office": "",
                "status": str(document.get("status") or "approved"),
                "is_sample": False,
                "issue_date": None,
                "valid_until": str(document.get("validity_until") or "")[:10] or None,
                "referenced_fields": [],
                "description": None,
            }
            sources[document_id] = source

        source_title = (
            str(source.get("title") or best.get("title") or "")
            if source
            else str(best.get("title") or "")
        )
        section = str(best.get("section") or "")
        attempts = list(attempts_by_field.get(field) or [])
        assessment.append(
            {
                "field": field,
                "status": str(outcome.get("status") or "missing"),
                "source_title": source_title or None,
                "section": section or None,
                "similarity": float(outcome.get("similarity") or 0.0),
                "coverage": float(outcome.get("coverage") or 0.0),
                "checks": dict(outcome.get("checks") or {}),
                "reason": str(outcome.get("reason") or "missing"),
                "best_passage": best_payload,
                "retrieval_ms": float(retrieval_fields.get(field, {}).get("retrieval_ms") or 0.0),
                "assessment_ms": float(retrieval_fields.get(field, {}).get("assessment_ms") or 0.0),
                "queries": list(retrieval_fields.get(field, {}).get("queries") or []),
                "attempts": attempts,
                "rounds": max(0, len(attempts) - 1),
                "assessment_skipped": bool(outcome.get("assessment_skipped")),
            }
        )

        if str(outcome.get("status") or "missing") == "supported":
            row = source_rows.get(field) or {}
            fields[field] = {
                "status": "supported",
                "value": row.get("value"),
                "document_id": document_id or None,
                "source_title": source_title or None,
                "chunk_id": best.get("id") or None,
                "section": section or None,
            }
            if source is not None and field not in source["referenced_fields"]:
                source["referenced_fields"].append(field)

    decision_started = time.perf_counter()
    decision = decide(service, assessment, public_gate_reason=reason_code)
    decision_ms = (time.perf_counter() - decision_started) * 1000
    decision["mode"] = mode
    retrieval_errors = [
        field
        for field in required_fields
        if str(outcomes.get(field, {}).get("reason") or "") == "retrieval_error"
    ]
    total_ms = (time.perf_counter() - started_step) * 1000
    check_timings["rpc_ms"] = round(float(rpc_timings.get("rpc_ms") or 0.0), 2)
    check_timings["rpc_calls"] = int(rpc_timings.get("rpc_calls") or 0)
    check_timings["assessment_ms"] = round(assessment_ms_total, 2)

    summary = {
        "service": service,
        "required_fields": required_fields,
        "detection": _detection_payload(job),
        "mapping": mapping,
        "mapping_stats": mapping_stats(),
        "mode": mode,
        "retrieval": {
            "approved_passages": approved_passages,
            "retrieved_passages": retrieved_passages,
            "fields": retrieval_fields,
            "total_ms": round(retrieval_ms_total, 2),
            "top_k": DEFAULT_TOP_K,
            "top_k_round2": top_k_round2,
            "max_rounds": max_rounds,
            "errors": retrieval_errors,
        },
        "assessment": assessment,
        "sources": list(sources.values()),
        "fields": fields,
        "missing_fields": list(decision["missing_fields"]),
        "reason_code": decision["reason_code"],
        "selective_retrieval": selective,
        "decision": decision,
        "timings": {
            **check_timings,
            "total_ms": round(total_ms, 2),
            "retrieval_ms": round(retrieval_ms_total, 2),
            "selective_ms": round(selective_ms_total, 2),
            "decision_ms": round(decision_ms, 2),
        },
    }
    await set_evidence_summary(job.id, summary)


async def prepare_answer(job: Job) -> None:
    lang = _answer_language(job)
    summary = job.evidence_summary if isinstance(job.evidence_summary, dict) else {}
    service = summary.get("service") if isinstance(summary.get("service"), dict) else None
    service_payload = _service_payload(service, lang)
    portal = _portal_payload(service, lang)
    decision_summary = summary.get("decision") if isinstance(summary.get("decision"), dict) else {}
    checking_summary = {
        "mode": str(summary.get("mode") or decision_summary.get("mode") or "full"),
        "detection": summary.get("detection") or {},
        "mapping": summary.get("mapping") or {},
        "retrieval": summary.get("retrieval") or {},
        "assessment": summary.get("assessment") or [],
        "selective_retrieval": summary.get("selective_retrieval") or {},
        "decision": decision_summary,
        "timings": summary.get("timings") or {},
    }
    service_result = None
    if service_payload:
        service_result = {
            "id": service_payload["id"],
            "name": service_payload["name"],
            "title": service_payload["title"],
        }

    focus_fields = _focus_fields(job)
    if decision_summary.get("status") == "sufficient":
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
            "thread_id": job.thread_id,
            "turn_number": job.turn_number,
            "standalone_question": job.standalone_question,
            "focus_field": focus_fields[0] if len(focus_fields) == 1 else None,
            "focus_fields": focus_fields,
            "context_carried": bool(job.context_carried),
        }
        result["short_answer"] = build_short_answer(result, focus_fields, lang)
    else:
        reason_code = str(
            decision_summary.get("reason_code") or summary.get("reason_code") or "missing_fields"
        )
        requested_topics = detect_requested_topics(_evidence_question(job), lang)
        subject = ""
        if isinstance(service, dict):
            subject, _ = _localized(service.get("name_i18n"), lang)
        texts = build_limitation_texts(
            reason_code,
            requested_topics,
            str(subject) if subject else None,
        )
        referral = build_referral(service if isinstance(service, dict) else None)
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
            "referral": referral,
            "official_portal": portal,
            "checking_summary": checking_summary,
            "generated_at": _timestamp(),
            "thread_id": job.thread_id,
            "turn_number": job.turn_number,
            "standalone_question": job.standalone_question,
            "focus_field": focus_fields[0] if len(focus_fields) == 1 else None,
            "focus_fields": focus_fields,
            "context_carried": bool(job.context_carried),
        }
        result["short_notice"] = build_short_notice(result, focus_fields, lang)
        result["compact_referral"] = build_compact_referral(referral)

    await set_result(job.id, result)


def _decision_trace(final: Job) -> dict:
    summary = final.evidence_summary if isinstance(final.evidence_summary, dict) else {}
    result = final.result if isinstance(final.result, dict) else {}
    decision = summary.get("decision") if isinstance(summary.get("decision"), dict) else {}
    mapping = summary.get("mapping") if isinstance(summary.get("mapping"), dict) else {}
    selective = summary.get("selective_retrieval") if isinstance(summary.get("selective_retrieval"), dict) else {}
    assessment = summary.get("assessment") if isinstance(summary.get("assessment"), list) else []
    timings = summary.get("timings") if isinstance(summary.get("timings"), dict) else {}
    mode = str(summary.get("mode") or decision.get("mode") or "full")
    matched_service = result.get("service") if isinstance(result.get("service"), dict) else {}
    service_id = str(matched_service.get("id") or "") or str(decision.get("service_id") or "") or None
    answer_decision = str(result.get("status") or decision.get("status") or "insufficient")
    logged_decision = "answered" if answer_decision == "sufficient" else answer_decision
    answered_with_context = logged_decision == "answered" and bool(final.context_carried)
    return {
        "decision": answer_decision,
        "logged_decision": logged_decision,
        "answered_with_context": answered_with_context,
        "decision_counts": decision_counts(logged_decision, bool(final.context_carried)),
        "mode": mode,
        "reason_code": (
            None
            if str(result.get("status") or decision.get("status") or "") == "sufficient"
            else str(decision.get("reason_code") or result.get("reason_code") or "missing_fields")
        ),
        "service_id": service_id,
        "mapping_method": str(mapping.get("method") or "none"),
        "required_fields": [str(field) for field in mapping.get("required_fields") or []],
        "missing_fields": [str(field) for field in decision.get("missing_fields") or result.get("missing_fields") or []],
        "field_reasons": {
            str(field): str(reason)
            for field, reason in (decision.get("field_reasons") or {}).items()
        },
        "assessment": [
            {
                "field": str(item.get("field") or ""),
                "status": str(item.get("status") or "missing"),
                "reason": str(item.get("reason") or "missing"),
                "checks": dict(item.get("checks") or {}),
                "similarity": float(item.get("similarity") or 0.0),
                "coverage": float(item.get("coverage") or 0.0),
                "rounds": int(item.get("rounds") or 0),
                "retrieval_ms": float(item.get("retrieval_ms") or 0.0),
                "assessment_ms": float(item.get("assessment_ms") or 0.0),
            }
            for item in assessment
            if isinstance(item, dict)
        ],
        "selective_retrieval": {
            "attempted": bool(selective.get("attempted")),
            "rounds": len(selective.get("rounds") or []),
            "resolved_fields": [str(field) for field in selective.get("resolved_fields") or []],
            "remaining_fields": [str(field) for field in selective.get("remaining_fields") or []],
            "reason": str(selective.get("reason") or "") or None,
        },
        "timings": {
            **{
                key: float(timings.get(key) or 0.0)
                for key in CHECK_TIMING_KEYS
            },
            "rpc_calls": int(timings.get("rpc_calls") or 0),
            "total_ms": float(timings.get("total_ms") or 0.0),
            "retrieval_ms": float(timings.get("retrieval_ms") or 0.0),
            "assessment_ms": float(timings.get("assessment_ms") or 0.0),
        },
    }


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
                service_title = None
                matched_service = final.result.get("service") if final.result else None
                if isinstance(matched_service, dict):
                    service_id = str(matched_service.get("id") or "") or None
                    title = matched_service.get("title") or matched_service.get("name")
                    service_title = str(title) if title else None
                if final.result and final.result.get("status") == "insufficient":
                    reason_code = str(final.result.get("reason_code") or "missing_fields")
                if final.thread_id is not None:
                    threads.complete_turn(
                        final.thread_id,
                        job_id=final.id,
                        service_id=service_id,
                        service_title=service_title,
                        decision=str(final.result.get("status") or "insufficient")
                        if final.result
                        else "insufficient",
                    )
                trace = _decision_trace(final)
                log_query(
                    None,
                    final.detected_language or final.ui_language or "en",
                    response_ms,
                    decision,
                    reason_code,
                    service_id,
                    trace=trace,
                    sarec_mode=str(trace.get("mode") or "full"),
                    thread_turn=final.turn_number,
                    is_followup=final.is_followup,
                )
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Pipeline failed for job %s", job_id)
        await fail_job(job_id, "We could not finish checking.")
