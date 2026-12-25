import threading
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

from app.services.constants import Language

THREAD_TTL_SECONDS = 30 * 60
MAX_THREAD_TURNS = 10
GREETING_KEY = "conversation.greeting"


class ThreadFullError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


@dataclass
class ThreadTurn:
    turn_id: str
    job_id: str | None
    question: str
    standalone_question: str
    service_id: str | None = None
    service_title: str | None = None
    language: Language | str = "en"
    decision: str = "pending"
    created_at: datetime = field(default_factory=_now)

    def payload(self) -> dict:
        return {
            "turn_id": self.turn_id,
            "job_id": self.job_id,
            "question": self.question,
            "standalone_question": self.standalone_question,
            "service_id": self.service_id,
            "service_title": self.service_title,
            "language": self.language,
            "decision": self.decision,
            "created_at": _timestamp(self.created_at),
        }


@dataclass
class Thread:
    id: str
    ui_language: Language
    turns: list[ThreadTurn] = field(default_factory=list)
    created_at: datetime = field(default_factory=_now)
    updated_at: datetime = field(default_factory=_now)

    def payload(self) -> dict:
        return {
            "id": self.id,
            "ui_language": self.ui_language,
            "greeting_key": GREETING_KEY,
            "turns": [turn.payload() for turn in self.turns],
            "created_at": _timestamp(self.created_at),
        }


_threads: dict[str, Thread] = {}
_lock = threading.RLock()


def _snapshot(thread: Thread) -> Thread:
    return replace(thread, turns=[replace(turn) for turn in thread.turns])


def _is_expired(thread: Thread, now: datetime | None = None) -> bool:
    current = now or _now()
    return (current - thread.updated_at).total_seconds() > THREAD_TTL_SECONDS


def cleanup_expired() -> None:
    now = _now()
    with _lock:
        expired = [thread_id for thread_id, thread in _threads.items() if _is_expired(thread, now)]
        for thread_id in expired:
            del _threads[thread_id]


def create_thread(ui_language: Language) -> Thread:
    cleanup_expired()
    now = _now()
    thread = Thread(id=str(uuid.uuid4()), ui_language=ui_language, created_at=now, updated_at=now)
    with _lock:
        _threads[thread.id] = thread
        return _snapshot(thread)


def get_thread(thread_id: str) -> Thread | None:
    cleanup_expired()
    with _lock:
        thread = _threads.get(thread_id)
        return _snapshot(thread) if thread is not None else None


def add_turn(
    thread_id: str,
    *,
    question: str,
    standalone_question: str,
    job_id: str | None = None,
    language: Language | str = "en",
    service_title: str | None = None,
    decision: str = "pending",
) -> ThreadTurn | None:
    cleanup_expired()
    with _lock:
        thread = _threads.get(thread_id)
        if thread is None:
            return None
        if len(thread.turns) >= MAX_THREAD_TURNS:
            raise ThreadFullError("thread_full")
        turn = ThreadTurn(
            turn_id=str(uuid.uuid4()),
            job_id=job_id,
            question=question,
            standalone_question=standalone_question,
            service_title=service_title,
            language=language,
            decision=decision,
        )
        thread.turns.append(turn)
        thread.updated_at = _now()
        return replace(turn)


def complete_turn(
    thread_id: str,
    *,
    turn_id: str | None = None,
    job_id: str | None = None,
    service_id: str | None = None,
    service_title: str | None = None,
    decision: str | None = None,
) -> bool:
    with _lock:
        thread = _threads.get(thread_id)
        if thread is None:
            return False
        for turn in thread.turns:
            matches = (turn_id is not None and turn.turn_id == turn_id) or (
                job_id is not None and turn.job_id == job_id
            )
            if not matches:
                continue
            if service_id is not None:
                turn.service_id = service_id
            if service_title is not None:
                turn.service_title = service_title
            if decision is not None:
                turn.decision = decision
            thread.updated_at = _now()
            return True
        return False
