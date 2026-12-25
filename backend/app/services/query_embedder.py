from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections import OrderedDict

from app.admin.indexing.embedder import (
    EmbeddingProblem,
    embed_texts,
    get_embedder,
    get_embedding_executor,
)

logger = logging.getLogger(__name__)

_UNAVAILABLE_MESSAGE = "The search index is temporarily unavailable."
_QUERY_CACHE_SIZE = 64
_singleton: QueryEmbedder | None = None
_singleton_lock = threading.Lock()
_warmup_started = False
_model_ready = True
_model_loading = False
_state_lock = threading.Lock()


class QueryEmbedder:
    def __init__(self, embedder=None, cache_size: int = _QUERY_CACHE_SIZE) -> None:
        self._embedder = embedder
        self._embedder_lock = threading.Lock()
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._cache_size = max(1, cache_size)

    def _get_embedder(self):
        if self._embedder is None:
            with self._embedder_lock:
                if self._embedder is None:
                    try:
                        self._embedder = get_embedder()
                    except Exception as exc:
                        raise EmbeddingProblem("embedding_unavailable", _UNAVAILABLE_MESSAGE) from exc
        return self._embedder

    def _encode_direct(self, texts: list[str]) -> list[list[float]]:
        try:
            return self._get_embedder().encode(list(texts))
        except Exception as exc:
            raise EmbeddingProblem("embedding_unavailable", _UNAVAILABLE_MESSAGE) from exc

    def _encode(self, texts: list[str]) -> list[list[float]]:
        try:
            return embed_texts(texts, embedder=self._get_embedder())
        except Exception as exc:
            raise EmbeddingProblem("embedding_unavailable", _UNAVAILABLE_MESSAGE) from exc

    def _embed(self, query: str, direct: bool = False) -> list[float]:
        text = str(query).strip()
        if not text:
            raise EmbeddingProblem("embedding_unavailable", _UNAVAILABLE_MESSAGE)

        with self._cache_lock:
            cached = self._cache.get(text)
            if cached is not None:
                self._cache.move_to_end(text)
                return list(cached)

        encoder = self._encode_direct if direct else self._encode
        vector = encoder([text])[0]
        with self._cache_lock:
            self._cache[text] = list(vector)
            self._cache.move_to_end(text)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return list(vector)

    def embed(self, query: str) -> list[float]:
        return self._embed(query)

    def embed_many(self, queries: list[str] | tuple[str, ...]) -> list[list[float]]:
        texts = [str(query).strip() for query in queries]
        if not texts:
            return []
        if any(not text for text in texts):
            raise EmbeddingProblem("embedding_unavailable", _UNAVAILABLE_MESSAGE)

        vectors: list[list[float] | None] = [None] * len(texts)
        missing: list[int] = []
        with self._cache_lock:
            for index, text in enumerate(texts):
                cached = self._cache.get(text)
                if cached is not None:
                    self._cache.move_to_end(text)
                    vectors[index] = list(cached)
                else:
                    missing.append(index)

        if missing:
            encoded = self._encode([texts[index] for index in missing])
            if len(encoded) != len(missing):
                raise EmbeddingProblem("embedding_unavailable", _UNAVAILABLE_MESSAGE)
            with self._cache_lock:
                for index, vector in zip(missing, encoded):
                    text = texts[index]
                    value = list(vector)
                    vectors[index] = value
                    self._cache[text] = list(value)
                    self._cache.move_to_end(text)
                    while len(self._cache) > self._cache_size:
                        self._cache.popitem(last=False)

        return [list(vector) for vector in vectors if vector is not None]

    async def aembed(self, query: str) -> list[float]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(get_embedding_executor(), self._embed, query, True)

    def warm(self) -> None:
        try:
            embed_texts(["ConnectHub search warm-up"], embedder=self._get_embedder())
        except Exception as exc:
            raise EmbeddingProblem("embedding_unavailable", _UNAVAILABLE_MESSAGE) from exc


def get_query_embedder() -> QueryEmbedder:
    global _singleton
    if _singleton is None:
        with _singleton_lock:
            if _singleton is None:
                _singleton = QueryEmbedder()
    return _singleton


def reset_query_embedder() -> None:
    global _singleton, _warmup_started, _model_ready, _model_loading
    from app.services.topic import reset_topic_descriptor_cache

    with _singleton_lock:
        _singleton = None
        _warmup_started = False
    reset_topic_descriptor_cache()
    with _state_lock:
        _model_ready = True
        _model_loading = False


def warmup_enabled() -> bool:
    raw = os.environ.get("SAREC_WARMUP", "true").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def model_ready() -> bool:
    with _state_lock:
        return _model_ready


def model_loading() -> bool:
    with _state_lock:
        return _model_loading


async def wait_for_model_ready(timeout_seconds: float, poll_interval: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while True:
        if not model_loading():
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return not model_loading()
        await asyncio.sleep(min(poll_interval, remaining))


def _warmup_enabled() -> bool:
    return warmup_enabled()


def _warmup_worker() -> None:
    global _model_ready, _model_loading
    failed = False
    try:
        get_query_embedder().warm()
    except EmbeddingProblem as exc:
        failed = True
        logger.warning("SAREC embedding warm-up unavailable: %s", exc.message)
    except Exception:
        failed = True
        logger.exception("SAREC embedding warm-up failed")

    try:
        from app.sarec import retrieval

        warmed_fields = retrieval.warm_field_query_embeddings()
        logger.info("SAREC field query warm-up: %s vector(s)", warmed_fields)
    except EmbeddingProblem as exc:
        failed = True
        logger.warning("SAREC field query warm-up unavailable: %s", exc.code)
    except Exception:
        failed = True
        logger.exception("SAREC field query warm-up failed")

    try:
        from app.services.topic import warm_topic_descriptors

        warmed_topics = warm_topic_descriptors()
        logger.info("SAREC topic query warm-up: %s topic(s)", warmed_topics)
    except Exception:
        logger.exception("SAREC topic query warm-up skipped")

    try:
        from app.sarec import mapping

        mapping.warm_service_embeddings()
    except EmbeddingProblem as exc:
        failed = True
        logger.warning("SAREC mapping warm-up unavailable: %s", exc.code)
    except Exception:
        failed = True
        logger.exception("SAREC mapping warm-up failed")

    with _state_lock:
        _model_loading = False
        _model_ready = not failed


def start_warmup() -> None:
    global _warmup_started, _model_ready, _model_loading
    if not _warmup_enabled():
        with _state_lock:
            _model_ready = True
            _model_loading = False
        return
    with _singleton_lock:
        if _warmup_started:
            return
        _warmup_started = True
    with _state_lock:
        _model_ready = False
        _model_loading = True
    try:
        threading.Thread(
            target=_warmup_worker,
            name="sarec-query-embedder-warmup",
            daemon=True,
        ).start()
    except Exception:
        with _singleton_lock:
            _warmup_started = False
        with _state_lock:
            _model_ready = False
            _model_loading = False
        logger.exception("SAREC warm-up thread failed to start")
