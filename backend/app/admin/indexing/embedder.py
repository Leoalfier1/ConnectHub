import ctypes
import hashlib
import logging
import math
import os
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout

from app.admin.indexing.config import (
    embedding_backend,
    embedding_batch_size,
    embedding_device,
    embedding_dim,
    embedding_model,
)

logger = logging.getLogger(__name__)

# One worker so only one encode/model-load runs at a time (protects RAM on CPU).
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="connecthub-embedding")
_singleton = None
_singleton_lock = threading.Lock()
_model_lock = threading.Lock()
_model_load_count = 0
_model_load_events: list[float] = []
_model_load_ms = 0.0

# bge-m3 defaults to 8192 tokens, which is slow and memory-hungry. Passages are
# at most ~1400 characters (about 350 tokens), so 512 is plenty.
# Override with EMBEDDING_MAX_SEQ_LENGTH in .env if needed.
DEFAULT_MAX_SEQ_LENGTH = 512


def embedding_max_seq_length() -> int:
    raw = os.environ.get("EMBEDDING_MAX_SEQ_LENGTH", "").strip()
    try:
        value = int(raw) if raw else DEFAULT_MAX_SEQ_LENGTH
    except ValueError:
        logger.warning(
            "Invalid EMBEDDING_MAX_SEQ_LENGTH=%r, using %d", raw, DEFAULT_MAX_SEQ_LENGTH
        )
        value = DEFAULT_MAX_SEQ_LENGTH
    return max(32, value)


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


class EmbeddingProblem(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _stub_allowed() -> bool:
    app_env = os.environ.get("APP_ENV", "production").strip().lower()
    if app_env in {"development", "test", "testing"}:
        return True
    return "pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST"))


def peak_process_memory_mib() -> float | None:
    if sys.platform == "win32":
        try:
            get_process = ctypes.windll.kernel32.GetCurrentProcess
            get_process.restype = ctypes.c_void_p
            get_memory_info = ctypes.windll.psapi.GetProcessMemoryInfo
            get_memory_info.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
                ctypes.c_ulong,
            ]
            get_memory_info.restype = ctypes.c_int
            counters = _PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            if get_memory_info(get_process(), ctypes.byref(counters), counters.cb):
                return counters.PeakWorkingSetSize / (1024 * 1024)
        except Exception:
            return None
    try:
        import resource

        value = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return value / (1024 * 1024) if sys.platform == "darwin" else value / 1024
    except Exception:
        return None


def model_load_count() -> int:
    with _model_lock:
        return _model_load_count


def reset_model_load_events() -> None:
    global _model_load_events, _model_load_ms
    with _model_lock:
        _model_load_events = []
        _model_load_ms = 0.0


def model_load_events() -> list[float]:
    with _model_lock:
        return list(_model_load_events)


def last_model_load_ms() -> float:
    with _model_lock:
        return _model_load_ms


def get_embedding_executor() -> ThreadPoolExecutor:
    return _EXECUTOR


def reset_embedder_singleton() -> None:
    global _singleton, _model_load_count, _model_load_events, _model_load_ms
    with _singleton_lock:
        _singleton = None
    with _model_lock:
        _model_load_count = 0
        _model_load_events = []
        _model_load_ms = 0.0


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm <= 0:
        return vector
    return [value / norm for value in vector]


def _resolve_device(requested: str) -> str:
    """Return a device that can actually be used on this machine.

    If a GPU device (cuda / cuda:0 / ...) is requested but this PyTorch build
    has no CUDA support or no GPU is present, fall back to CPU.
    """
    device = (requested or "cpu").strip().lower() or "cpu"
    if not device.startswith("cuda"):
        return device
    try:
        import torch

        if torch.cuda.is_available():
            return device
        logger.warning(
            "EMBEDDING_DEVICE=%s but CUDA is not available in this PyTorch build; "
            "falling back to cpu. Set EMBEDDING_DEVICE=cpu in .env to silence this.",
            requested,
        )
    except Exception:
        logger.warning(
            "EMBEDDING_DEVICE=%s but PyTorch could not be checked for CUDA; "
            "falling back to cpu.",
            requested,
            exc_info=True,
        )
    return "cpu"


class StubEmbedder:
    name = "stub"
    is_stub = True

    def __init__(self, dim: int | None = None) -> None:
        self.dim = dim or embedding_dim()

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            seed = hashlib.sha256(text.encode("utf-8")).digest()
            values: list[float] = []
            counter = 0
            while len(values) < self.dim:
                digest = hashlib.sha256(seed + struct.pack(">I", counter)).digest()
                for offset in range(0, len(digest), 4):
                    if len(values) >= self.dim:
                        break
                    number = int.from_bytes(digest[offset:offset + 4], "big")
                    values.append((number / 0xFFFFFFFF) * 2.0 - 1.0)
                counter += 1
            vectors.append(_normalize(values))
        return vectors


