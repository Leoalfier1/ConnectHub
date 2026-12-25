import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.admin import repository_admin, security
from app.admin.indexing import router as indexing_router, runner
from app.admin.routers import auth as auth_router

api_app = FastAPI()
api_app.include_router(auth_router.router)
api_app.include_router(indexing_router.router)

PROFILE = {
    "user_id": "11111111-1111-1111-1111-111111111111",
    "full_name": "Ana Reyes",
    "role": "administrator",
    "is_active": True,
}
CSRF = {"X-Requested-With": "ConnectHub-Admin"}
DOC_ID = "22222222-2222-2222-2222-222222222222"
GET_PATH = f"/api/admin/documents/{DOC_ID}/index"
STREAM_PATH = f"/api/admin/sources/{DOC_ID}/index/stream"
NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def progress_state():
    runner._batch_stats.clear()
    runner._batch_counts.clear()
    yield
    runner._batch_stats.clear()
    runner._batch_counts.clear()


@pytest.fixture(autouse=True)
def admin_environment(monkeypatch):
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "d" * 48)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ADMIN_SESSION_HOURS", "8")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    security.reset_admin_security_state()
    monkeypatch.setattr(
        repository_admin,
        "authenticate_admin",
        lambda email, password: (
            {"id": PROFILE["user_id"], "email": email}
            if email == "ana@example.gov.ph" and password == "correct-password"
            else None
        ),
    )
    monkeypatch.setattr(repository_admin, "get_admin_profile", lambda user_id: dict(PROFILE))
    monkeypatch.setattr(repository_admin, "get_auth_user_email", lambda user_id: "ana@example.gov.ph")
    monkeypatch.setattr(repository_admin, "insert_audit_log", lambda entry: None)


@pytest.fixture
def client():
    return TestClient(api_app, base_url="http://testserver")


def login(client):
    response = client.post(
        "/api/admin/auth/login",
        json={"email": "ana@example.gov.ph", "password": "correct-password"},
        headers=CSRF,
    )
    assert response.status_code == 200


def run_row(status="running", phase="embedding", done=0, total=18):
    return {
        "id": "run-1",
        "document_id": DOC_ID,
        "status": status,
        "phase": phase,
        "total": total,
        "done": done,
        "chunk_count": None,
        "embedding_model": "stub",
        "embedding_dim": 8,
        "is_stub": True,
        "error_code": None,
        "started_at": (NOW - timedelta(seconds=5)).isoformat(),
        "finished_at": (NOW.isoformat() if status in {"completed", "failed", "cancelled"} else None),
    }


def state_from_run(run):
    body = runner.public_run(run, now=NOW)
    return {
        "document_id": DOC_ID,
        "title": "Business Permit Guide",
        "status": body["status"] if body else "idle",
        "can_start": False,
        "can_cancel": body["status"] == "running" if body else False,
        "document_status": "draft",
        "document_updated_at": "2026-11-18T09:00:00+00:00",
        "extraction_available": True,
        "passages_total": body["total"] if body else 0,
        "run": body,
        "is_stub": True,
        "max_passages": 400,
        "warnings": [],
    }


def install_states(monkeypatch, runs):
    calls = {"count": 0}

    def load_state(document_id):
        index = min(calls["count"], len(runs) - 1)
        calls["count"] += 1
        run = runs[index]
        document = {
            "id": DOC_ID,
            "title": "Business Permit Guide",
            "status": "draft",
            "updated_at": "2026-11-18T09:00:00+00:00",
        }
        return document, run, run["total"]

    monkeypatch.setattr(indexing_router, "_load_state", load_state)
    monkeypatch.setattr(
        indexing_router,
        "_state_response",
        lambda document, run, passages: state_from_run(run),
    )
    monkeypatch.setattr(indexing_router, "STREAM_POLL_SECONDS", 0.01)
    return calls


def parse_events(lines):
    events = []
    event = None
    data = None
    for line in lines:
        if line.startswith(":"):
            continue
        if line.startswith("event: "):
            event = line[len("event: "):]
        elif line.startswith("data: "):
            data = json.loads(line[len("data: "):])
        elif line == "" and event is not None:
            events.append((event, data))
            event = None
            data = None
    return events


class FakeRequest:
    def __init__(self, disconnect_after: int | None = None):
        self.checks = 0
        self.disconnect_after = disconnect_after

    async def is_disconnected(self) -> bool:
        self.checks += 1
        return self.disconnect_after is not None and self.checks > self.disconnect_after


def collect_events(request):
    chunks = []

    async def run():
        async for chunk in indexing_router._stream_events(DOC_ID, request):
            chunks.append(chunk)

    asyncio.run(run())
    return parse_events([line for chunk in chunks for line in chunk.splitlines()])


def first_progress(events):
    for event, data in events:
        if event == "progress":
            return data
    raise AssertionError("no progress event received")


def active_stream_count():
    return sum(len(tokens) for tokens in indexing_router._active_streams.values())


