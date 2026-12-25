import logging
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.routers import ask as ask_router
from app.services import jobs, rate_limit, threads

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
        lambda question, detected_language, response_ms, decision, reason_code=None, service_id=None, **kwargs: logs.append(
            {
                "question": question,
                "detected_language": detected_language,
                "response_ms": response_ms,
                "decision": decision,
                "reason_code": reason_code,
                "service_id": service_id,
                "trace": kwargs.get("trace"),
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
    assert logs[0]["trace"]["answered_with_context"] is False
    assert logs[0]["trace"]["decision_counts"]["unsupported"] == 1
    assert "question" not in logs[0]["trace"]
    assert runs == []
    assert jobs._jobs == {}


def test_openapi_documents_supported_and_unsupported_responses():
    schema = client.get("/openapi.json").json()
    responses = schema["paths"]["/api/ask"]["post"]["responses"]
    assert "200" in responses
    assert "202" in responses


def reset_ask_state():
    jobs._jobs.clear()
    jobs._idempotency.clear()
    threads._threads.clear()
    rate_limit._requests.clear()


def test_followup_thread_contract_and_unsupported_turn(monkeypatch):
    reset_ask_state()
    rewrite_calls = []

    def fake_rewrite(question, last_turns, language):
        rewrite_calls.append((question, [turn.question for turn in last_turns], language))
        return f"Sanitary Permit: {question}"

    monkeypatch.setattr(ask_router.followup, "rewrite", fake_rewrite)
    monkeypatch.setattr(
        ask_router,
        "get_service_keywords_cached",
        lambda: ["sanitary permit", "permit", "sanitary"],
    )
    monkeypatch.setattr(ask_router, "run_job", lambda job_id: None)

    first = client.post(
        "/api/ask",
        json={
            "question": "What are the requirements for a sanitary permit?",
            "ui_language": "en",
        },
    )
    assert first.status_code == 202
    first_payload = first.json()
    assert first_payload["turn_number"] == 1
    thread_id = first_payload["thread_id"]
    first_job = jobs._jobs[first_payload["job_id"]]
    assert first_job.thread_id == thread_id
    assert first_job.standalone_question == "What are the requirements for a sanitary permit?"
    assert first_job.focus_field == "requirements"
    assert first_job.is_followup is False

    second = client.post(
        "/api/ask",
        json={
            "question": "and how much is it?",
            "ui_language": "en",
            "thread_id": thread_id,
        },
    )
    assert second.status_code == 202
    second_payload = second.json()
    assert second_payload["thread_id"] == thread_id
    assert second_payload["turn_number"] == 2
    assert rewrite_calls == [
        ("and how much is it?", ["What are the requirements for a sanitary permit?"], "en")
    ]
    second_job = jobs._jobs[second_payload["job_id"]]
    assert second_job.standalone_question == "Sanitary Permit: and how much is it?"
    assert second_job.is_followup is True
    assert second_job.focus_field == "fees"

    third = client.post(
        "/api/ask",
        json={
            "question": "tell me a joke",
            "ui_language": "en",
            "thread_id": thread_id,
        },
    )
    assert third.status_code == 200
    assert third.json()["status"] == "unsupported"
    assert third.json()["reason_code"] == "off_topic"
    assert third.json()["thread_id"] == thread_id
    assert third.json()["turn_number"] == 3

    stored = client.get(f"/api/threads/{thread_id}").json()
    assert len(stored["turns"]) == 3
    assert stored["turns"][0]["question"] == "What are the requirements for a sanitary permit?"
    assert stored["turns"][1]["standalone_question"] == "Sanitary Permit: and how much is it?"
    assert stored["turns"][2]["decision"] == "unsupported"
    assert stored["turns"][2]["job_id"] is None
    assert len(rewrite_calls) == 1


def test_unknown_and_expired_threads_return_404(monkeypatch):
    reset_ask_state()
    monkeypatch.setattr(ask_router, "get_service_keywords_cached", lambda: [])
    monkeypatch.setattr(ask_router, "run_job", lambda job_id: None)

    unknown = client.post(
        "/api/ask",
        json={"question": "How much is it?", "ui_language": "en", "thread_id": "missing"},
    )
    assert unknown.status_code == 404

    thread = threads.create_thread("en")
    from datetime import datetime, timedelta, timezone

    threads._threads[thread.id].updated_at = datetime.now(timezone.utc) - timedelta(minutes=31)
    expired = client.post(
        "/api/ask",
        json={"question": "How much is it?", "ui_language": "en", "thread_id": thread.id},
    )
    assert expired.status_code == 404


def test_thread_turn_limit_returns_409(monkeypatch):
    reset_ask_state()
    monkeypatch.setattr(ask_router, "get_service_keywords_cached", lambda: ["permit"])
    monkeypatch.setattr(ask_router, "run_job", lambda job_id: None)
    thread = threads.create_thread("en")
    for _ in range(threads.MAX_THREAD_TURNS):
        threads.add_turn(
            thread.id,
            question="question",
            standalone_question="question",
            language="en",
        )

    response = client.post(
        "/api/ask",
        json={
            "question": "What are the requirements for a permit?",
            "ui_language": "en",
            "thread_id": thread.id,
        },
    )
    assert response.status_code == 409


def test_detector_exception_falls_back_and_keeps_cors_header(monkeypatch, caplog):
    reset_ask_state()
    monkeypatch.setattr(
        ask_router,
        "get_service_keywords_cached",
        lambda: ["sanitary permit", "permit", "sanitary"],
    )
    monkeypatch.setattr(ask_router, "run_job", lambda job_id: None)
    thread = threads.create_thread("en")
    threads.add_turn(
        thread.id,
        question="What are the requirements for a sanitary permit?",
        standalone_question="What are the requirements for a sanitary permit?",
        language="ceb",
    )

    def boom(*args, **kwargs):
        raise RuntimeError("detector blew up")

    monkeypatch.setattr(ask_router, "detect_followup_language", boom)
    question = "where and tag pila?"
    with caplog.at_level(logging.WARNING, logger="app.routers.ask"):
        response = client.post(
            "/api/ask",
            json={
                "question": question,
                "ui_language": "en",
                "thread_id": thread.id,
            },
            headers={"Origin": "http://localhost:5173"},
        )

    assert response.status_code == 202
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    payload = response.json()
    assert payload["thread_id"] == thread.id
    stored = client.get(f"/api/threads/{thread.id}").json()
    assert stored["turns"][-1]["language"] == "ceb"
    assert "RuntimeError" in caplog.text
    assert question not in caplog.text


def test_unhandled_exception_returns_clean_json_500_with_cors(monkeypatch):
    reset_ask_state()

    def boom():
        raise RuntimeError("server secret")

    monkeypatch.setattr(ask_router, "get_service_keywords_cached", boom)
    strict_client = TestClient(app, raise_server_exceptions=False)
    response = strict_client.post(
        "/api/ask",
        json={"question": "How much is the permit?", "ui_language": "en"},
        headers={"Origin": "http://127.0.0.1:5173"},
    )

    assert response.status_code == 500
    assert response.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"
    body = response.text
    payload = response.json()
    assert payload == {
        "detail": {
            "code": "internal_error",
            "message": "Something went wrong on our side. Please try again.",
        }
    }
    assert "Traceback" not in body
    assert "server secret" not in body