class SentenceTransformerEmbedder:
    is_stub = False

    def __init__(self) -> None:
        self.name = embedding_model()
        self.dim = embedding_dim()
        self.batch_size = embedding_batch_size()
        self.device = embedding_device()
        self.max_seq_length = embedding_max_seq_length()
        self._model = None

    def _load(self):
        global _model_load_count, _model_load_events, _model_load_ms
        if self._model is not None:
            return self._model

        with _model_lock:
            if self._model is not None:
                return self._model

            started = time.perf_counter()
            started_monotonic = time.monotonic()

            try:
                from sentence_transformers import SentenceTransformer
            except Exception as exc:
                logger.exception(
                    "Could not import sentence_transformers. "
                    "Install it with: pip install sentence-transformers"
                )
                raise EmbeddingProblem(
                    "embedding_unavailable",
                    "The embedding model is not available on this server.",
                ) from exc

            # Fall back to CPU when a GPU is requested but not usable.
            self.device = _resolve_device(self.device)

            logger.info(
                "Loading embedding model %s on %s (first load can take a while "
                "and may download the model)",
                self.name,
                self.device,
            )
            try:
                model = SentenceTransformer(self.name, device=self.device)
            except Exception as exc:
                if self.device != "cpu":
                    # e.g. GPU out of memory: retry once on CPU before giving up.
                    logger.warning(
                        "Loading %s on %s failed (%s); retrying on cpu",
                        self.name,
                        self.device,
                        exc,
                    )
                    self.device = "cpu"
                    try:
                        model = SentenceTransformer(self.name, device="cpu")
                    except Exception as cpu_exc:
                        logger.exception(
                            "Could not load embedding model %s on cpu", self.name
                        )
                        raise EmbeddingProblem(
                            "embedding_unavailable",
                            "The embedding model could not be loaded.",
                        ) from cpu_exc
                else:
                    logger.exception(
                        "Could not load embedding model %s on device %s",
                        self.name,
                        self.device,
                    )
                    raise EmbeddingProblem(
                        "embedding_unavailable",
                        "The embedding model could not be loaded.",
                    ) from exc

            # Cap the sequence length: much faster and uses far less memory.
            try:
                model.max_seq_length = self.max_seq_length
            except Exception:
                logger.warning(
                    "Could not set max_seq_length=%d on %s",
                    self.max_seq_length,
                    self.name,
                    exc_info=True,
                )

            self._model = model
            _model_load_count += 1
            _model_load_events.append(started_monotonic)
            _model_load_ms = (time.perf_counter() - started) * 1000
            memory = peak_process_memory_mib()
            suffix = f", process peak memory {memory:.1f} MiB" if memory is not None else ""
            logger.info(
                "Embedding model %s loaded in %.2fs (device=%s, max_seq_length=%d)%s",
                self.name,
                time.perf_counter() - started,
                self.device,
                self.max_seq_length,
                suffix,
            )
        return self._model

    def encode(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        try:
            encoded = model.encode(
                texts,
                batch_size=self.batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        except Exception as exc:
            logger.exception(
                "Embedding failed (model=%s, device=%s, texts=%d, batch_size=%d)",
                self.name,
                self.device,
                len(texts),
                self.batch_size,
            )
            raise EmbeddingProblem(
                "embedding_failed",
                "The passages could not be embedded.",
            ) from exc

        vectors = [list(map(float, row)) for row in encoded]
        for vector in vectors:
            if len(vector) != self.dim:
                logger.error(
                    "Embedding dimension mismatch for %s: expected %d, got %d. "
                    "Check EMBEDDING_DIM in your .env.",
                    self.name,
                    self.dim,
                    len(vector),
                )
                raise EmbeddingProblem(
                    "embedding_dimension_mismatch",
                    "The embedding model returned an unexpected vector size.",
                )
        return vectors


def _build_embedder():
    backend = embedding_backend()
    if backend == "stub":
        if not _stub_allowed():
            logger.error("EMBEDDING_BACKEND=stub is not allowed outside development/test")
            raise EmbeddingProblem(
                "stub_not_allowed",
                "Test embeddings are not allowed in this environment.",
            )
        return StubEmbedder()
    if backend == "sentence-transformers":
        return SentenceTransformerEmbedder()
    logger.error("Unsupported EMBEDDING_BACKEND=%r", backend)
    raise EmbeddingProblem(
        "invalid_embedding_backend",
        "The configured embedding backend is not supported.",
    )


def get_embedder():
    global _singleton
    backend = embedding_backend()
    if _singleton is not None:
        stale_stub = (
            isinstance(_singleton, StubEmbedder)
            and backend == "stub"
            and _singleton.dim != embedding_dim()
        )
        stale_backend = backend == "sentence-transformers" and bool(
            getattr(_singleton, "is_stub", False)
        )
        if not stale_stub and not stale_backend:
            return _singleton
        with _singleton_lock:
            if _singleton is not None and (stale_stub or stale_backend):
                _singleton = None
    with _singleton_lock:
        if _singleton is None:
            _singleton = _build_embedder()
    return _singleton


def embedding_timeout_seconds() -> float:
    try:
        return max(30.0, float(os.environ.get("EMBEDDING_TIMEOUT_SECONDS", "900")))
    except ValueError:
        return 900.0


def embed_texts(texts: list[str], embedder=None) -> list[list[float]]:
    if not texts:
        return []
    active = embedder or get_embedder()
    future = _EXECUTOR.submit(active.encode, list(texts))
    try:
        return future.result(timeout=embedding_timeout_seconds())
    except FuturesTimeout:
        future.cancel()
        raise EmbeddingProblem(
            "embedding_timeout",
            "The embedding model took too long to respond.",
        )


def warmup() -> None:
    """Load the embedding model ahead of the first indexing run.

    Call this once at server startup (in a background thread) so the first
    click on "Index" does not wait for the model to load or download.
    Never raises: failures are logged and the model will load lazily instead.
    """
    try:
        embedder = get_embedder()
        load = getattr(embedder, "_load", None)
        if load is None:  # e.g. StubEmbedder has nothing to load
            return
        _EXECUTOR.submit(load).result()
        logger.info("Embedding model warmup finished")
    except Exception:
        logger.exception("Embedding model warmup failed; it will retry on first use")