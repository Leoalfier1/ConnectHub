from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parents[0]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import harness  # noqa: E402
from app.admin.indexing.embedder import (  # noqa: E402
    EmbeddingProblem,
    last_model_load_ms,
    model_load_count,
    model_load_events,
    peak_process_memory_mib,
    reset_model_load_events,
)
from app.sarec import field_specs  # noqa: E402
from app.sarec.baselines import (  # noqa: E402
    BASELINE_SYSTEMS,
    MODE_TO_SYSTEM,
    SAREC_SYSTEMS,
    SYSTEMS,
    SYSTEM_TO_MODE,
    naive_tau,
    naive_topk,
    result_suffix,
    run_system,
)
from app.sarec.mapping import (  # noqa: E402
    llm_rate_limit_snapshot,
    mapping_stats,
    reset_mapping_stats,
    warm_service_embeddings,
)
from app.sarec.retrieval import warm_field_query_embeddings  # noqa: E402
from app.services import pipeline  # noqa: E402
from app.services.jobs import create_job, get_job, set_detected_language, set_evidence_summary  # noqa: E402
from app.services.language import detect_language  # noqa: E402
from app.services.query_embedder import get_query_embedder  # noqa: E402
from app.services.repository import (  # noqa: E402
    get_service_keywords_cached,
    get_services,
    reset_retry_stats,
    retry_stats,
)
from app.services.scope import classify_scope  # noqa: E402
from app.services.topic import warm_topic_descriptors  # noqa: E402

MODES = ("full", "no_selective", "no_assessment")
SYSTEM_CHOICES = tuple(SYSTEMS)
STEP_FIELDS = (
    "language_ms",
    "scope_ms",
    "mapping_ms",
    "retrieval_ms",
    "assessment_ms",
    "selective_ms",
    "decision_ms",
    "check_ms",
    "prepare_ms",
)
CHECK_NAMES = ("similarity_ok", "type_ok", "corroborated", "validity_ok")
MAPPING_TIMING_FIELDS = ("cache_ms", "llm_ms", "keyword_ms", "embedding_ms", "total_ms", "timeout_ms")
CHECK_TIMING_FIELDS = (
    "documents_ms",
    "fields_ms",
    "chunks_ms",
    "query_embedding_ms",
    "rpc_ms",
    "assessment_ms",
)
MAPPING_STAT_FIELDS = (
    "llm",
    "keyword",
    "embedding",
    "none",
    "llm_attempts",
    "llm_failures",
    "llm_timeouts",
    "llm_blocked",
    "llm_skipped",
    "mapping_timeouts",
)
MAPPING_REASON_FIELDS = (
    "missing_api_key",
    "missing_model",
    "missing_config",
    "sdk_missing",
    "call_failed",
    "client_error",
    "client_error_disabled",
    "timeout",
    "rate_limited",
    "rate_window_full",
    "validation_rejected",
    "circuit_open",
    "mapping_timeout",
    "mapping_failed",
)
RESULT_COLUMNS = [
    "id",
    "question",
    "expected_service",
    "expected_decision",
    "detected_language",
    "mapped_service",
    "method",
    "map_skip_reason",
    "decision",
    "reason_code",
    "missing_fields",
    "infrastructure_error",
    "requirements_similarity",
    "requirements_status",
    "office_similarity",
    "office_status",
    "fees_similarity",
    "fees_status",
    "processing_time_similarity",
    "processing_time_status",
    "conditions_similarity",
    "conditions_status",
    "rounds",
    "language_ms",
    "scope_ms",
    "mapping_ms",
    "check_documents_ms",
    "check_fields_ms",
    "check_chunks_ms",
    "check_query_embedding_ms",
    "check_rpc_ms",
    "check_rpc_calls",
    "check_assessment_ms",
    "map_cache_ms",
    "map_llm_ms",
    "map_keyword_ms",
    "map_embedding_ms",
    "map_total_ms",
    "map_timeout_ms",
    "check_ms",
    "prepare_ms",
    "retrieval_ms",
    "assessment_ms",
    "selective_ms",
    "decision_ms",
    "total_ms",
    "system",
    "mode",
    "sarec_mode",
    "git_commit",
    "run_timestamp_utc",
    "seed",
    "naive_tau",
    "naive_topk",
    "thresholds",
    "settings",
]


