from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

from app.sarec import fields as field_utils
from app.sarec.decision import decide
from app.sarec.mapping import map_question
from app.sarec.question_coverage import TOPIC_NOT_COVERED_REASON, topic_not_covered
from app.services import repository
from app.services.document_evidence import localized_candidate, select_service_evidence
from app.services.jobs import create_job, get_job, set_detected_language, set_evidence_summary
from app.services.language import detect_followup_language, detect_language
from app.services.privacy import contains_personal_details
from app.services.scope import classify_scope
from app.services import pipeline


@dataclass
class BaselineContext:
    question: str
    ui_language: str
    thread_context: list[dict]
    detection: dict
    language: str
    services: list[dict]
    mapping: dict
    service: dict | None
    required_fields: list[str]
    all_documents: list[dict]
    documents: list[dict]
    gate_reason: str | None
    candidates: dict
    rows: dict
    evidence_document_id: str | None
    timings: dict
    scope: dict
    block_reason: str | None = None


def _previous_language(thread_context: list[dict] | None) -> str | None:
    for turn in reversed(list(thread_context or [])):
        if not isinstance(turn, dict):
            continue
        language = turn.get("language") or turn.get("detected_language")
        if language in ("ceb", "fil", "en"):
            return str(language)
    return None


def _new_timings() -> dict:
    return {
        "documents_ms": 0.0,
        "fields_ms": 0.0,
        "chunks_ms": 0.0,
        "query_embedding_ms": 0.0,
        "rpc_ms": 0.0,
        "rpc_calls": 0,
        "assessment_ms": 0.0,
    }


async def build_context(
    question: str,
    ui_language: str,
    thread_context: list[dict] | None = None,
    *,
    mapping: dict | None = None,
    detection: dict | None = None,
    scope: dict | None = None,
    services: list[dict] | None = None,
) -> BaselineContext:
    turns = [turn for turn in (thread_context or []) if isinstance(turn, dict)]
    previous_language = _previous_language(turns)
    if detection is not None:
        resolved_detection = dict(detection)
    elif previous_language:
        resolved_detection = dict(detect_followup_language(question, ui_language, previous_language))
    else:
        resolved_detection = dict(detect_language(question, ui_language))
    language = str(resolved_detection.get("language") or ui_language or "en")

    resolved_services = list(services) if services is not None else repository.get_services()
    resolved_scope = dict(scope) if scope is not None else dict(
        classify_scope(question, language, repository.get_service_keywords_cached())
    )
    privacy_blocked = contains_personal_details(question)
    scope_blocked = not bool(resolved_scope.get("supported"))
    block_reason = "privacy" if privacy_blocked else (
        str(resolved_scope.get("reason_code") or "off_topic") if scope_blocked else None
    )

    resolved_mapping = dict(mapping) if mapping is not None else {}
    if not block_reason and not resolved_mapping:
        resolved_mapping = dict(await asyncio.to_thread(map_question, question, language, resolved_services))

    service_id = str(resolved_mapping.get("service_id") or "") or None
    service = next(
        (
            item
            for item in resolved_services
            if service_id and str(item.get("id") or "") == service_id
        ),
        None,
    )
    required_fields = (
        [str(item) for item in service.get("required_fields") or []]
        if service is not None
        else []
    )
    from app.services.pipeline import DEFAULT_REQUIRED_FIELDS

    if service is not None and not required_fields:
        required_fields = list(DEFAULT_REQUIRED_FIELDS)

    all_documents: list[dict] = []
    documents: list[dict] = []
    gate_reason: str | None = None
    candidates: dict = {}
    rows: dict = {}
    evidence_document_id: str | None = None
    timings = _new_timings()
    if service is not None:
        if topic_not_covered(
            question,
            language,
            service=service,
            mapping=resolved_mapping,
        ):
            gate_reason = TOPIC_NOT_COVERED_REASON
        else:
            documents_started = time.perf_counter()
            all_documents = repository.get_documents_for_service(str(service["id"]))
            documents = repository.get_approved_documents_for_service(str(service["id"]))
            timings["documents_ms"] = round((time.perf_counter() - documents_started) * 1000, 2)
            gate_reason = pipeline.document_gate_reason(all_documents)
            fields_started = time.perf_counter()
            evidence = select_service_evidence(str(service["id"]), documents)
            timings["fields_ms"] = round((time.perf_counter() - fields_started) * 1000, 2)
            candidates = {
                str(key): localized_candidate(value)
                for key, value in evidence.candidates.items()
            }
            rows = evidence.rows
            evidence_document_id = evidence.document_id

    return BaselineContext(
        question=question,
        ui_language=ui_language,
        thread_context=turns,
        detection=resolved_detection,
        language=language,
        services=resolved_services,
        mapping=resolved_mapping,
        service=service,
        required_fields=required_fields,
        all_documents=all_documents,
        documents=documents,
        gate_reason=gate_reason,
        candidates=candidates,
        rows=rows,
        evidence_document_id=evidence_document_id,
        timings=timings,
        scope=resolved_scope,
        block_reason=block_reason,
    )


