from __future__ import annotations

import asyncio
import logging
import time

from app.sarec import field_specs
from app.sarec.assessment import assess_field
from app.sarec.retrieval import FieldEmbedder, FieldRepository, retrieve_for_field
from app.services.query_embedder import get_query_embedder

logger = logging.getLogger(__name__)


def _passage_metadata(passage: object) -> dict | None:
    if not isinstance(passage, dict):
        return None
    return {key: value for key, value in passage.items() if key != "content"} or None


def _embed_queries(embedder: FieldEmbedder, queries: list[str]) -> dict[str, list[float]]:
    unique = list(dict.fromkeys(queries))
    if not unique:
        return {}
    batch = getattr(embedder, "embed_many", None)
    if callable(batch):
        vectors = [list(vector) for vector in batch(unique)]
    else:
        vectors = [list(embedder.embed(query)) for query in unique]
    if len(vectors) != len(unique):
        raise RuntimeError("embedding batch size mismatch")
    return dict(zip(unique, vectors))


async def run_selective(
    service: dict,
    missing_fields: list[str],
    candidates: dict[str, object],
    initial_queries: dict[str, list[str]],
    *,
    embedder: FieldEmbedder | None = None,
    repository: FieldRepository | None = None,
    rpc_timings: dict[str, float | int] | None = None,
    max_rounds: int | None = None,
    top_k: int | None = None,
) -> dict:
    rounds_limit = field_specs.max_rounds() if max_rounds is None else max(0, int(max_rounds))
    passage_limit = field_specs.top_k_round2() if top_k is None else max(1, int(top_k))
    service_en = " ".join(str(service.get("name") or "").split()) or "service"
    names = service.get("name_i18n")
    if isinstance(names, dict):
        name_en = " ".join(str(names.get("en") or "").split())
        if name_en:
            service_en = name_en
    embedder = embedder or get_query_embedder()

    tried: dict[str, set[str]] = {
        field: set(initial_queries.get(field) or []) for field in missing_fields
    }
    planned: dict[int, list[tuple[str, str]]] = {}
    all_queries: list[str] = []
    for round_number in range(1, rounds_limit + 1):
        for field in missing_fields:
            try:
                queries = list(field_specs.field_queries(service_en, field))
            except ValueError:
                continue
            query = queries[round_number] if round_number < len(queries) else None
            if not query or query in tried[field]:
                continue
            tried[field].add(query)
            planned.setdefault(round_number, []).append((field, query))
            all_queries.append(query)

    embedding_started = time.perf_counter()
    try:
        vector_by_query = _embed_queries(embedder, all_queries)
    except Exception as exc:
        logger.warning("Selective query embedding unavailable: %s", type(exc).__name__)
        vector_by_query = {}
    embedding_ms = (time.perf_counter() - embedding_started) * 1000

    remaining_fields = list(missing_fields)
    updated_outcomes: dict[str, dict] = {}
    rounds: list[dict] = []
    retrieval_ms_total = 0.0
    assessment_ms_total = 0.0
    stop_reason: str | None = None

    for round_number in range(1, rounds_limit + 1):
        if not remaining_fields:
            stop_reason = "no_unresolved_fields"
            break
        attempts = planned.get(round_number) or []
        if not attempts:
            stop_reason = "no_more_queries"
            break

        async def retrieve_attempt(field: str, query: str) -> tuple[list[dict], float]:
            started = time.perf_counter()
            vectors = [vector_by_query[query]] if query in vector_by_query else None
            passages = await asyncio.to_thread(
                retrieve_for_field,
                service,
                field,
                passage_limit,
                queries=[query],
                query_vectors=vectors,
                embedder=embedder,
                repository=repository,
                rpc_timings=rpc_timings,
            )
            return passages, (time.perf_counter() - started) * 1000

        retrieval_started = time.perf_counter()
        retrieved = await asyncio.gather(
            *(retrieve_attempt(field, query) for field, query in attempts)
        )
        retrieval_ms_total += (time.perf_counter() - retrieval_started) * 1000

        async def assess_attempt(field: str, passages: list[dict]) -> tuple[dict, float]:
            started = time.perf_counter()
            outcome = await asyncio.to_thread(assess_field, field, passages, candidates.get(field))
            return outcome, (time.perf_counter() - started) * 1000

        assessment_started = time.perf_counter()
        assessed = await asyncio.gather(
            *(
                assess_attempt(field, passages)
                for (field, _), (passages, _) in zip(attempts, retrieved)
            )
        )
        assessment_ms_total += (time.perf_counter() - assessment_started) * 1000

        before_resolved = len(updated_outcomes)
        round_trace: list[dict] = []
        for (field, query), (passages, retrieval_ms), (outcome, assessment_ms) in zip(
            attempts, retrieved, assessed
        ):
            retrieval_error = getattr(passages, "error", None)
            if retrieval_error is not None:
                outcome = dict(outcome)
                outcome["reason"] = retrieval_error
            trace = {
                "field": field,
                "queries": [query],
                "passages": len(passages),
                "retrieval_ms": round(retrieval_ms, 2),
                "assessment_ms": round(assessment_ms, 2),
                "status": str(outcome.get("status") or "missing"),
                "reason": str(outcome.get("reason") or "missing"),
                "retrieval_error": retrieval_error,
                "similarity": float(outcome.get("similarity") or 0.0),
                "coverage": float(outcome.get("coverage") or 0.0),
                "checks": dict(outcome.get("checks") or {}),
                "best_passage": _passage_metadata(outcome.get("best_passage")),
            }
            round_trace.append(trace)
            if trace["status"] == "supported":
                updated_outcomes[field] = outcome

        rounds.append({"round": round_number, "top_k": passage_limit, "results": round_trace})
        remaining_fields = [field for field in remaining_fields if field not in updated_outcomes]
        if len(updated_outcomes) == before_resolved:
            stop_reason = "no_new_support"
            break

    return {
        "attempted": bool(rounds),
        "max_rounds": rounds_limit,
        "top_k": passage_limit,
        "rounds": rounds,
        "outcomes": updated_outcomes,
        "resolved_fields": [field for field in missing_fields if field in updated_outcomes],
        "remaining_fields": remaining_fields,
        "reason": stop_reason,
        "timings": {
            "retrieval_ms": round(retrieval_ms_total, 2),
            "assessment_ms": round(assessment_ms_total, 2),
            "embedding_ms": round(embedding_ms, 2),
        },
    }
