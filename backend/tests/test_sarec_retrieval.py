import asyncio
import logging
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from types import SimpleNamespace

import pytest

from app.admin.indexing import embedder as embedder_module
from app.admin.indexing.embedder import EmbeddingProblem
from app.sarec import field_specs, mapping, retrieval
from app.services import query_embedder, repository
from scripts import embed_missing


class FakeEmbedder:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.fail = fail

    def encode(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self.fail:
            raise RuntimeError("internal model path secret")
        return [[float(len(text)), 1.0] for text in texts]


class FakeBatchEmbedder:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, query: str) -> list[float]:
        self.calls.append([query])
        return [float(len(query)), 1.0]

    def embed_many(self, queries: list[str]) -> list[list[float]]:
        self.calls.append(list(queries))
        return [[float(len(query)), 1.0] for query in queries]


class FakeRpc:
    def __init__(self, data: list[dict], fail: bool) -> None:
        self.data = data
        self.fail = fail

    def execute(self):
        if self.fail:
            raise RuntimeError("internal dsn secret")
        return SimpleNamespace(data=self.data)


class FakeSupabase:
    def __init__(self, data: list[dict] | None = None, fail: bool = False) -> None:
        self.data = data or []
        self.fail = fail
        self.calls: list[tuple[str, dict]] = []

    def rpc(self, name: str, params: dict):
        self.calls.append((name, params))
        return FakeRpc(self.data, self.fail)


class FakeTableQuery:
    def __init__(self, data: list[dict], on_update) -> None:
        self.data = data
        self.on_update = on_update
        self.filters: list[tuple[str, object]] = []
        self.is_filters: list[tuple[str, object]] = []
        self.update_values: dict | None = None

    def select(self, columns: str):
        return self

    def eq(self, column: str, value: object):
        self.filters.append((column, value))
        return self

    def is_(self, column: str, value: object):
        self.is_filters.append((column, value))
        return self

    def update(self, values: dict):
        self.update_values = values
        return self

    def execute(self):
        if self.update_values is not None:
            self.on_update(self.update_values, self.filters)
            return SimpleNamespace(data=[])
        return SimpleNamespace(data=self.data)


class FakeScriptSupabase:
    def __init__(self, data: dict[str, list[dict]]) -> None:
        self.data = data
        self.updates: list[tuple[dict, list[tuple[str, object]]]] = []

    def table(self, name: str):
        return FakeTableQuery(
            self.data.get(name, []),
            lambda values, filters: self.updates.append((values, filters)),
        )


@pytest.fixture(autouse=True)
def reset_field_query_cache():
    retrieval.reset_field_query_cache()
    yield
    retrieval.reset_field_query_cache()


def test_query_embedder_caches_repeated_queries():
    fake = FakeEmbedder()
    embedder = query_embedder.QueryEmbedder(embedder=fake, cache_size=2)

    first = embedder.embed("Unsa ang requirements?")
    second = embedder.embed("Unsa ang requirements?")
    assert first == second
    assert len(fake.calls) == 1

    embedder.embed("Ano ang requirements?")
    embedder.embed("What are the fees?")
    embedder.embed("Unsa ang requirements?")
    assert len(fake.calls) == 4


def test_query_embedder_batch_matches_single_calls_and_caches():
    queries = ["Unsa ang requirements?", "Ano ang bayad?", "Where is the office?"]
    batched_embedder = query_embedder.QueryEmbedder(embedder=FakeEmbedder())
    single_embedder = query_embedder.QueryEmbedder(embedder=FakeEmbedder())

    batched = batched_embedder.embed_many(queries)
    singles = [single_embedder.embed(query) for query in queries]

    assert batched == singles
    assert len(batched_embedder._embedder.calls) == 1
    assert batched_embedder._embedder.calls == [queries]
    assert batched_embedder.embed_many(queries) == batched
    assert len(batched_embedder._embedder.calls) == 1


def test_field_query_warmup_batches_all_fields_and_reuses_fixed_vectors(monkeypatch):
    monkeypatch.setenv("SAREC_BLEND", "on")
    service = {
        "id": "svc-field-cache",
        "name": "business_permit",
        "name_i18n": {"en": "Business Permit"},
    }
    embedder = FakeBatchEmbedder()

    warmed = retrieval.warm_field_query_embeddings([service], embedder=embedder)

    assert warmed == len(field_specs.FIELD_ORDER)
    assert len(embedder.calls) == 1
    assert len(embedder.calls[0]) == len(field_specs.FIELD_ORDER)
    assert all("Business Permit" in query for query in embedder.calls[0])

    vectors = retrieval.embed_field_queries(
        service,
        field_specs.FIELD_ORDER,
        question="Unsa ang mga requirements?",
        embedder=embedder,
    )

    assert len(embedder.calls) == 2
    assert all("Context:" in query for query in embedder.calls[1])
    assert all("Business Permit" in query for query in embedder.calls[1])
    assert all(len(vector) == 2 for vector in vectors.values())


