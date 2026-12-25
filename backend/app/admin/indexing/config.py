import os

from app.admin.sources.config import float_env, int_env


def embedding_backend() -> str:
    return os.environ.get("EMBEDDING_BACKEND", "sentence-transformers").strip().lower() or "sentence-transformers"


def embedding_model() -> str:
    return os.environ.get("EMBEDDING_MODEL", "BAAI/bge-m3").strip() or "BAAI/bge-m3"


def embedding_dim() -> int:
    return max(1, int_env("EMBEDDING_DIM", 1024))


def embedding_batch_size() -> int:
    return max(1, int_env("EMBEDDING_BATCH_SIZE", 8))


def embedding_device() -> str:
    return os.environ.get("EMBEDDING_DEVICE", "cpu").strip() or "cpu"


def max_passages() -> int:
    return max(1, int_env("MAX_PASSAGES", 400))


def passage_target_chars() -> int:
    return max(200, int_env("PASSAGE_TARGET_CHARS", 900))


def passage_max_chars() -> int:
    return max(300, int_env("PASSAGE_MAX_CHARS", 1400))


def overlap_chars() -> int:
    return max(0, min(passage_target_chars() // 2, int_env("OVERLAP_CHARS", 120)))


def index_min_coverage() -> float:
    return float_env("INDEX_MIN_COVERAGE", 0.99, 0.0, 1.0)


def index_stale_seconds() -> int:
    return max(15, int_env("INDEX_STALE_SECONDS", 90))


def allow_self_approval() -> bool:
    raw = os.environ.get("ALLOW_SELF_APPROVAL", "true").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def city_location() -> str:
    return os.environ.get("CITY_LOCATION", "Dapitan City").strip() or "Dapitan City"
