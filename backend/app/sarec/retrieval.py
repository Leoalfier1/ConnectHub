from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Sequence
from typing import Protocol

from app.sarec import field_specs
from app.services import repository as default_repository
from app.services.query_embedder import get_query_embedder

logger = logging.getLogger(__name__)

DEFAULT_TOP_K = 8
FIELD_QUERY_CACHE_SIZE = 256
FIELD_TEMPLATE_VERSION = hashlib.sha256(
    json.dumps(field_specs.QUERY_TEMPLATES, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]
_FIELD_QUERY_CACHE: OrderedDict[tuple[str, str, str], tuple[str, list[float]]] = OrderedDict()
_FIELD_QUERY_CACHE_LOCK = threading.Lock()


class FieldSearchResult(list):
    def __init__(self, values=()) -> None:
        super().__init__(values)
        self.error: str | None = None


class FieldEmbedder(Protocol):
    def embed(self, query: str) -> list[float]: ...

    def embed_many(self, queries: list[str]) -> list[list[float]]: ...


class FieldRepository(Protocol):
    def search_field_chunks(
        self,
        service_id: str,
        query_vector: list[float],
        top_k: int,
    ) -> list[dict]: ...

    def get_document_by_id(self, document_id: str) -> dict | None: ...


def blend_enabled() -> bool:
    raw = os.getenv("SAREC_BLEND", "on").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _collapse(text: object) -> str:
    return " ".join(str(text or "").split())


def _service_english_name(service: dict) -> str:
    names = service.get("name_i18n")
    if isinstance(names, dict):
        for key in ("en", "*"):
            value = _collapse(names.get(key))
            if value:
                return value
    return _collapse(service.get("name")) or "service"


def _service_rows(services: object) -> list[dict]:
    if isinstance(services, dict):
        rows = services.get("data")
        return [row for row in (rows or []) if isinstance(row, dict)]
    return [row for row in (services or []) if isinstance(row, dict)]


def _encode_queries(queries: Sequence[str], embedder: FieldEmbedder) -> list[list[float]]:
    texts = [str(query) for query in queries]
    if not texts:
        return []
    batch = getattr(embedder, "embed_many", None)
    if callable(batch):
        vectors = [list(vector) for vector in batch(texts)]
    else:
        vectors = [list(embedder.embed(text)) for text in texts]
    if len(vectors) != len(texts):
        raise RuntimeError("embedding batch size mismatch")
    return vectors


def _field_query_key(service_id: str, field: str) -> tuple[str, str, str]:
    return service_id, str(field), FIELD_TEMPLATE_VERSION


def _cached_field_vector(service_id: str, field: str, service_en: str) -> list[float] | None:
    key = _field_query_key(service_id, field)
    with _FIELD_QUERY_CACHE_LOCK:
        cached = _FIELD_QUERY_CACHE.get(key)
        if cached is None:
            return None
        cached_name, vector = cached
        if cached_name != service_en:
            del _FIELD_QUERY_CACHE[key]
            return None
        _FIELD_QUERY_CACHE.move_to_end(key)
        return list(vector)


def _store_field_vectors(rows: Sequence[tuple[str, str, str, Sequence[float]]]) -> None:
    if not rows:
        return
    with _FIELD_QUERY_CACHE_LOCK:
        for service_id, field, service_en, vector in rows:
            key = _field_query_key(service_id, field)
            _FIELD_QUERY_CACHE[key] = (service_en, list(vector))
            _FIELD_QUERY_CACHE.move_to_end(key)
        while len(_FIELD_QUERY_CACHE) > FIELD_QUERY_CACHE_SIZE:
            _FIELD_QUERY_CACHE.popitem(last=False)


def reset_field_query_cache() -> None:
    with _FIELD_QUERY_CACHE_LOCK:
        _FIELD_QUERY_CACHE.clear()


def warm_field_query_embeddings(
    services: object = None,
    embedder: FieldEmbedder | None = None,
) -> int:
    if services is None:
        from app.services.repository import get_services

        services = get_services()
    active = embedder or get_query_embedder()
    pending: list[tuple[str, str, str, str]] = []
    ready = 0
    for service in _service_rows(services):
        service_id = str(service.get("id") or "")
        if not service_id:
            continue
        service_en = _service_english_name(service)
        for field in field_specs.FIELD_ORDER:
            vector = _cached_field_vector(service_id, field, service_en)
            if vector is not None:
                ready += 1
                continue
            query = field_specs.field_queries(service_en, field)[0]
            pending.append((service_id, field, service_en, query))
    if pending:
        vectors = _encode_queries([row[3] for row in pending], active)
        _store_field_vectors(
            [
                (service_id, field, service_en, vector)
                for (service_id, field, service_en, _), vector in zip(pending, vectors)
            ]
        )
        ready += len(pending)
    return ready


def _ensure_fixed_field_vectors(
    service: dict,
    fields: Sequence[str],
    embedder: FieldEmbedder,
) -> dict[str, list[float]]:
    service_id = str(service.get("id") or "")
    if not service_id:
        return {}
    service_en = _service_english_name(service)
    fixed: dict[str, list[float]] = {}
    missing: list[str] = []
    for field in fields:
        key = str(field)
        vector = _cached_field_vector(service_id, key, service_en)
        if vector is None:
            missing.append(key)
        else:
            fixed[key] = vector
    if missing:
        warm_field_query_embeddings([service], embedder=embedder)
        for field in missing:
            vector = _cached_field_vector(service_id, field, service_en)
            if vector is not None:
                fixed[field] = vector
    return fixed


def _document_metadata(repository: FieldRepository, document_id: str, title: object) -> dict:
    getter = getattr(repository, "get_document_by_id", None)
    document = getter(document_id) if callable(getter) else None
    if not isinstance(document, dict):
        document = {}
    return {
        "id": document_id,
        "title": _collapse(title or document.get("title")) or None,
        "status": document.get("status"),
        "published_at": document.get("published_at"),
        "validity_until": document.get("validity_until"),
    }


def _passage(
    row: dict,
    repository: FieldRepository,
    document_cache: dict[str, dict],
) -> dict:
    document_id = str(row.get("document_id") or "")
    if document_id and document_id not in document_cache:
        document_cache[document_id] = _document_metadata(
            repository,
            document_id,
            row.get("document_title"),
        )
    document = document_cache.get(document_id) or _document_metadata(repository, "", row.get("document_title"))
    content = str(row.get("content") or "")
    return {
        "id": str(row.get("id") or "") or f"{document_id}:{content}",
        "document_id": document_id,
        "document": document,
        "title": document.get("title"),
        "content": content,
        "section": str(row.get("section") or ""),
        "page": row.get("page_number"),
        "similarity": float(row.get("similarity") or 0.0),
    }


def _queries(field: str, service_en: str, question: str | None) -> list[str]:
    primary = field_specs.field_queries(service_en, field)[0]
    queries = [primary]
    context = _collapse(question)
    if context and blend_enabled():
        queries.append(f"{primary} Context: {context}")
    return queries


def build_field_queries(
    service: dict,
    field: str,
    question: str | None = None,
) -> list[str]:
    return _queries(field, _service_english_name(service), question)


def embed_field_queries(
    service: dict,
    fields: Sequence[str],
    question: str | None = None,
    embedder: FieldEmbedder | None = None,
) -> dict[str, list[list[float]]]:
    embedder = embedder or get_query_embedder()
    service_en = _service_english_name(service)
    fixed_vectors = _ensure_fixed_field_vectors(service, fields, embedder)
    queries_by_field: dict[str, list[str]] = {}
    context_queries: list[str] = []
    context_by_field: dict[str, str | None] = {}
    context = _collapse(question)
    use_blend = bool(context) and blend_enabled()
    for field in fields:
        key = str(field)
        primary = field_specs.field_queries(service_en, key)[0]
        queries = [primary]
        context_by_field[key] = None
        if use_blend:
            context_query = f"{primary} Context: {context}"
            queries.append(context_query)
            context_queries.append(context_query)
            context_by_field[key] = context_query
        queries_by_field[key] = queries
    if not queries_by_field:
        return {}
    if any(key not in fixed_vectors for key in queries_by_field):
        raise RuntimeError("missing field query vector")
    context_vectors = _encode_queries(context_queries, embedder) if context_queries else []
    vector_by_context = dict(zip(context_queries, context_vectors))
    return {
        key: [
            list(fixed_vectors[key]),
            *(
                [list(vector_by_context[context_by_field[key]])]
                if context_by_field[key] in vector_by_context
                else []
            ),
        ]
        for key in queries_by_field
    }


def retrieve_for_field(
    service: dict,
    field: str,
    top_k: int = DEFAULT_TOP_K,
    *,
    question: str | None = None,
    queries: Sequence[str] | None = None,
    query_vectors: Sequence[Sequence[float]] | None = None,
    embedder: FieldEmbedder | None = None,
    repository: FieldRepository | None = None,
    rpc_timings: dict[str, float | int] | None = None,
) -> list[dict]:
    spec = field_specs.get_spec(field)
    service_id = str(service.get("id") or "")
    if not service_id:
        return []

    embedder = embedder or get_query_embedder()
    repository = repository or default_repository
    limit = max(1, int(top_k))
    document_cache: dict[str, dict] = {}
    merged: dict[str, dict] = {}

    selected_queries = (
        [str(query) for query in queries if str(query).strip()]
        if queries is not None
        else _queries(field, _service_english_name(service), question)
    )
    vectors = [list(vector) for vector in query_vectors] if query_vectors is not None else None
    retrieval_failed = False
    for index, query in enumerate(selected_queries):
        try:
            if vectors is not None:
                if index >= len(vectors):
                    raise RuntimeError("missing query vector")
                vector = list(vectors[index])
            else:
                vector = list(embedder.embed(query))
        except Exception as exc:
            retrieval_failed = True
            logger.warning("Field embedding unavailable for %s: %s", spec.field, type(exc).__name__)
            continue
        if not vector:
            retrieval_failed = True
            continue
        try:
            rpc_started = time.perf_counter()
            rows = repository.search_field_chunks(service_id, vector, limit)
            if rpc_timings is not None:
                rpc_timings["rpc_ms"] = float(rpc_timings.get("rpc_ms") or 0.0) + (
                    time.perf_counter() - rpc_started
                ) * 1000
                rpc_timings["rpc_calls"] = int(rpc_timings.get("rpc_calls") or 0) + 1
        except Exception as exc:
            retrieval_failed = True
            logger.warning("Field chunk search failed for %s: %s", spec.field, type(exc).__name__)
            continue
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            passage = _passage(row, repository, document_cache)
            previous = merged.get(passage["id"])
            if previous is None or passage["similarity"] > previous["similarity"]:
                merged[passage["id"]] = passage

    result = FieldSearchResult(
        sorted(merged.values(), key=lambda item: item["similarity"], reverse=True)[:limit]
    )
    if retrieval_failed and not result:
        result.error = "retrieval_error"
    return result
