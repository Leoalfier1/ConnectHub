from __future__ import annotations

import asyncio
import os

import pytest

from tests.fixtures.fake_baselines import FakeEmbedder, FakeRepository


SERVICE = {
    "id": "svc-1",
    "name": "Test Permit",
    "name_i18n": {"en": "Test Permit"},
    "keywords": ["test permit", "permit"],
    "required_fields": ["requirements", "fees"],
}
DOCUMENT = {
    "id": "doc-1",
    "title": "Test Permit Guide",
    "status": "approved",
    "published_at": "2026-01-01T00:00:00Z",
}
FIELDS = {
    "doc-1": [
        {"document_id": "doc-1", "field_key": "requirements", "value": {"en": ["Form A", "ID"]}},
        {"document_id": "doc-1", "field_key": "fees", "value": {"en": {"amount": "PHP 100", "note": ""}}},
    ]
}
CHUNKS = [
    {
        "id": "chunk-1",
        "document_id": "doc-1",
        "document_title": "Test Permit Guide",
        "content": "Requirements: Form A and ID. Fee: PHP 100.",
        "section": "requirements",
        "page_number": 1,
        "similarity": 0.91,
    }
]


@pytest.fixture
def fake_repo(monkeypatch):
    repo = FakeRepository(
        service=SERVICE,
        documents=[DOCUMENT],
        fields_by_document=FIELDS,
        chunks=CHUNKS,
    )
    monkeypatch.setattr("app.sarec.baselines.common.repository", repo)
    monkeypatch.setattr("app.sarec.baselines.systems.repository", repo)
    monkeypatch.setattr("app.services.pipeline.repository", repo)
    monkeypatch.setattr("app.services.document_evidence.repository", repo)
    monkeypatch.setattr("app.sarec.retrieval.default_repository", repo)
    return repo


@pytest.fixture
def fake_embedder(monkeypatch):
    embedder = FakeEmbedder()
    monkeypatch.setattr("app.sarec.baselines.systems.get_query_embedder", lambda: embedder)
    return embedder


def _run(system, question="What are the requirements for Test Permit?", **kwargs):
    from app.sarec.baselines import run_system

    return asyncio.run(run_system(system, question, "en", **kwargs))


def test_baselines_share_same_mapping(fake_repo, fake_embedder, monkeypatch):
    monkeypatch.setenv("EVAL_MODE", "true")
    calls = []

    def fake_map(question, language, services):
        calls.append((question, language, len(services)))
        return {
            "service_id": "svc-1",
            "confidence": 0.9,
            "requested_fields": ["requirements"],
            "method": "keyword",
            "ambiguous": False,
            "alternatives": [],
            "matched_keywords": ["test permit"],
            "score": 3,
            "timings": {},
        }

    monkeypatch.setattr("app.sarec.baselines.common.map_question", fake_map)

    async def fake_check(job):
        return None

    async def fake_prepare(job):
        from app.services.jobs import set_result

        await set_result(
            job.id,
            {
                "status": "sufficient",
                "service": {"id": "svc-1", "name": "Test Permit", "title": "Test Permit"},
                "checking_summary": {
                    "mode": "full",
                    "detection": {},
                    "mapping": (job.evidence_summary or {}).get("mapping") or {},
                    "retrieval": {},
                    "assessment": [],
                    "selective_retrieval": {},
                    "decision": {},
                    "timings": {},
                },
            },
        )

    monkeypatch.setattr("app.sarec.baselines.systems.pipeline.check_evidence", fake_check)
    monkeypatch.setattr("app.sarec.baselines.systems.pipeline.prepare_answer", fake_prepare)

    mapping = {
        "service_id": "svc-1",
        "confidence": 0.9,
        "requested_fields": ["requirements"],
        "method": "cached",
        "ambiguous": False,
        "alternatives": [],
        "matched_keywords": ["test permit"],
        "score": 3,
        "timings": {},
    }
    for system in ["keyword", "naive_rag", "sarec"]:
        result = _run(system, mapping=mapping)
        assert result["service"]["id"] == "svc-1"
        assert result["checking_summary"]["mapping"]["service"]["id"] == "svc-1"
    assert calls == []


def test_keyword_uses_stored_fields_only(fake_repo, fake_embedder, monkeypatch):
    monkeypatch.setenv("EVAL_MODE", "true")
    mapping = {
        "service_id": "svc-1",
        "confidence": 0.9,
        "requested_fields": ["requirements", "fees"],
        "method": "keyword",
        "ambiguous": False,
        "alternatives": [],
        "matched_keywords": ["test permit"],
        "score": 3,
        "timings": {},
    }
    result = _run("keyword", mapping=mapping)
    assert result["status"] == "sufficient"
    assert fake_repo.chunk_calls == []
    assert fake_embedder.calls == []


def test_naive_rag_single_query_embed_and_threshold(fake_repo, fake_embedder, monkeypatch):
    monkeypatch.setenv("EVAL_MODE", "true")
    monkeypatch.setenv("NAIVE_TAU", "0.5")
    monkeypatch.setenv("NAIVE_TOPK", "1")
    mapping = {
        "service_id": "svc-1",
        "confidence": 0.9,
        "requested_fields": ["requirements", "fees"],
        "method": "keyword",
        "ambiguous": False,
        "alternatives": [],
        "matched_keywords": ["test permit"],
        "score": 3,
        "timings": {},
    }
    result = _run("naive_rag", mapping=mapping)
    assert len(fake_embedder.calls) == 1
    assert len(fake_repo.chunk_calls) == 1
    assert fake_repo.chunk_calls[0]["top_k"] == 1
    assert result["status"] == "sufficient"


def test_naive_rag_fails_below_tau(fake_repo, monkeypatch):
    monkeypatch.setenv("EVAL_MODE", "true")
    monkeypatch.setenv("NAIVE_TAU", "0.95")
    fake_repo.chunks[0]["similarity"] = 0.5
    mapping = {
        "service_id": "svc-1",
        "confidence": 0.9,
        "requested_fields": ["requirements"],
        "method": "keyword",
        "ambiguous": False,
        "alternatives": [],
        "matched_keywords": ["test permit"],
        "score": 3,
        "timings": {},
    }
    result = _run("naive_rag", mapping=mapping)
    assert result["status"] == "insufficient"


def test_production_guard_refuses_baselines(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("EVAL_MODE", raising=False)
    from app.sarec.baselines import BaselineAccessError, run_system

    with pytest.raises(BaselineAccessError):
        asyncio.run(run_system("keyword", "test", "en"))


def test_eval_mode_allows_production(monkeypatch, fake_repo, fake_embedder):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EVAL_MODE", "true")
    mapping = {
        "service_id": "svc-1",
        "confidence": 0.9,
        "requested_fields": ["requirements", "fees"],
        "method": "keyword",
        "ambiguous": False,
        "alternatives": [],
        "matched_keywords": ["test permit"],
        "score": 3,
        "timings": {},
    }
    result = _run("keyword", mapping=mapping)
    assert result["status"] == "sufficient"
