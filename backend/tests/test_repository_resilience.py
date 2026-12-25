from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from app.sarec import decision, retrieval
from app.services import repository


class FakeQuery:
    def __init__(self, client: "FakeClient", name: str, fail_times: int, data: list[dict]) -> None:
        self.client = client
        self.name = name
        self.fail_times = fail_times
        self.data = data

    def select(self, *args, **kwargs) -> "FakeQuery":
        return self

    def eq(self, *args, **kwargs) -> "FakeQuery":
        return self

    def limit(self, *args, **kwargs) -> "FakeQuery":
        return self

    def order(self, *args, **kwargs) -> "FakeQuery":
        return self

    def execute(self) -> SimpleNamespace:
        self.client.calls.append(self.name)
        attempts = sum(1 for call in self.client.calls if call == self.name)
        if attempts <= self.client.fail_times:
            raise httpx.WriteError("connection dropped")
        return SimpleNamespace(data=list(self.data))


class FakeClient:
    def __init__(self, fail_times: int = 0, data: list[dict] | None = None) -> None:
        self.fail_times = fail_times
        self.data = data or []
        self.calls: list[str] = []

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, f"table:{name}", self.fail_times, self.data)

    def rpc(self, name: str, params: dict) -> FakeQuery:
        return FakeQuery(self, f"rpc:{name}", self.fail_times, self.data)


class FixedEmbedder:
    def embed(self, query: str) -> list[float]:
        return [1.0]


class FailingFieldRepository:
    def search_field_chunks(self, service_id: str, query_vector: list[float], top_k: int) -> list[dict]:
        raise repository.RepositoryReadError("field chunk search", "WriteError")

    def get_document_by_id(self, document_id: str) -> dict | None:
        return None


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(repository, "_RETRY_DELAYS", (0, 0))
    monkeypatch.setattr(repository.time, "sleep", lambda seconds: None)


@pytest.fixture(autouse=True)
def empty_evidence_caches():
    repository.clear_service_evidence_cache()
    yield
    repository.clear_service_evidence_cache()


class BatchQuery:
    def __init__(self, client: "BatchClient", table: str) -> None:
        self.client = client
        self.table = table
        self.filters: list[tuple] = []

    def select(self, *args, **kwargs) -> "BatchQuery":
        return self

    def eq(self, column: str, value: object) -> "BatchQuery":
        self.filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: object) -> "BatchQuery":
        self.filters.append(("in_", column, list(values)))
        return self

    def order(self, *args, **kwargs) -> "BatchQuery":
        return self

    def execute(self) -> SimpleNamespace:
        self.client.calls.append((self.table, self.filters))
        return SimpleNamespace(data=[dict(row) for row in self.client.data.get(self.table, [])])


class BatchClient:
    def __init__(self, data: dict[str, list[dict]]) -> None:
        self.data = data
        self.calls: list[tuple[str, list[tuple]]] = []

    def table(self, name: str) -> BatchQuery:
        return BatchQuery(self, name)


def test_search_field_chunks_retries_then_succeeds(monkeypatch):
    client = FakeClient(fail_times=2, data=[{"id": "chunk-1"}])
    monkeypatch.setattr(repository, "supabase", client)

    rows = repository.search_field_chunks("svc-1", [1.0], 5)

    assert rows == [{"id": "chunk-1"}]
    assert client.calls == ["rpc:match_field_chunks"] * 3


def test_services_read_retries_then_succeeds(monkeypatch):
    client = FakeClient(fail_times=1, data=[{"id": "svc-1"}])
    monkeypatch.setattr(repository, "supabase", client)

    assert repository.get_services() == [{"id": "svc-1"}]
    assert client.calls == ["table:services"] * 2


