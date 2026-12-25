from datetime import datetime, timedelta, timezone

import pytest

from app.services import threads


def clear_threads():
    threads._threads.clear()


def add_turn(thread_id: str, job_id: str | None = None):
    return threads.add_turn(
        thread_id,
        question="question",
        standalone_question="question",
        job_id=job_id,
        language="en",
    )


def test_create_add_and_get_thread():
    clear_threads()
    thread = threads.create_thread("en")
    turn = add_turn(thread.id, "job-1")

    stored = threads.get_thread(thread.id)
    assert stored is not None
    assert stored.ui_language == "en"
    assert len(stored.turns) == 1
    assert stored.turns[0].turn_id == turn.turn_id
    assert stored.turns[0].job_id == "job-1"
    assert stored.turns[0].decision == "pending"


def test_thread_expires_after_thirty_minutes():
    clear_threads()
    thread = threads.create_thread("en")
    threads._threads[thread.id].updated_at = datetime.now(timezone.utc) - timedelta(minutes=31)

    assert threads.get_thread(thread.id) is None
    assert thread.id not in threads._threads


def test_thread_cannot_exceed_ten_turns():
    clear_threads()
    thread = threads.create_thread("en")
    for _ in range(threads.MAX_THREAD_TURNS):
        assert add_turn(thread.id) is not None

    with pytest.raises(threads.ThreadFullError):
        threads.add_turn(
            thread.id,
            question="question",
            standalone_question="question",
            language="en",
        )


def test_complete_turn_by_job_id():
    clear_threads()
    thread = threads.create_thread("en")
    turn = add_turn(thread.id, "job-1")

    assert threads.complete_turn(
        thread.id,
        job_id="job-1",
        service_id="service-1",
        service_title="Sanitary Permit",
        decision="sufficient",
    )
    stored = threads.get_thread(thread.id)
    assert stored is not None
    completed = stored.turns[0]
    assert completed.turn_id == turn.turn_id
    assert completed.service_id == "service-1"
    assert completed.service_title == "Sanitary Permit"
    assert completed.decision == "sufficient"