def test_blend_queries_for_a_question_use_one_batched_encode_call(monkeypatch):
    monkeypatch.setenv("SAREC_BLEND", "on")
    service = {
        "id": "svc-blend",
        "name": "business_permit",
        "name_i18n": {"en": "Business Permit"},
    }
    embedder = FakeBatchEmbedder()
    retrieval.warm_field_query_embeddings([service], embedder=embedder)
    retrieval.embed_field_queries(
        service,
        field_specs.FIELD_ORDER,
        question="Unsa ang mga requirements?",
        embedder=embedder,
    )

    assert len(embedder.calls) == 2
    blend_calls = [call for call in embedder.calls if any("Context:" in query for query in call)]
    assert len(blend_calls) == 1
    assert len(blend_calls[0]) == len(field_specs.FIELD_ORDER)
    assert all("Unsa ang mga requirements?" in query for query in blend_calls[0])


def test_blend_can_be_disabled(monkeypatch):
    monkeypatch.setenv("SAREC_BLEND", "off")
    service = {
        "id": "svc-blend-off",
        "name": "business_permit",
        "name_i18n": {"en": "Business Permit"},
    }
    embedder = FakeBatchEmbedder()
    retrieval.warm_field_query_embeddings([service], embedder=embedder)
    vectors = retrieval.embed_field_queries(
        service,
        field_specs.FIELD_ORDER,
        question="Unsa ang mga requirements?",
        embedder=embedder,
    )

    assert len(embedder.calls) == 1
    assert all(len(vector) == 1 for vector in vectors.values())
    assert len(retrieval.build_field_queries(service, "fees", question="Unsa ang mga requirements?")) == 1


def test_field_query_cache_rebatches_when_service_name_changes():
    service = {
        "id": "svc-field-cache",
        "name": "business_permit",
        "name_i18n": {"en": "Business Permit"},
    }
    embedder = FakeBatchEmbedder()
    retrieval.warm_field_query_embeddings([service], embedder=embedder)

    renamed = dict(service)
    renamed["name_i18n"] = {"en": "Renamed Permit"}
    vectors = retrieval.embed_field_queries(
        renamed,
        field_specs.FIELD_ORDER,
        embedder=embedder,
    )

    assert len(embedder.calls) == 2
    assert len(embedder.calls[1]) == len(field_specs.FIELD_ORDER)
    assert all("Renamed Permit" in query for query in embedder.calls[1])
    assert all(len(vector) == 1 for vector in vectors.values())


def test_query_embedder_maps_failures_to_plain_code():
    embedder = query_embedder.QueryEmbedder(embedder=FakeEmbedder(fail=True))
    with pytest.raises(EmbeddingProblem) as caught:
        embedder.embed("Unsa ang requirements?")
    assert caught.value.code == "embedding_unavailable"
    assert "internal model path secret" not in str(caught.value)


def test_query_embedder_async_uses_dedicated_executor():
    fake = FakeEmbedder()
    embedder = query_embedder.QueryEmbedder(embedder=fake)
    vector = asyncio.run(embedder.aembed("hello"))
    assert vector == [5.0, 1.0]
    assert fake.calls == [["hello"]]


def test_concurrent_encode_creates_one_model(monkeypatch, caplog):
    instances: list[object] = []

    class FakeModel:
        def __init__(self, name: str, device: str | None = None) -> None:
            instances.append(self)
            time.sleep(0.02)

        def encode(self, texts: list[str], **kwargs) -> list[list[float]]:
            return [[float(len(text)), 1.0] for text in texts]

    monkeypatch.setenv("EMBEDDING_BACKEND", "sentence-transformers")
    monkeypatch.setenv("EMBEDDING_MODEL", "fake-model")
    monkeypatch.setenv("EMBEDDING_DIM", "2")
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=FakeModel))
    embedder_module.reset_embedder_singleton()
    query_embedder.reset_query_embedder()
    caplog.clear()

    try:
        with caplog.at_level(logging.INFO, logger=embedder_module.__name__):
            with ThreadPoolExecutor(max_workers=50) as pool:
                futures = [
                    pool.submit(embedder_module.embed_texts, [f"text-{index}"])
                    for index in range(50)
                ]
                results = [future.result() for future in futures]

        assert len(instances) == 1
        assert embedder_module.model_load_count() == 1
        assert all(len(vector) == 2 for result in results for vector in result)
        assert query_embedder.get_query_embedder()._get_embedder() is embedder_module.get_embedder()
        assert sum(
            "embedding model loaded" in record.getMessage() for record in caplog.records
        ) == 1
    finally:
        embedder_module.reset_embedder_singleton()
        query_embedder.reset_query_embedder()


def test_warmup_can_be_disabled(monkeypatch):
    monkeypatch.setenv("SAREC_WARMUP", "false")
    assert query_embedder._warmup_enabled() is False


