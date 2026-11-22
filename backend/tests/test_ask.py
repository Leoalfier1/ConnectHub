import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.routers import ask as ask_router
from app.services import jobs, rate_limit

client = TestClient(app)


def test_empty_and_invalid_questions_return_structured_422():
    cases = [
        ("   ", "empty_question"),
        ("?!?", "empty_question"),
        ("12345", "empty_question"),
        ("a" * 501, "question_too_long"),
    ]

    for question, code in cases:
        response = client.post(
            "/api/ask",
            json={"question": question, "ui_language": "en"},
        )
        assert response.status_code == 422, question
        assert response.json()["detail"]["code"] == code, question
        assert response.json()["detail"]["message"]


def test_private_question_still_returns_400():
    response = client.post(
        "/api/ask",
        json={"question": "My email is test@example.com", "ui_language": "en"},
    )
    assert response.status_code == 400
    assert isinstance(response.json()["detail"], str)


def test_unsupported_idempotency_logs_once_without_question(monkeypatch):
    jobs._jobs.clear()
    jobs._idempotency.clear()
    rate_limit._requests.clear()
    logs = []
    runs = []

    monkeypatch.setattr(ask_router, "get_service_keywords_cached", lambda: [])
    monkeypatch.setattr(
        ask_router,
        "log_query",
        lambda question, detected_language, response_ms, decision, reason_code=None, service_id=None: logs.append(
            {
                "question": question,
                "detected_language": detected_language,
                "response_ms": response_ms,
                "decision": decision,
                "reason_code": reason_code,
                "service_id": service_id,
            }
        ),
    )
    monkeypatch.setattr(
        ask_router,
        "run_job",
        lambda job_id: runs.append(job_id),
    )

    request_id = str(uuid.uuid4())
    payload = {
        "question": "I have a fever, what medicine should I take?",
        "ui_language": "en",
        "client_request_id": request_id,
    }
    first = client.post("/api/ask", json=payload)
    second = client.post("/api/ask", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["status"] == "unsupported"
    assert first.json()["reason_code"] == "medical"
    assert first.json()["detected_language"] == "en"
    assert first.json()["suggested_question_key"] == "business_permit_requirements"
    assert len(logs) == 1
    assert logs[0]["question"] is None
    assert logs[0]["decision"] == "unsupported"
    assert logs[0]["reason_code"] == "medical"
    assert runs == []
    assert jobs._jobs == {}


def test_openapi_documents_supported_and_unsupported_responses():
    schema = client.get("/openapi.json").json()
    responses = schema["paths"]["/api/ask"]["post"]["responses"]
    assert "200" in responses
    assert "202" in responses