def _as_float(value: object) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _timing_context(record: dict, started_monotonic: float) -> None:
    retry_count, retry_delay_ms = retry_stats()
    ended_monotonic = time.monotonic()
    warmup = any(started_monotonic <= event <= ended_monotonic for event in model_load_events())
    steps = [(field, _as_float(record.get(field))) for field in STEP_FIELDS]
    dominant = max(steps, key=lambda item: item[1])[0] if steps else "total_ms"
    record["_retry_count"] = retry_count
    record["_retry_sleep_ms"] = round(retry_delay_ms, 2)
    record["_warmup"] = warmup
    record["_model_load_ms"] = round(last_model_load_ms(), 2) if warmup else 0.0
    record["_dominant_step"] = dominant


def _cause_text(record: dict) -> str:
    causes: list[str] = []
    if record.get("_warmup"):
        causes.append(f"first-query model warm-up ({_as_float(record.get('_model_load_ms')):.0f} ms)")
    retries = int(record.get("_retry_count") or 0)
    if retries:
        causes.append(
            f"{retries} repository retries ({_as_float(record.get('_retry_sleep_ms')):.0f} ms backoff)"
        )
    if not causes:
        causes.append(f"dominant step {record.get('_dominant_step') or 'total_ms'}")
    return "; ".join(causes)


def _criterion_failures(records: list[dict]) -> dict[str, int]:
    failures = {name: 0 for name in CHECK_NAMES}
    for record in records:
        missing = str(record.get("missing_fields") or "")
        if not missing:
            continue
        checks_by_field = record.get("_assessment_checks") or {}
        for field in (part for part in missing.split("|") if part):
            checks = checks_by_field.get(field) if isinstance(checks_by_field, dict) else None
            for name in CHECK_NAMES:
                if not isinstance(checks, dict) or not bool(checks.get(name)):
                    failures[name] += 1
    return failures


def _field_values(assessments: object) -> dict[str, dict]:
    values: dict[str, dict] = {}
    if not isinstance(assessments, list):
        return values
    for item in assessments:
        if not isinstance(item, dict):
            continue
        values[str(item.get("field") or "")] = item
    return values


def _resolve_system(mode: str | None, system: str | None) -> str:
    if mode and mode not in MODES:
        raise ValueError(f"unknown SAREC mode: {mode}")
    if system and system not in SYSTEMS:
        raise ValueError(f"unknown evaluation system: {system}")
    if mode and system and MODE_TO_SYSTEM[mode] != system:
        raise ValueError(f"mode/system disagreement: mode={mode}, system={system}")
    if system:
        return system
    if mode:
        return MODE_TO_SYSTEM[mode]
    return "sarec"


def _base_record(row: dict, settings: str, commit: str, system: str, seed: int) -> dict:
    sarec_mode = SYSTEM_TO_MODE.get(system, "full")
    return {
        "id": row.get("id") or "",
        "question": row.get("question") or "",
        "expected_service": row.get("expected_service") or "",
        "expected_decision": row.get("expected_decision") or "abstain",
        "detected_language": "",
        "mapped_service": "",
        "method": "none",
        "map_skip_reason": "",
        "decision": "abstain",
        "reason_code": "",
        "missing_fields": "",
        "infrastructure_error": 0,
        "rounds": 0,
        "language_ms": 0.0,
        "scope_ms": 0.0,
        "mapping_ms": 0.0,
        "check_documents_ms": 0.0,
        "check_fields_ms": 0.0,
        "check_chunks_ms": 0.0,
        "check_query_embedding_ms": 0.0,
        "check_rpc_ms": 0.0,
        "check_rpc_calls": 0,
        "check_assessment_ms": 0.0,
        "map_cache_ms": 0.0,
        "map_llm_ms": 0.0,
        "map_keyword_ms": 0.0,
        "map_embedding_ms": 0.0,
        "map_total_ms": 0.0,
        "map_timeout_ms": 0.0,
        "check_ms": 0.0,
        "prepare_ms": 0.0,
        "retrieval_ms": 0.0,
        "assessment_ms": 0.0,
        "selective_ms": 0.0,
        "decision_ms": 0.0,
        "total_ms": 0.0,
        "system": system,
        "mode": system,
        "sarec_mode": sarec_mode,
        "git_commit": commit,
        "run_timestamp_utc": "",
        "seed": seed,
        "naive_tau": "" if system != "naive_rag" else naive_tau(),
        "naive_topk": "" if system != "naive_rag" else naive_topk(),
        "thresholds": settings,
        "settings": settings,
        "_expected_language": row.get("language") or "",
        "_mapped_service_id": None,
        "_mapping_stats": {},
    }


