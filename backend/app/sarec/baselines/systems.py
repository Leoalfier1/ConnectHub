from __future__ import annotations

import asyncio
import os
import time

from app.sarec.baselines.common import (
    BaselineContext,
    assessment_item,
    build_context,
    document_source,
    field_value,
    make_result,
    mapping_summary,
)
from app.sarec.baselines.config import (
    SYSTEM_TO_MODE,
    SYSTEMS,
    ensure_evaluation_access,
    naive_tau,
    naive_topk,
)
from app.sarec import fields as field_utils
from app.services import pipeline, repository
from app.services.jobs import ServiceRef, create_job, get_job, set_detected_language, set_evidence_summary, set_service
from app.services.query_embedder import get_query_embedder


def _document_title(context: BaselineContext, document_id: str | None) -> str | None:
    for document in context.documents:
        if str(document.get("id") or "") == str(document_id or ""):
            return str(document.get("title") or "") or None
    return None


def _retrieval_summary(method: str, *, approved: int = 0, retrieved: int = 0, total_ms: float = 0.0, extra: dict | None = None) -> dict:
    summary = {
        "approved_passages": approved,
        "retrieved_passages": retrieved,
        "fields": {},
        "total_ms": round(float(total_ms), 2),
        "method": method,
    }
    if extra:
        summary.update(extra)
    return summary


async def _blocked_result(context: BaselineContext, system: str, mode: str) -> dict:
    reason = str(context.block_reason or "off_topic")
    assessments = [
        assessment_item(name, supported=False, reason=reason)
        for name in context.required_fields
    ]
    return await make_result(
        context,
        system=system,
        mode=mode,
        retrieval=_retrieval_summary("blocked"),
        assessments=assessments,
        fields={},
        sources=[],
        reason_override=reason,
    )


async def _no_service_result(context: BaselineContext, system: str, mode: str) -> dict:
    assessments = [
        assessment_item(name, supported=False, reason="no_service_match")
        for name in context.required_fields
    ]
    return await make_result(
        context,
        system=system,
        mode=mode,
        retrieval=_retrieval_summary("no_service_match"),
        assessments=assessments,
        fields={},
        sources=[],
        reason_override="no_service_match",
    )


async def _gate_result(context: BaselineContext, system: str, mode: str) -> dict:
    reason = str(context.gate_reason or "unavailable")
    assessments = [
        assessment_item(name, supported=False, reason=reason)
        for name in context.required_fields
    ]
    return await make_result(
        context,
        system=system,
        mode=mode,
        retrieval=_retrieval_summary("document_gate"),
        assessments=assessments,
        fields={},
        sources=[],
        reason_override=reason,
    )


async def _keyword(context: BaselineContext) -> dict:
    system = "keyword"
    mode = system
    if context.block_reason is not None:
        return await _blocked_result(context, system, mode)
    if context.service is None:
        return await _no_service_result(context, system, mode)
    if context.gate_reason is not None:
        return await _gate_result(context, system, mode)

    assessments: list[dict] = []
    fields: dict = {}
    for name in context.required_fields:
        value = context.candidates.get(name)
        supported = field_utils.has_value(value)
        assessments.append(
            assessment_item(
                name,
                supported=supported,
                reason="ok" if supported else "no_stored_value",
                source_title=_document_title(context, context.evidence_document_id),
            )
        )
        if supported:
            fields[name] = field_value(name, value, context.evidence_document_id)

    sources = []
    if fields:
        sources.append(
            document_source(
                context.evidence_document_id,
                title=_document_title(context, context.evidence_document_id),
            )
        )
    return await make_result(
        context,
        system=system,
        mode=mode,
        retrieval=_retrieval_summary(
            "keyword_stored_fields",
            approved=len(context.documents),
            total_ms=float(context.timings.get("fields_ms") or 0.0),
        ),
        assessments=assessments,
        fields=fields,
        sources=sources,
    )