def test_fastapi_lifespan_starts_warmup_in_background(monkeypatch):
    import app.main as app_main

    calls: list[str] = []
    monkeypatch.setattr(app_main, "start_warmup", lambda: calls.append("start"))

    async def run_lifespan():
        async with app_main.lifespan(app_main.app):
            pass

    asyncio.run(run_lifespan())

    assert calls == ["start"]


def test_start_warmup_runs_in_background(monkeypatch):
    started = threading.Event()
    release = threading.Event()
    calls: list[str] = []

    class BlockingQueryEmbedder:
        def warm(self) -> None:
            calls.append("warm")
            started.set()
            assert release.wait(2)

    monkeypatch.setenv("SAREC_WARMUP", "true")
    monkeypatch.setattr(query_embedder, "get_query_embedder", lambda: BlockingQueryEmbedder())
    monkeypatch.setattr(retrieval, "warm_field_query_embeddings", lambda: 0)
    monkeypatch.setattr(mapping, "warm_service_embeddings", lambda: None)
    query_embedder.reset_query_embedder()

    try:
        began = time.monotonic()
        query_embedder.start_warmup()

        assert started.wait(1)
        assert time.monotonic() - began < 1
        assert query_embedder.model_ready() is False
        assert query_embedder.model_loading() is True

        release.set()
        deadline = time.monotonic() + 2
        while query_embedder.model_loading() and time.monotonic() < deadline:
            time.sleep(0.01)

        assert query_embedder.model_ready() is True
        assert calls == ["warm"]
    finally:
        release.set()
        query_embedder.reset_query_embedder()


def test_search_field_chunks_calls_rpc_with_sanitized_params(monkeypatch):
    rows = [{"id": "chunk-1", "similarity": 0.9}]
    fake = FakeSupabase(rows)
    monkeypatch.setattr(repository, "supabase", fake)
    vector = [0.25] * 1024

    result = repository.search_field_chunks("service-1", vector, 5, date(2026, 11, 22))

    assert result == rows
    assert fake.calls == [
        (
            "match_field_chunks",
            {
                "query_embedding": vector,
                "match_count": 5,
                "filter_service": "service-1",
                "p_today": "2026-11-22",
            },
        )
    ]


def test_search_field_chunks_failures_are_reported(monkeypatch):
    fake = FakeSupabase(fail=True)
    monkeypatch.setattr(repository, "supabase", fake)
    monkeypatch.setattr(repository, "_RETRY_DELAYS", (0, 0))
    monkeypatch.setattr(repository.time, "sleep", lambda seconds: None)

    with pytest.raises(repository.RepositoryReadError):
        repository.search_field_chunks("service-1", [0.25], 5, date(2026, 11, 22))


def test_embed_missing_dry_run_counts_documents(monkeypatch, capsys):
    fake = FakeScriptSupabase(
        {
            "documents": [
                {"id": "doc-1", "title": "Permit guide", "status": "approved", "published_at": "2026-01-01"},
                {"id": "doc-2", "title": "Draft guide", "status": "approved", "published_at": None},
            ],
            "chunks": [
                {"id": "chunk-1", "document_id": "doc-1", "content": "First"},
                {"id": "chunk-2", "document_id": "doc-1", "content": "Second"},
                {"id": "chunk-3", "document_id": "doc-2", "content": "Third"},
            ],
        }
    )
    monkeypatch.setattr(embed_missing, "supabase", fake)

    total, documents = embed_missing.run(apply=False)

    assert (total, documents) == (2, 1)
    assert fake.updates == []
    output = capsys.readouterr().out
    assert "DRY RUN: 2 missing chunk(s) across 1 document(s)." in output
    assert "Permit guide (doc-1): 2 chunk(s)" in output
    assert "Draft guide" not in output


def test_embed_missing_apply_uses_batches(monkeypatch, capsys):
    fake = FakeScriptSupabase(
        {
            "documents": [
                {"id": "doc-1", "title": "Permit guide", "status": "approved", "published_at": "2026-01-01"},
            ],
            "chunks": [
                {"id": "chunk-1", "document_id": "doc-1", "content": "First"},
                {"id": "chunk-2", "document_id": "doc-1", "content": "Second"},
                {"id": "chunk-3", "document_id": "doc-1", "content": "Third"},
            ],
        }
    )
    embedder = FakeEmbedder()
    monkeypatch.setattr(embed_missing, "supabase", fake)
    monkeypatch.setattr(embed_missing, "embedding_batch_size", lambda: 2)

    total, documents = embed_missing.run(apply=True, embedder=embedder)

    assert (total, documents) == (3, 1)
    assert embedder.calls == [["First", "Second"], ["Third"]]
    assert [values for values, _ in fake.updates] == [
        {"embedding": [5.0, 1.0]},
        {"embedding": [6.0, 1.0]},
        {"embedding": [5.0, 1.0]},
    ]
    assert "APPLY: 3 missing chunk(s) across 1 document(s)." in capsys.readouterr().out
