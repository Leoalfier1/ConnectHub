from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.routers import voice_events as voice_events_router
from app.services import rate_limit, voice_events as voice_events_service

client = TestClient(app)

VALID_EVENT = {
    "event_type": "started",
    "language": "ceb",
    "duration_ms": 1200,
}


def test_voice_event_records_metadata_without_transcript(monkeypatch):
    recorded = []
    monkeypatch.setattr(voice_events_router, "log_voice_event", lambda **kwargs: recorded.append(kwargs))
    rate_limit._requests.clear()

    response = client.post("/api/voice-events", json=VALID_EVENT)

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"
    assert recorded == [
        {
            "event_type": "started",
            "language": "ceb",
            "error_code": None,
            "duration_ms": 1200,
            "answer_request_id": None,
        }
    ]
    assert "transcript" not in response.json()
    assert "question" not in response.json()


def test_voice_event_rejects_invalid_event_language_and_duration(monkeypatch):
    monkeypatch.setattr(voice_events_router, "log_voice_event", lambda **kwargs: None)
    rate_limit._requests.clear()

    assert client.post("/api/voice-events", json={**VALID_EVENT, "event_type": "heard"}).status_code == 422
    assert client.post("/api/voice-events", json={**VALID_EVENT, "language": "bisaya"}).status_code == 422
    assert client.post("/api/voice-events", json={**VALID_EVENT, "duration_ms": -1}).status_code == 422
    assert client.post("/api/voice-events", json={**VALID_EVENT, "duration_ms": 120_001}).status_code == 422


def test_voice_event_accepts_optional_error_and_request_id(monkeypatch):
    recorded = []
    monkeypatch.setattr(voice_events_router, "log_voice_event", lambda **kwargs: recorded.append(kwargs))
    rate_limit._requests.clear()

    response = client.post(
        "/api/voice-events",
        json={
            "event_type": "error",
            "language": "fil",
            "error_code": "no-speech",
            "answer_request_id": "33333333-3333-4333-8333-333333333333",
        },
    )

    assert response.status_code == 200
    assert recorded[0]["error_code"] == "no-speech"
    assert str(recorded[0]["answer_request_id"]) == "33333333-3333-4333-8333-333333333333"


def test_voice_event_log_failure_is_swallowed(monkeypatch):
    def broken_table(name):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(voice_events_service, "supabase", SimpleNamespace(table=broken_table))

    voice_events_service.log_voice_event(event_type="started", language="en")


def test_voice_event_rate_limit_is_separate(monkeypatch):
    monkeypatch.setattr(voice_events_router, "log_voice_event", lambda **kwargs: None)
    rate_limit._requests.clear()

    for _ in range(60):
        assert client.post("/api/voice-events", json=VALID_EVENT).status_code == 200
    assert client.post("/api/voice-events", json=VALID_EVENT).status_code == 429
    assert client.get("/api/ping").status_code == 200


def test_voice_event_openapi_schema_has_no_transcript_field():
    schema = client.get("/openapi.json").json()
    properties = schema["components"]["schemas"]["VoiceEventRequest"]["properties"]

    assert set(properties) == {
        "event_type",
        "language",
        "error_code",
        "duration_ms",
        "answer_request_id",
    }