def test_search_field_chunks_always_fails_without_traceback(monkeypatch, caplog):
    import logging

    caplog.set_level(logging.WARNING, logger="app.services.repository")
    client = FakeClient(fail_times=3)
    monkeypatch.setattr(repository, "supabase", client)

    with pytest.raises(repository.RepositoryReadError) as raised:
        repository.search_field_chunks("svc-1", [1.0], 5)

    assert raised.value.cause_type == "WriteError"
    assert client.calls == ["rpc:match_field_chunks"] * 3
    assert "WriteError" in caplog.text
    assert "Traceback" not in caplog.text


def test_count_embedded_chunks_returns_none_when_read_fails(monkeypatch):
    monkeypatch.setattr(
        repository,
        "get_approved_documents_for_service",
        lambda service_id: [{"id": "doc-1"}],
    )

    def fail(operation, build):
        raise repository.RepositoryReadError(operation, "WriteError")

    monkeypatch.setattr(repository, "_execute_read", fail)

    assert repository.count_embedded_chunks_for_service("svc-1") is None


def test_retrieval_marks_failed_search_as_retrieval_error():
    service = {"id": "svc-1", "name": "Business Permit", "name_i18n": {"en": "Business Permit"}}

    passages = retrieval.retrieve_for_field(
        service,
        "fees",
        embedder=FixedEmbedder(),
        repository=FailingFieldRepository(),
    )

    assert list(passages) == []
    assert passages.error == "retrieval_error"


def test_decision_uses_retrieval_unavailable_reason():
    result = decision.decide(
        {"id": "svc-1"},
        [{"field": "fees", "status": "missing", "reason": "retrieval_error"}],
    )

    assert result["reason_code"] == "retrieval_unavailable"


def test_get_chunks_for_documents_uses_one_in_query(monkeypatch):
    rows = [
        {"id": "chunk-1", "document_id": "doc-1", "position": 1},
        {"id": "chunk-2", "document_id": "doc-2", "position": 1},
    ]
    client = BatchClient({"chunks": rows})
    monkeypatch.setattr(repository, "supabase", client)

    grouped = repository.get_chunks_for_documents(["doc-1", "doc-2"])

    assert grouped == {"doc-1": [rows[0]], "doc-2": [rows[1]]}
    assert client.calls == [
        ("chunks", [("in_", "document_id", ["doc-1", "doc-2"])]),
    ]


def test_service_evidence_cache_reuses_documents_and_fields(monkeypatch):
    documents = [
        {
            "id": "doc-1",
            "service_id": "svc-1",
            "status": "approved",
            "published_at": "2026-01-01T00:00:00+00:00",
            "validity_until": "2030-12-31",
        }
    ]
    rows = [
        {
            "id": "field-1",
            "document_id": "doc-1",
            "service_id": "svc-1",
            "field_key": "requirements",
            "value": {"en": "Valid ID"},
        }
    ]
    client = BatchClient({"documents": documents, "document_fields": rows})
    monkeypatch.setattr(repository, "supabase", client)

    assert repository.get_documents_for_service("svc-1") == documents
    assert repository.get_approved_documents_for_service("svc-1") == documents
    assert repository.get_document_fields_for_documents(["doc-1"], "svc-1") == {"doc-1": rows}
    assert repository.get_document_fields_for_documents(["doc-1"], "svc-1") == {"doc-1": rows}
    assert client.calls == [
        ("documents", [("eq", "service_id", "svc-1")]),
        ("document_fields", [("eq", "service_id", "svc-1")]),
    ]

    repository.clear_service_evidence_cache("svc-1")
    repository.get_documents_for_service("svc-1")
    repository.get_document_fields_for_documents(["doc-1"], "svc-1")
    assert len(client.calls) == 4


def test_service_evidence_cache_expires(monkeypatch):
    documents = [{"id": "doc-1", "service_id": "svc-1"}]
    client = BatchClient({"documents": documents})
    monkeypatch.setattr(repository, "supabase", client)

    repository.get_documents_for_service("svc-1")
    repository._service_documents_cache["svc-1"] = (0.0, documents)
    repository.get_documents_for_service("svc-1")

    assert len(client.calls) == 2
