from __future__ import annotations

import os

DEFAULT_NAIVE_TAU = 0.72
DEFAULT_NAIVE_TOPK = 5

SYSTEMS: tuple[str, ...] = (
    "keyword",
    "naive_rag",
    "sarec",
    "sarec_no_selective",
    "sarec_no_assessment",
)
BASELINE_SYSTEMS: tuple[str, ...] = ("keyword", "naive_rag")
SAREC_SYSTEMS: tuple[str, ...] = (
    "sarec",
    "sarec_no_selective",
    "sarec_no_assessment",
)
MODE_TO_SYSTEM: dict[str, str] = {
    "full": "sarec",
    "no_selective": "sarec_no_selective",
    "no_assessment": "sarec_no_assessment",
}
SYSTEM_TO_MODE: dict[str, str] = {value: key for key, value in MODE_TO_SYSTEM.items()}
EVAL_ENVIRONMENTS = frozenset({"dev", "development", "eval", "evaluation", "test", "testing"})
TRUE_VALUES = frozenset({"1", "true", "yes", "on"})


class BaselineAccessError(RuntimeError):
    pass


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def naive_tau() -> float:
    return min(1.0, max(0.0, _env_float("NAIVE_TAU", DEFAULT_NAIVE_TAU)))


def naive_topk() -> int:
    return min(100, max(1, _env_int("NAIVE_TOPK", DEFAULT_NAIVE_TOPK)))


def evaluation_access_allowed() -> bool:
    app_env = os.getenv("APP_ENV", "production").strip().lower()
    eval_mode = os.getenv("EVAL_MODE", "").strip().lower()
    return app_env in EVAL_ENVIRONMENTS or eval_mode in TRUE_VALUES


def ensure_evaluation_access() -> None:
    if not evaluation_access_allowed():
        raise BaselineAccessError(
            "Evaluation systems require APP_ENV=development or EVAL_MODE=true"
        )


def result_suffix(system: str) -> str:
    if system == "sarec":
        return "sarec_full"
    return system
