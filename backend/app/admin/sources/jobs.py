import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError

from app.admin import repository_admin
from app.admin.sources.config import app_now
from app.admin.sources.extract import extract_source, timeout_for
from app.admin.sources.schemas import SourceProblem

# Two separate pools. A runner thread waits for its extraction task, so if both
# shared one pool, enough concurrent jobs would occupy every thread with runners
# and the extraction tasks could never start (extraction_timeout).
_RUNNER = ThreadPoolExecutor(max_workers=8, thread_name_prefix="connecthub-extract-run")
_WORKER = ThreadPoolExecutor(max_workers=2, thread_name_prefix="connecthub-extract")
_SEMAPHORE = threading.Semaphore(2)  # matches _WORKER size
_JOBS: dict[str, "ExtractionJob"] = {}
_LOCK = threading.Lock()
HEARTBEAT_SECONDS = 30
_monotonic = time.monotonic


class ExtractionJob:
    def __init__(
        self,
        document_id: str,
        data: bytes,
        detection: dict,
        filename: str,
        pages: list[bytes] | None,
    ) -> None:
        self.document_id = document_id
        self.data = data
        self.detection = detection
        self.filename = filename
        self.pages = pages
        self.cancel_event = threading.Event()
        self.done = 0
        self.total = int(detection.get("page_count") or len(pages or []) or 1)
        self.phase = "queued"
        self.heartbeat = _monotonic()
        self.error_code: str | None = None
        self.future: Future | None = None

    def progress(self, done: int, total: int | None = None) -> None:
        self.done = max(0, int(done))
        if total is not None:
            self.total = max(1, int(total))
        self.heartbeat = _monotonic()
        try:
            repository_admin.update_source_extraction(
                self.document_id, {"extracted_at": app_now()}
            )
        except Exception:
            pass


def _heartbeat_loop(job: ExtractionJob, stop: threading.Event) -> None:
    # stop.wait() returns early when the job finishes, so the thread exits at once.
    while not stop.wait(HEARTBEAT_SECONDS):
        job.progress(job.done, job.total)


def _job_timeout(job: ExtractionJob) -> float:
    base = timeout_for(str(job.detection.get("format") or ""))
    # Multi-page scans get extra time per additional page.
    return base + 10 * max(0, job.total - 1)


def _run(job: ExtractionJob) -> None:
    with _SEMAPHORE:
        if job.cancel_event.is_set():
            _fail(job, "cancelled", "Extraction was cancelled.")
            return
        job.phase = "processing"
        job.progress(0, job.total)
        stop = threading.Event()
        threading.Thread(target=_heartbeat_loop, args=(job, stop), daemon=True).start()
        task: Future | None = None
        try:
            task = _WORKER.submit(
                extract_source,
                job.data,
                job.detection,
                job.filename,
                job.pages,
            )
            result = task.result(timeout=_job_timeout(job))
            if job.cancel_event.is_set():
                _fail(job, "cancelled", "Extraction was cancelled.")
                return
            fields = {
                "method": result.get("method"),
                "page_count": int(result.get("page_count") or 1),
                "char_count": int(result.get("char_count") or 0),
                "blocks": result.get("blocks") or [],
                "warnings": result.get("warnings") or [],
                "truncated": bool(result.get("truncated")),
                "ocr_used": bool(result.get("ocr_used")),
                "ocr_confidence": result.get("ocr_confidence"),
                "ocr_engine": result.get("ocr_engine"),
                "low_confidence_pages": result.get("low_confidence_pages") or [],
                "status": result.get("status") or "done",
                "error_code": None,
                "extractor_version": result.get("extractor_version"),
                "quality": result.get("quality") or {},
                "quality_score": result.get("quality_score"),
                "issues": result.get("issues") or [],
                "confirmed_by": None,
                "confirmed_at": None,
                "edited": False,
                "revision": 1,
                "extracted_at": app_now(),
            }
            repository_admin.update_source_extraction(job.document_id, fields)
            job.done = job.total
            job.phase = "done"
            job.heartbeat = _monotonic()
        except (TimeoutError, FuturesTimeoutError):
            if task is not None:
                task.cancel()
            _fail(
                job,
                "extraction_timeout",
                "Reading this file took too long. Try a smaller file or fewer pages.",
            )
        except SourceProblem as problem:
            _fail(job, problem.code, problem.message)
        except Exception:
            _fail(job, "extraction_failed", "The file could not be read. Try another file.")
        finally:
            stop.set()


def _fail(job: ExtractionJob, code: str, message: str) -> None:
    job.error_code = code
    job.phase = "failed"
    job.heartbeat = _monotonic()
    try:
        repository_admin.update_source_extraction(
            job.document_id,
            {
                "status": "failed",
                "error_code": code,
                "warnings": [{"code": code, "message": message}],
                "extracted_at": app_now(),
            },
        )
    except Exception:
        pass


def start(
    document_id: str,
    data: bytes,
    detection: dict,
    filename: str,
    pages: list[bytes] | None = None,
) -> ExtractionJob:
    job = ExtractionJob(document_id, data, detection, filename, pages)
    with _LOCK:
        previous = _JOBS.get(document_id)
        if previous is not None:
            previous.cancel_event.set()
        _JOBS[document_id] = job
    job.future = _RUNNER.submit(_run, job)
    return job


def get(document_id: str) -> ExtractionJob | None:
    with _LOCK:
        return _JOBS.get(document_id)


def wait(job: ExtractionJob, seconds: float) -> bool:
    if job.future is None:
        return True
    try:
        job.future.result(timeout=seconds)
        return True
    except Exception:
        return False


def cancel(document_id: str) -> None:
    with _LOCK:
        job = _JOBS.pop(document_id, None)
    if job is not None:
        job.cancel_event.set()
        if job.future is not None and not job.future.done():
            job.future.cancel()


def status(document_id: str, extraction: dict) -> dict:
    job = get(document_id)
    stored = str(extraction.get("status") or "done")
    needs_confirmation = stored == "needs_confirmation" and not extraction.get("confirmed_at")
    effective = "done" if stored in {"done", "needs_confirmation"} else stored
    result = {
        "status": effective,
        "phase": "done" if effective == "done" else "queued",
        "done": 0,
        "total": int(extraction.get("page_count") or 1),
        "error_code": extraction.get("error_code"),
        "message_code": (
            "extraction_needs_confirmation"
            if needs_confirmation
            else "extraction_done" if effective == "done" else "extraction_failed"
        ),
        "needs_confirmation": needs_confirmation,
    }
    if job is not None:
        result.update(
            {
                "status": job.phase if job.phase in {"processing", "done", "failed"} else "processing",
                "phase": job.phase,
                "done": job.done,
                "total": job.total,
                "error_code": job.error_code or extraction.get("error_code"),
            }
        )
        result["message_code"] = (
            "extraction_needs_confirmation"
            if needs_confirmation and job.phase == "done"
            else "extraction_done" if result["status"] == "done" else result["error_code"] or "extraction_processing"
        )
    elif stored == "processing":
        result["message_code"] = "extraction_interrupted"
    if result["status"] == "failed":
        result["message_code"] = result["error_code"] or "extraction_failed"
    return result