def mapping_summary(context: BaselineContext) -> dict:
    service = context.service
    service_ref = (
        {"id": str(service["id"]), "name": str(service.get("name", ""))}
        if service is not None
        else None
    )
    summary = {
        "service": service_ref,
        "service_title": str(service.get("name", "")) if service is not None else None,
        "required_fields": list(context.required_fields),
        "matched_keywords": list(context.mapping.get("matched_keywords") or []),
        "score": context.mapping.get("score", 0),
        "timings": dict(context.mapping.get("timings") or {}),
        "method": str(context.mapping.get("method") or "none"),
        "confidence": context.mapping.get("confidence", 0.0),
        "requested_fields": list(context.mapping.get("requested_fields") or []),
        "ambiguous": bool(context.mapping.get("ambiguous")),
        "alternatives": list(context.mapping.get("alternatives") or []),
        "context_carried": False,
    }
    skip_reason = context.mapping.get("llm_skip_reason")
    if skip_reason is not None:
        summary["llm_skip_reason"] = skip_reason
    return summary


def assessment_item(
    field_name: str,
    *,
    supported: bool,
    reason: str,
    similarity: float = 0.0,
    best_passage: dict | None = None,
    source_title: str | None = None,
    checks: dict | None = None,
) -> dict:
    return {
        "field": field_name,
        "status": "supported" if supported else "missing",
        "source_title": source_title,
        "section": None,
        "similarity": round(float(similarity), 6),
        "coverage": 1.0 if supported else 0.0,
        "checks": checks
        or {
            "similarity_ok": supported,
            "type_ok": supported,
            "corroborated": supported,
            "validity_ok": supported,
        },
        "reason": reason,
        "best_passage": best_passage,
        "retrieval_ms": 0.0,
        "assessment_ms": 0.0,
        "queries": [],
        "attempts": [],
        "rounds": 0,
    }


def document_source(
    document_id: str | None,
    *,
    title: str | None = None,
    url: str | None = None,
    best_passage: dict | None = None,
) -> dict:
    source: dict[str, Any] = {
        "id": str(document_id or ""),
        "document_id": str(document_id or ""),
        "title": str(title or ""),
        "url": str(url or ""),
        "is_sample": False,
    }
    if best_passage is not None:
        source["similarity"] = round(float(best_passage.get("similarity") or 0.0), 6)
        source["content"] = str(best_passage.get("content") or "")
    return source


def field_value(field_name: str, value: object, source_id: str | None) -> dict:
    return {
        "value": value,
        "source": str(source_id or ""),
        "field": field_name,
    }


async def make_result(
    context: BaselineContext,
    *,
    system: str,
    mode: str,
    retrieval: dict,
    assessments: list[dict],
    fields: dict,
    sources: list[dict],
    timings: dict | None = None,
    reason_override: str | None = None,
) -> dict:
    decision = decide(context.service, assessments, public_gate_reason=context.gate_reason)
    if reason_override is not None:
        decision = dict(decision)
        decision["status"] = "insufficient"
        decision["reason_code"] = reason_override
        decision["all_fields_supported"] = False
        decision["missing_fields"] = list(context.required_fields)

    summary = {
        "service": context.service,
        "required_fields": list(context.required_fields),
        "detection": dict(context.detection),
        "mapping": mapping_summary(context),
        "mode": mode,
        "retrieval": retrieval,
        "assessment": assessments,
        "sources": sources,
        "fields": fields,
        "missing_fields": list(decision.get("missing_fields") or []),
        "reason_code": decision.get("reason_code"),
        "selective_retrieval": {
            "needed": False,
            "attempted": False,
            "max_rounds": 0,
            "top_k": 0,
            "rounds": [],
            "resolved_fields": [],
            "remaining_fields": list(context.required_fields),
            "reason": reason_override or decision.get("reason_code"),
        },
        "decision": decision,
        "timings": {
            **(context.timings if timings is None else timings),
            "total_ms": 0.0,
            "retrieval_ms": 0.0,
            "selective_ms": 0.0,
            "decision_ms": 0.0,
        },
    }
    job = await create_job(context.question, context.language, "eval")
    await set_detected_language(job.id, context.language)
    await set_evidence_summary(job.id, summary)
    current = await get_job(job.id)
    await pipeline.prepare_answer(current)
    final = await get_job(job.id)
    result = dict(final.result or {})
    checking = result.get("checking_summary")
    if isinstance(checking, dict):
        checking["system"] = system
    return result