def test_get_status_is_uncached(client, monkeypatch):
    install_states(monkeypatch, [run_row()])
    login(client)
    response = client.get(GET_PATH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"


def test_public_run_reports_derived_progress_fields():
    run = run_row(done=8)
    runner._record_batch(run["id"], 4, 1.0, include_in_rate=False)
    runner._record_batch(run["id"], 4, 0.5, include_in_rate=True)

    first = runner.public_run(run, now=NOW)
    assert first["elapsed_seconds"] == 5.0
    assert first["passages_per_second"] == 8.0
    assert first["eta_seconds"] == 1.2
    assert first["phase_detail"] == "embedding"

    completed = run_row(status="completed", phase="completed", done=18)
    final = runner.public_run(completed, now=NOW)
    assert final["eta_seconds"] == 0.0
    assert final["percent"] == 100
    assert final["phase_detail"] is None


def test_first_stream_event_matches_get(client, monkeypatch):
    install_states(monkeypatch, [run_row()])
    login(client)
    expected = client.get(GET_PATH).json()
    events = collect_events(FakeRequest(disconnect_after=1))
    assert first_progress(events) == expected


def test_stream_response_headers(client, monkeypatch):
    install_states(monkeypatch, [run_row(status="completed", phase="completed", done=18)])
    login(client)
    response = client.get(STREAM_PATH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-accel-buffering"] == "no"
    assert response.headers["connection"] == "keep-alive"
    assert response.headers["content-type"].startswith("text/event-stream")


def test_stream_only_emits_on_change_and_ends_on_completion(monkeypatch):
    install_states(
        monkeypatch,
        [run_row(done=0), run_row(done=0), run_row(done=8), run_row(status="completed", phase="completed", done=18)],
    )
    events = collect_events(FakeRequest())
    progress = [data for event, data in events if event == "progress"]
    assert len(progress) == 3
    assert progress[0]["run"]["done"] == 0
    assert progress[1]["run"]["done"] == 8
    assert progress[2]["status"] == "completed"
    assert [event for event, _ in events][-1] == "end"


def test_stream_emits_elapsed_progress_without_done_change(monkeypatch):
    first = run_row(done=4)
    later = run_row(done=4)
    later["started_at"] = (NOW - timedelta(seconds=6)).isoformat()
    install_states(
        monkeypatch,
        [
            first,
            later,
            run_row(status="completed", phase="completed", done=18),
        ],
    )
    events = collect_events(FakeRequest())
    progress = [data for event, data in events if event == "progress"]
    assert [item["run"]["elapsed_seconds"] for item in progress] == [5.0, 6.0, 5.0]
    assert progress[1]["run"]["done"] == 4


def test_stream_stops_on_disconnect(monkeypatch):
    install_states(monkeypatch, [run_row(), run_row()])
    events = collect_events(FakeRequest(disconnect_after=1))
    assert [event for event, _ in events] == ["progress"]


def test_stream_requires_session(client, monkeypatch):
    install_states(monkeypatch, [run_row()])
    response = client.get(STREAM_PATH)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


def test_stream_limit_per_admin(client, monkeypatch):
    install_states(monkeypatch, [run_row()])
    login(client)
    key = PROFILE["user_id"]
    try:
        with indexing_router._stream_lock:
            indexing_router._active_streams[key].update({"a", "b", "c"})
        blocked = client.get(STREAM_PATH)
        assert blocked.status_code == 429
        assert blocked.json()["detail"]["code"] == "too_many_streams"
    finally:
        with indexing_router._stream_lock:
            indexing_router._active_streams.pop(key, None)


def test_reindex_review_starts_run_without_changing_status(client, monkeypatch):
    calls = []

    def fake_start(document_id, admin):
        calls.append((document_id, dict(admin)))
        return run_row()

    monkeypatch.setattr(runner, "start_review_index", fake_start)
    monkeypatch.setattr(
        indexing_router,
        "_load_state",
        lambda document_id: (
            {
                "id": document_id,
                "title": "Review guide",
                "status": "pending",
                "updated_at": "2026-11-28T06:42:00+00:00",
            },
            None,
            18,
        ),
    )
    monkeypatch.setattr(
        indexing_router,
        "_state_response",
        lambda document, run, passages: {
            "document_status": document["status"],
            "can_reindex": False,
            "run": runner.public_run(run),
        },
    )

    login(client)
    response = client.post(f"/api/admin/review/{DOC_ID}/reindex", headers=CSRF)

    assert response.status_code == 200
    assert calls[0][0] == DOC_ID
    assert response.json()["document_status"] == "pending"

def test_chunks_endpoint_returns_provenance(client, monkeypatch):
    document = {
        "id": DOC_ID,
        "title": "Business Permit Guide",
        "status": "draft",
        "updated_at": "2026-11-18T09:00:00+00:00",
    }
    chunks = [
        {
            "id": "chunk-1",
            "position": 0,
            "section": "Requirements",
            "page_number": 1,
            "content": "Valid ID is required.",
            "char_count": 20,
            "char_start": 0,
            "char_end": 20,
            "token_count": 4,
            "chunker_version": "labelled-fact-v6",
            "extraction_revision": 3,
            "field_keys": ["requirements"],
            "block_ids": ["b1"],
            "quality": {"kind": "fact", "labelled_fact": True},
            "metadata": {"page_start": 1, "page_end": 1},
            "embedding": [0.1, 0.2],
        }
    ]
    monkeypatch.setattr(repository_admin, "get_source_document", lambda document_id: dict(document))
    monkeypatch.setattr(repository_admin, "get_document_chunks", lambda document_id: list(chunks))
    login(client)

    for path in (
        f"/api/admin/documents/{DOC_ID}/chunks",
        f"/api/admin/sources/{DOC_ID}/chunks",
        f"/api/admin/review/{DOC_ID}/chunks",
    ):
        response = client.get(path)
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["items"][0]["field_keys"] == ["requirements"]
        assert body["items"][0]["kind"] == "fact"
        assert body["items"][0]["char_start"] == 0
        assert body["items"][0]["has_embedding"] is True

    search = client.get(f"/api/admin/documents/{DOC_ID}/chunks?q=valid")
    assert search.status_code == 200
    assert search.json()["total"] == 1
    miss = client.get(f"/api/admin/documents/{DOC_ID}/chunks?q=missing")
    assert miss.json()["total"] == 0