def _fill_field_columns(record: dict, assessments: object) -> None:
    fields = _field_values(assessments)
    for field in field_specs.FIELD_ORDER:
        item = fields.get(field) or {}
        record[f"{field}_similarity"] = round(_as_float(item.get("similarity")), 6)
        record[f"{field}_status"] = str(item.get("status") or "missing")


def _fill_assessment_checks(record: dict, assessments: object) -> None:
    checks_by_field: dict[str, dict] = {}
    for field, item in _field_values(assessments).items():
        checks = item.get("checks")
        checks_by_field[field] = checks if isinstance(checks, dict) else {}
    record["_assessment_checks"] = checks_by_field


def _result_assessment(result: dict) -> list[dict]:
    checking = result.get("checking_summary") if isinstance(result.get("checking_summary"), dict) else {}
    assessment = checking.get("assessment")
    return assessment if isinstance(assessment, list) else []


def _record_from_result(
    row: dict,
    *,
    settings: str,
    commit: str,
    system: str,
    seed: int,
    result: dict,
    detection: dict,
    scope: dict,
    scope_ms: float,
    started_monotonic: float,
) -> dict:
    record = _base_record(row, settings, commit, system, seed)
    question = str(row.get("question") or "")
    record["run_timestamp_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    record["language_ms"] = 0.0
    record["scope_ms"] = round(scope_ms, 2)
    checking = result.get("checking_summary") if isinstance(result.get("checking_summary"), dict) else {}
    mapping = checking.get("mapping") if isinstance(checking.get("mapping"), dict) else {}
    decision = checking.get("decision") if isinstance(checking.get("decision"), dict) else {}
    retrieval = checking.get("retrieval") if isinstance(checking.get("retrieval"), dict) else {}
    timings = checking.get("timings") if isinstance(checking.get("timings"), dict) else {}
    selective = checking.get("selective_retrieval") if isinstance(checking.get("selective_retrieval"), dict) else {}
    service = result.get("service") if isinstance(result.get("service"), dict) else {}

    record["detected_language"] = str(detection.get("language") or row.get("language") or "en")
    record["mapped_service"] = str(service.get("title") or service.get("name") or mapping.get("service_title") or "")
    record["method"] = str(mapping.get("method") or "none")
    record["map_skip_reason"] = str(mapping.get("llm_skip_reason") or "")
    record["_mapped_service_id"] = str(service.get("id") or "") or None
    record["decision"] = "answer" if result.get("status") == "sufficient" else "abstain"
    record["reason_code"] = str(decision.get("reason_code") or result.get("reason_code") or "") if record["decision"] == "abstain" else ""
    record["missing_fields"] = "|".join(
        str(field) for field in (decision.get("missing_fields") or result.get("missing_fields") or [])
    )
    record["rounds"] = len(selective.get("rounds") or [])

    mapping_timings = mapping.get("timings") if isinstance(mapping.get("timings"), dict) else {}
    for field in MAPPING_TIMING_FIELDS:
        record[f"map_{field}"] = round(_as_float(mapping_timings.get(field)), 2)
    record["mapping_ms"] = round(_as_float(mapping_timings.get("total_ms")), 2)
    for field in CHECK_TIMING_FIELDS:
        record[f"check_{field}"] = round(_as_float(timings.get(field)), 2)
    record["check_rpc_calls"] = int(timings.get("rpc_calls") or 0)
    record["retrieval_ms"] = round(_as_float(timings.get("retrieval_ms")), 2)
    record["assessment_ms"] = round(_as_float(timings.get("assessment_ms")), 2)
    record["selective_ms"] = round(_as_float(timings.get("selective_ms")), 2)
    record["decision_ms"] = round(_as_float(timings.get("decision_ms")), 2)
    record["check_ms"] = round(
        _as_float(timings.get("total_ms"))
        or (
            record["retrieval_ms"]
            + record["assessment_ms"]
            + record["selective_ms"]
            + record["decision_ms"]
        ),
        2,
    )
    record["prepare_ms"] = 0.0
    record["total_ms"] = round((time.perf_counter() - started_monotonic) * 1000, 2)
    record["infrastructure_error"] = int(
        record["reason_code"] == "retrieval_unavailable"
        or any(
            str(item.get("reason") or "") == "retrieval_error"
            for item in _result_assessment(result)
            if isinstance(item, dict)
        )
    )
    _fill_field_columns(record, _result_assessment(result))
    _fill_assessment_checks(record, _result_assessment(result))
    if not bool(scope.get("supported")):
        record["method"] = "scope"
    record["_retrieval_method"] = str(retrieval.get("method") or "")
    _timing_context(record, started_monotonic)
    return record


async def evaluate_system_rows(
    rows: list[dict],
    system: str,
    seed: int = harness.DEFAULT_SEED,
    llm_pace_seconds: float = 0.0,
) -> list[dict]:
    system = _resolve_system(None, system)
    pace_seconds = max(0.0, float(llm_pace_seconds))
    last_llm_attempt: float | None = None
    previous_mode = os.getenv("SAREC_MODE")
    previous_app_env = os.getenv("APP_ENV")
    random_state = random.getstate()
    harness.seed_random(seed)

    if system in SAREC_SYSTEMS:
        mode = SYSTEM_TO_MODE[system]
        os.environ["SAREC_MODE"] = mode
        if mode == "no_assessment":
            os.environ["APP_ENV"] = "evaluation"

    try:
        commit = harness.git_commit()
        settings = harness.settings_snapshot(SYSTEM_TO_MODE.get(system, "full"), seed)
        reset_mapping_stats()
        services = get_services()
        keywords = get_service_keywords_cached()
        records: list[dict] = []

        for row in rows:
            started_monotonic = time.perf_counter()
            reset_retry_stats()
            reset_model_load_events()
            question = str(row.get("question") or "")
            ui_language = "en"

            scope_started = time.perf_counter()
            detection = detect_language(question, ui_language)
            scope = classify_scope(question, str(detection.get("language") or ui_language), keywords)
            scope_ms = (time.perf_counter() - scope_started) * 1000

            mapping_before = mapping_stats()
            result = await run_system(system, question, ui_language)
            mapping_after = mapping_stats()
            if int(mapping_after.get("llm_attempts") or 0) > int(mapping_before.get("llm_attempts") or 0):
                last_llm_attempt = time.monotonic()
            record = _record_from_result(
                row,
                settings=settings,
                commit=commit,
                system=system,
                seed=seed,
                result=result,
                detection=detection,
                scope=scope,
                scope_ms=scope_ms,
                started_monotonic=started_monotonic,
            )
            record["_mapping_stats"] = {
                name: max(0, int(mapping_after.get(name) or 0) - int(mapping_before.get(name) or 0))
                for name in MAPPING_STAT_FIELDS + tuple(f"reason_{name}" for name in MAPPING_REASON_FIELDS)
            }
            records.append(record)

            if last_llm_attempt is not None and pace_seconds > 0:
                remaining = pace_seconds - (time.monotonic() - last_llm_attempt)
                if remaining > 0:
                    time.sleep(remaining)

        return records
    finally:
        random.setstate(random_state)
        if previous_mode is None:
            os.environ.pop("SAREC_MODE", None)
        else:
            os.environ["SAREC_MODE"] = previous_mode
        if system == "sarec_no_assessment":
            if previous_app_env is None:
                os.environ.pop("APP_ENV", None)
            else:
                os.environ["APP_ENV"] = previous_app_env


async def evaluate_rows(
    rows: list[dict],
    mode: str,
    seed: int = harness.DEFAULT_SEED,
    llm_pace_seconds: float = 0.0,
) -> list[dict]:
    system = _resolve_system(mode, None)
    if system in BASELINE_SYSTEMS:
        return await evaluate_system_rows(rows, system, seed=seed, llm_pace_seconds=llm_pace_seconds)

    if mode not in MODES:
        raise ValueError(f"unknown SAREC mode: {mode}")
    pace_seconds = max(0.0, float(llm_pace_seconds))
    last_llm_attempt: float | None = None

    previous_mode = os.getenv("SAREC_MODE")
    previous_app_env = os.getenv("APP_ENV")
    random_state = random.getstate()
    os.environ["SAREC_MODE"] = mode
    if mode == "no_assessment":
        os.environ["APP_ENV"] = "evaluation"
    harness.seed_random(seed)

    try:
        settings = harness.settings_snapshot(mode, seed)
        commit = harness.git_commit()
        reset_mapping_stats()
        services = get_services()
        keywords = get_service_keywords_cached()
        records: list[dict] = []

        for row in rows:
            if last_llm_attempt is not None and pace_seconds > 0:
                remaining = pace_seconds - (time.monotonic() - last_llm_attempt)
                if remaining > 0:
                    time.sleep(remaining)
            started = time.perf_counter()
            started_monotonic = time.monotonic()
            reset_retry_stats()
            reset_model_load_events()
            record = _base_record(row, settings, commit, MODE_TO_SYSTEM[mode], seed)
            question = str(row.get("question") or "")
            ui_language = "en"

            language_started = time.perf_counter()
            detection = detect_language(question, ui_language)
            record["detected_language"] = str(detection.get("language") or ui_language)
            record["language_ms"] = round((time.perf_counter() - language_started) * 1000, 2)

            scope_started = time.perf_counter()
            scope = classify_scope(question, record["detected_language"], keywords)
            record["scope_ms"] = round((time.perf_counter() - scope_started) * 1000, 2)

            if not bool(scope.get("supported")):
                record["method"] = "scope"
                record["reason_code"] = str(scope.get("reason_code") or "off_topic")
                record["total_ms"] = round((time.perf_counter() - started) * 1000, 2)
                _fill_field_columns(record, [])
                _fill_assessment_checks(record, [])
                _timing_context(record, started_monotonic)
                records.append(record)
                continue

            job = await create_job(question, record["detected_language"], "eval")
            await set_detected_language(job.id, record["detected_language"])
            await set_evidence_summary(job.id, {"detection": detection})
            current = await get_job(job.id)

            mapping_before = mapping_stats()
            mapping_started = time.perf_counter()
            await pipeline.find_service(current)
            current = await get_job(job.id)
            record["mapping_ms"] = round((time.perf_counter() - mapping_started) * 1000, 2)
            mapping_after = mapping_stats()
            if int(mapping_after.get("llm_attempts") or 0) > int(mapping_before.get("llm_attempts") or 0):
                last_llm_attempt = time.monotonic()
            mapping = current.evidence_summary.get("mapping") if isinstance(current.evidence_summary, dict) else {}
            service_ref = mapping.get("service") if isinstance(mapping.get("service"), dict) else {}
            record["mapped_service"] = str(mapping.get("service_title") or "")
            record["method"] = str(mapping.get("method") or "none")
            record["map_skip_reason"] = str(mapping.get("llm_skip_reason") or "")
            record["_mapped_service_id"] = str(service_ref.get("id") or "") or None
            mapping_timings = mapping.get("timings") if isinstance(mapping.get("timings"), dict) else {}
            for field in MAPPING_TIMING_FIELDS:
                record[f"map_{field}"] = round(_as_float(mapping_timings.get(field)), 2)

            check_started = time.perf_counter()
            await pipeline.check_evidence(current)
            current = await get_job(job.id)
            record["check_ms"] = round((time.perf_counter() - check_started) * 1000, 2)

            prepare_started = time.perf_counter()
            await pipeline.prepare_answer(current)
            final = await get_job(job.id)
            record["prepare_ms"] = round((time.perf_counter() - prepare_started) * 1000, 2)

            summary = final.evidence_summary if isinstance(final.evidence_summary, dict) else {}
            result = final.result if isinstance(final.result, dict) else {}
            decision = summary.get("decision") if isinstance(summary.get("decision"), dict) else {}
            timings = summary.get("timings") if isinstance(summary.get("timings"), dict) else {}
            selective = summary.get("selective_retrieval") if isinstance(summary.get("selective_retrieval"), dict) else {}
            stats = mapping_stats()
            record["_mapping_stats"] = {
                name: max(0, int(stats.get(name) or 0) - int(mapping_before.get(name) or 0))
                for name in MAPPING_STAT_FIELDS + tuple(f"reason_{name}" for name in MAPPING_REASON_FIELDS)
            }
            for field in CHECK_TIMING_FIELDS:
                record[f"check_{field}"] = round(_as_float(timings.get(field)), 2)
            record["check_rpc_calls"] = int(timings.get("rpc_calls") or 0)
            record["retrieval_ms"] = round(_as_float(timings.get("retrieval_ms")), 2)
            record["assessment_ms"] = round(_as_float(timings.get("assessment_ms")), 2)
            record["selective_ms"] = round(_as_float(timings.get("selective_ms")), 2)
            measured_decision_ms = _as_float(timings.get("decision_ms"))
            if measured_decision_ms <= 0.0:
                measured_decision_ms = max(
                    0.0,
                    _as_float(record["check_ms"])
                    - record["retrieval_ms"]
                    - record["assessment_ms"]
                    - record["selective_ms"],
                )
            record["decision_ms"] = round(measured_decision_ms, 2)
            record["decision"] = "answer" if result.get("status") == "sufficient" else "abstain"
            record["reason_code"] = str(
                decision.get("reason_code") or result.get("reason_code") or ""
            ) if record["decision"] == "abstain" else ""
            record["missing_fields"] = "|".join(
                str(field) for field in (decision.get("missing_fields") or result.get("missing_fields") or [])
            )
            record["infrastructure_error"] = int(
                record["reason_code"] == "retrieval_unavailable"
                or any(
                    str(item.get("reason") or "") == "retrieval_error"
                    for item in (summary.get("assessment") or [])
                    if isinstance(item, dict)
                )
            )
            record["rounds"] = len(selective.get("rounds") or [])
            _fill_field_columns(record, summary.get("assessment"))
            _fill_assessment_checks(record, summary.get("assessment"))
            record["total_ms"] = round((time.perf_counter() - started) * 1000, 2)
            record["run_timestamp_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            _timing_context(record, started_monotonic)
            records.append(record)

        return records
    finally:
        random.setstate(random_state)
        if previous_mode is None:
            os.environ.pop("SAREC_MODE", None)
        else:
            os.environ["SAREC_MODE"] = previous_mode
        if mode == "no_assessment":
            if previous_app_env is None:
                os.environ.pop("APP_ENV", None)
            else:
                os.environ["APP_ENV"] = previous_app_env


def summarize(
    records: list[dict],
    services: list[dict],
    *,
    llm_pace_seconds: float = 0.0,
) -> None:
    rate = llm_rate_limit_snapshot()
    print(
        "Gemini mapping rate limit: "
        f"{rate['max_calls_per_window']} call(s)/{rate['window_seconds']:.0f}s window, "
        f"default={rate['default_max_calls_per_window']} call(s)/{rate['window_seconds']:.0f}s, "
        f"cooldown={rate['cooldown_seconds']:.0f}s"
    )
    print(f"LLM pacing: {max(0.0, float(llm_pace_seconds)):.1f}s between LLM-bound questions")
    infrastructure_count = sum(1 for record in records if record.get("infrastructure_error"))
    scored_records = [record for record in records if not record.get("infrastructure_error")]
    counts = harness.confusion(scored_records)
    print(f"Infrastructure errors: {infrastructure_count} (excluded from confusion)")
    print(
        "Answer/abstain confusion: "
        f"correct answer={counts['correct_answer']}, "
        f"correct abstain={counts['correct_abstain']}, "
        f"wrong answer={counts['wrong_answer']}, "
        f"wrong abstain={counts['wrong_abstain']}"
    )

    reason_code_counts: dict[str, int] = {}
    for record in records:
        code = str(record.get("reason_code") or "")
        if code:
            reason_code_counts[code] = reason_code_counts.get(code, 0) + 1
    print(
        "reason_code counts: "
        + (
            ", ".join(
                f"{code}={reason_code_counts[code]}" for code in sorted(reason_code_counts)
            )
            or "none"
        )
    )

    mapping_total = len(records)
    mapping_correct = 0
    for record in records:
        expected_id = harness.resolve_expected_service(
            str(record.get("expected_service") or ""), services
        )
        actual_id = record.get("_mapped_service_id") or None
        if expected_id == actual_id:
            mapping_correct += 1
    rate = mapping_correct / mapping_total if mapping_total else 0.0
    print(f"Service-mapping accuracy: {mapping_correct}/{mapping_total} = {rate:.3f}")

    method_usage = {name: 0 for name in ("llm", "keyword", "embedding", "none")}
    for record in records:
        stats = record.get("_mapping_stats") if isinstance(record.get("_mapping_stats"), dict) else {}
        for name in method_usage:
            method_usage[name] += int(stats.get(name) or 0)
    print(
        "Mapping method usage: "
        + ", ".join(f"{name}={method_usage[name]}" for name in method_usage)
    )

    reason_counts = {name: 0 for name in MAPPING_REASON_FIELDS}
    for record in records:
        stats = record.get("_mapping_stats") if isinstance(record.get("_mapping_stats"), dict) else {}
        for name in MAPPING_REASON_FIELDS:
            reason_counts[name] += int(stats.get(f"reason_{name}") or 0)
    print(
        "Gemini mapping diagnostics: "
        + ", ".join(f"{name}={reason_counts[name]}" for name in MAPPING_REASON_FIELDS)
    )
    rate_window_blocked = sum(
        int((record.get("_mapping_stats") or {}).get("reason_rate_window_full") or 0)
        for record in records
    )
    print(f"Rate-window blocked: {rate_window_blocked}")

    language_total = sum(1 for record in records if record.get("_expected_language"))
    language_correct = sum(
        1
        for record in records
        if record.get("_expected_language")
        and str(record.get("detected_language") or "") == str(record.get("_expected_language"))
    )
    language_rate = language_correct / language_total if language_total else 0.0
    print(f"Language accuracy: {language_correct}/{language_total} = {language_rate:.3f}")

    latencies = [_as_float(record.get("total_ms")) for record in records]
    p50 = harness.percentile(latencies, 0.5)
    p95 = harness.percentile(latencies, 0.95)
    print(f"Latency: median={p50:.2f} ms, p95={p95:.2f} ms")

    print("Per-step latency (ms):")
    for field in STEP_FIELDS:
        values = [_as_float(record.get(field)) for record in records]
        print(
            f"  {field}: median={harness.percentile(values, 0.5):.2f}, "
            f"p95={harness.percentile(values, 0.95):.2f}, max={max(values, default=0.0):.2f}"
        )

    print("Mapping sub-step latency (ms):")
    for field in MAPPING_TIMING_FIELDS:
        values = [_as_float(record.get(f"map_{field}")) for record in records]
        print(
            f"  {field}: median={harness.percentile(values, 0.5):.2f}, "
            f"p95={harness.percentile(values, 0.95):.2f}, max={max(values, default=0.0):.2f}"
        )

    print("Check sub-step latency (ms):")
    for field in CHECK_TIMING_FIELDS:
        values = [_as_float(record.get(f"check_{field}")) for record in records]
        print(
            f"  check_{field}: median={harness.percentile(values, 0.5):.2f}, "
            f"p95={harness.percentile(values, 0.95):.2f}, max={max(values, default=0.0):.2f}"
        )

    ceb03 = next((record for record in records if str(record.get("id") or "") == "ceb-03"), None)
    if ceb03 is not None:
        details = ", ".join(
            f"{field}={_as_float(ceb03.get(f'map_{field}')):.2f}" for field in MAPPING_TIMING_FIELDS
        )
        print(f"ceb-03 mapping breakdown (ms): {details}")

    failures = _criterion_failures(records)
    missing_records = sum(1 for record in records if str(record.get("missing_fields") or ""))
    print(f"Missing-field criterion breakdown: {missing_records} record(s) with missing fields")
    for name, count in failures.items():
        print(f"  {name}={count}")

    print("5 slowest questions:")
    for index, record in enumerate(
        sorted(records, key=lambda item: _as_float(item.get("total_ms")), reverse=True)[:5],
        start=1,
    ):
        steps = " ".join(f"{field}={_as_float(record.get(field)):.2f}" for field in STEP_FIELDS)
        print(
            f"  {index}. {record.get('id') or '(no id)'}: "
            f"total={_as_float(record.get('total_ms')):.2f} ms | {steps} | "
            f"cause={_cause_text(record)}"
        )

    if records:
        p95_record = min(
            records, key=lambda item: abs(_as_float(item.get("total_ms")) - p95)
        )
        print(
            f"p95 cause: {p95_record.get('id') or '(no id)'} "
            f"total={_as_float(p95_record.get('total_ms')):.2f} ms, "
            f"dominant={p95_record.get('_dominant_step') or 'total_ms'}, "
            f"cause={_cause_text(p95_record)}"
        )


def report_informal_language_accuracy(path: Path) -> None:
    if not path.exists():
        print(f"Informal language file not found: {path}")
        return
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row.get("question") and row.get("expected_language")]
    if not rows:
        print("Informal language accuracy: no rows")
        return
    wrong: list[str] = []
    for row in rows:
        detected = detect_language(str(row["question"]), "en")
        actual = str(detected.get("language") or "")
        expected = str(row["expected_language"])
        if actual != expected:
            wrong.append(f"{row.get('id') or '(no id)'}: expected={expected}, actual={actual}")
    correct = len(rows) - len(wrong)
    rate = correct / len(rows)
    print(f"Informal language accuracy: {correct}/{len(rows)} = {rate:.3f}")
    for line in wrong:
        print(f"  wrong: {line}")


def write_results(records: list[dict], output_dir: Path, system: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    label = result_suffix(system) if system in SYSTEMS else str(system)
    path = output_dir / f"{timestamp}_{label}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for record in records:
            writer.writerow({column: record.get(column, "") for column in RESULT_COLUMNS})
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run evaluation questions through a selected system.")
    parser.add_argument("--file", type=Path, default=harness.DEFAULT_CSV, help="Questions CSV")
    parser.add_argument(
        "--language-file",
        type=Path,
        default=EVAL_DIR / "informal_language_questions.csv",
        help="Informal language accuracy CSV",
    )
    parser.add_argument("--mode", choices=MODES, default=None, help="SAREC mode alias")
    parser.add_argument("--system", choices=SYSTEM_CHOICES, default=None, help="Evaluation system")
    parser.add_argument("--llm-pace-seconds", type=float, default=5.0)
    parser.add_argument("--seed", type=int, default=harness.DEFAULT_SEED)
    parser.add_argument("--output-dir", type=Path, default=EVAL_DIR / "results")
    args = parser.parse_args(argv)

    try:
        system = _resolve_system(args.mode, args.system)
    except ValueError as exc:
        print(str(exc))
        return 2

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("sentence_transformers").setLevel(logging.WARNING)
    logging.getLogger("transformers").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    rows = harness.load_rows(args.file)
    if not rows:
        print(f"No usable rows found in {args.file}")
        return 1

    warmup_started = time.perf_counter()
    try:
        get_query_embedder().warm()
    except EmbeddingProblem as exc:
        logger.warning("Embedding warm-up unavailable: %s", exc.message)
    except Exception as exc:
        logger.warning("Embedding warm-up failed: %s", type(exc).__name__)
    warmup_ms = (time.perf_counter() - warmup_started) * 1000
    print(f"Embedding warm-up: {warmup_ms:.2f} ms")

    field_warmup_started = time.perf_counter()
    try:
        warmed_fields = warm_field_query_embeddings(get_services())
    except EmbeddingProblem as exc:
        logger.warning("Field query warm-up unavailable: %s", exc.code)
        warmed_fields = 0
    except Exception as exc:
        logger.warning("Field query warm-up failed: %s", type(exc).__name__)
        warmed_fields = 0
    field_warmup_ms = (time.perf_counter() - field_warmup_started) * 1000
    print(f"Field query warm-up: {field_warmup_ms:.2f} ms ({warmed_fields} vector(s))")

    topic_warmup_started = time.perf_counter()
    try:
        warmed_topics = warm_topic_descriptors()
    except Exception as exc:
        logger.warning("Topic descriptor warm-up failed: %s", type(exc).__name__)
        warmed_topics = 0
    topic_warmup_ms = (time.perf_counter() - topic_warmup_started) * 1000
    print(f"Topic descriptor warm-up: {topic_warmup_ms:.2f} ms ({warmed_topics} topic(s))")

    service_warmup_started = time.perf_counter()
    try:
        warmed = warm_service_embeddings(get_services())
    except EmbeddingProblem as exc:
        logger.warning("Service mapping warm-up unavailable: %s", exc.code)
        warmed = 0
    except Exception as exc:
        logger.warning("Service mapping warm-up failed: %s", type(exc).__name__)
        warmed = 0
    service_warmup_ms = (time.perf_counter() - service_warmup_started) * 1000
    print(f"Service mapping warm-up: {service_warmup_ms:.2f} ms ({warmed} service(s))")

    records = asyncio.run(evaluate_system_rows(rows, system, args.seed, args.llm_pace_seconds))
    path = write_results(records, args.output_dir, system)
    summarize(records, get_services(), llm_pace_seconds=args.llm_pace_seconds)
    report_informal_language_accuracy(args.language_file)
    print(f"Embedding model loads: {model_load_count()}")
    peak_memory = peak_process_memory_mib()
    if peak_memory is not None:
        print(f"Peak process memory: {peak_memory:.1f} MiB")
    print(f"Wrote {len(records)} rows to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
