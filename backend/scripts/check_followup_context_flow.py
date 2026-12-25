import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SAREC_WARMUP", "false")
os.environ.setdefault("EMBEDDING_BACKEND", "stub")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from fastapi.testclient import TestClient

from app.main import app
from app.routers import ask as ask_router
from app.services import jobs, language, rate_limit, threads

TURNS = [
    "what are the requirements for a sanitary permit?",
    "where and tag pila?",
    "pila?",
    "asa ko moadto?",
    "how long?",
    "and?",
    "?!",
]


class FakeModel:
    def predict(self, text, k=3):
        lowered = text.casefold()
        if any(word in lowered for word in ("pila", "asa", "moadto", "tag")):
            return ["__label__ceb"], [0.72]
        return ["__label__en"], [0.72]


def main() -> int:
    jobs._jobs.clear()
    jobs._idempotency.clear()
    rate_limit._requests.clear()
    threads._threads.clear()

    language.get_model = lambda: FakeModel()
    ask_router.get_service_keywords_cached = lambda: [
        "sanitary permit",
        "sanitary",
        "permit",
    ]
    ask_router.run_job = lambda job_id: None

    client = TestClient(app)
    thread_id = None
    previous_language = None
    failed = False

    for question in TURNS:
        detected_language = ask_router._detect_question_language(
            question, "en", previous_language
        )
        previous_language = detected_language
        payload = {"question": question, "ui_language": "en"}
        if thread_id:
            payload["thread_id"] = thread_id
        response = client.post("/api/ask", json=payload)
        if response.status_code >= 500:
            failed = True
        if response.status_code in (200, 202):
            thread_id = response.json().get("thread_id") or thread_id
        decision = {
            200: "unsupported",
            202: "accepted",
            422: "validation_rejected",
        }.get(response.status_code, f"http_{response.status_code}")
        print(f"question: {question}")
        print(f"detected_language: {detected_language}")
        print(f"decision: {decision}")
        print(f"http_status: {response.status_code}")
        print("-" * 72)

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