async def _naive_rag(context: BaselineContext) -> dict:
    system = "naive_rag"
    mode = system
    if context.block_reason is not None:
        return await _blocked_result(context, system, mode)
    if context.service is None:
        return await _no_service_result(context, system, mode)
    if context.gate_reason is not None:
        return await _gate_result(context, system, mode)

    timings = dict(context.timings)
    top_k = naive_topk()
    tau = naive_tau()
    try:
        embedding_started = time.perf_counter()
        vector = await get_query_embedder().aembed(context.question)
        timings["query_embedding_ms"] = round(
            (time.perf_counter() - embedding_started) * 1000, 2
        )
        if not vector:
            raise ValueError("empty_query_vector")
        search_started = time.perf_counter()
        passages = await asyncio.to_thread(
            repository.search_field_chunks,
            str(context.service["id"]),
            list(vector),
            top_k,
        )
        timings["rpc_ms"] = round((time.perf_counter() - search_started) * 1000, 2)
        timings["rpc_calls"] = 1
    except Exception:
        assessments = [
            assessment_item(name, supported=False, reason="retrieval_error")
            for name in context.required_fields
        ]
        return await make_result(
            context,
            system=system,
            mode=mode,
            retrieval=_retrieval_summary("single_query", extra={"top_k": top_k, "tau": tau}),
            assessments=assessments,
            fields={},
            sources=[],
            timings=timings,
        )

    passages = [item for item in passages if isinstance(item, dict)]
    best = max(
        passages,
        key=lambda item: float(item.get("similarity") or 0.0),
        default=None,
    )
    best_similarity = float(best.get("similarity") or 0.0) if best else 0.0
    threshold_passed = best_similarity >= tau
    assessments: list[dict] = []
    fields: dict = {}
    for name in context.required_fields:
        value = context.candidates.get(name)
        has_stored_value = field_utils.has_value(value)
        supported = bool(threshold_passed and has_stored_value)
        if not threshold_passed:
            reason = "below_tau"
        elif not has_stored_value:
            reason = "no_stored_value"
        else:
            reason = "ok"
        assessments.append(
            assessment_item(
                name,
                supported=supported,
                reason=reason,
                similarity=best_similarity,
                best_passage=best,
                source_title=_document_title(
                    context, str(best.get("document_id") or "") if best else None
                ),
            )
        )
        if supported:
            fields[name] = field_value(
                name, value, str(best.get("document_id") or "") if best else None
            )

    sources = []
    if fields and best is not None:
        sources.append(
            document_source(
                str(best.get("document_id") or ""),
                title=str(best.get("document_title") or "")
                or _document_title(context, str(best.get("document_id") or "")),
                best_passage=best,
            )
        )
    return await make_result(
        context,
        system=system,
        mode=mode,
        retrieval=_retrieval_summary(
            "single_query",
            approved=len(context.documents),
            retrieved=len(passages),
            total_ms=float(timings.get("rpc_ms") or 0.0),
            extra={
                "top_k": top_k,
                "tau": tau,
                "fields": {
                    "question": {
                        "passages": passages[:top_k],
                        "best_similarity": round(best_similarity, 6),
                    }
                },
            },
        ),
        assessments=assessments,
        fields=fields,
        sources=sources,
        timings=timings,
    )


async def _sarec(context: BaselineContext, system: str) -> dict:
    if context.block_reason is not None:
        return await _blocked_result(context, system, SYSTEM_TO_MODE[system])
    mode = SYSTEM_TO_MODE[system]
    previous_mode = os.getenv("SAREC_MODE")
    previous_app_env = os.getenv("APP_ENV")
    os.environ["SAREC_MODE"] = mode
    if mode == "no_assessment":
        os.environ["APP_ENV"] = "evaluation"
    try:
        job = await create_job(context.question, context.language, "eval")
        await set_detected_language(job.id, context.language)
        service_ref = (
            ServiceRef(id=str(context.service["id"]), name=str(context.service.get("name", "")))
            if context.service is not None
            else None
        )
        await set_service(job.id, service_ref)
        await set_evidence_summary(
            job.id,
            {
                "detection": dict(context.detection),
                "mapping": mapping_summary(context),
            },
        )
        current = await get_job(job.id)
        await pipeline.check_evidence(current)
        current = await get_job(job.id)
        await pipeline.prepare_answer(current)
        final = await get_job(job.id)
        result = dict(final.result or {})
    finally:
        if previous_mode is None:
            os.environ.pop("SAREC_MODE", None)
        else:
            os.environ["SAREC_MODE"] = previous_mode
        if mode == "no_assessment":
            if previous_app_env is None:
                os.environ.pop("APP_ENV", None)
            else:
                os.environ["APP_ENV"] = previous_app_env

    checking = result.get("checking_summary")
    if isinstance(checking, dict):
        checking["system"] = system
    return result


async def run_system(
    system_name: str,
    question: str,
    ui_language: str = "en",
    thread_context: list[dict] | None = None,
    *,
    mapping: dict | None = None,
    detection: dict | None = None,
    scope: dict | None = None,
    services: list[dict] | None = None,
) -> dict:
    name = str(system_name).strip().casefold()
    if name not in SYSTEMS:
        raise ValueError(f"unknown evaluation system: {system_name}")
    ensure_evaluation_access()
    context = await build_context(
        question,
        ui_language,
        thread_context,
        mapping=mapping,
        detection=detection,
        scope=scope,
        services=services,
    )
    if name == "keyword":
        return await _keyword(context)
    if name == "naive_rag":
        return await _naive_rag(context)
    return await _sarec(context, name)
