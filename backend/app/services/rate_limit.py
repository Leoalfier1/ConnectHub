import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

WINDOW_SECONDS = 60
MAX_REQUESTS = 20
MAX_PING_REQUESTS = 60
MAX_VOICE_EVENT_REQUESTS = 60

_lock = threading.Lock()
_requests: defaultdict[tuple[str, str], deque[float]] = defaultdict(deque)


def _enforce(request: Request, bucket_name: str, max_requests: int, detail: str) -> None:
    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    key = (bucket_name, client)

    with _lock:
        bucket = _requests[key]
        while bucket and now - bucket[0] >= WINDOW_SECONDS:
            bucket.popleft()

        if len(bucket) >= max_requests:
            retry_after = max(1, int(WINDOW_SECONDS - (now - bucket[0])))
            raise HTTPException(
                status_code=429,
                detail=detail,
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)


def enforce_rate_limit(request: Request) -> None:
    _enforce(request, "ask", MAX_REQUESTS, "Too many questions. Please try again shortly.")


def enforce_ping_rate_limit(request: Request) -> None:
    _enforce(request, "ping", MAX_PING_REQUESTS, "Too many connection checks. Please try again shortly.")


def enforce_voice_event_rate_limit(request: Request) -> None:
    _enforce(request, "voice_events", MAX_VOICE_EVENT_REQUESTS, "Too many voice events. Please try again shortly.")
