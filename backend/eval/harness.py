from __future__ import annotations

import csv
import json
import os
import random
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.sarec import field_specs  # noqa: E402
from app.services.language import detection_config_from_env  # noqa: E402

DEFAULT_CSV = Path(__file__).with_name("dev_questions.csv")
TEST_CSV = Path(__file__).with_name("test_questions.csv")
DEFAULT_SEED = 20261122


def load_rows(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = []
        for row in csv.DictReader(handle):
            question = str(row.get("question") or "").strip()
            if not question:
                continue
            expected_service = str(row.get("expected_service") or "").strip()
            expected_decision = str(row.get("expected_decision") or "").strip().casefold()
            if expected_decision not in {"answer", "abstain"}:
                expected_decision = "answer" if expected_service else "abstain"
            rows.append(
                {
                    "id": str(row.get("id") or "").strip(),
                    "question": question,
                    "language": str(row.get("language") or "").strip().casefold(),
                    "expected_service": expected_service,
                    "expected_decision": expected_decision,
                }
            )
        return rows


def resolve_expected_service(expected: str, services: list[dict]) -> str | None:
    needle = expected.strip().casefold()
    if not needle:
        return None
    for service in services:
        candidates = [str(service.get("name") or "")]
        names = service.get("name_i18n")
        if isinstance(names, dict):
            candidates.extend(str(value) for value in names.values())
        keywords = service.get("keywords")
        if isinstance(keywords, list):
            candidates.extend(str(keyword) for keyword in keywords)
        if any(needle == value.casefold() or needle in value.casefold() for value in candidates):
            return str(service["id"])
    return expected.strip()


def seed_random(seed: int) -> None:
    random.seed(seed)


def settings_snapshot(mode: str, seed: int) -> str:
    settings = {
        "mode": mode,
        "seed": seed,
        "app_env": os.getenv("APP_ENV", "production"),
        "max_rounds": field_specs.max_rounds(),
        "top_k_round2": field_specs.top_k_round2(),
        "thresholds": field_specs.settings_snapshot(),
        "language": asdict(detection_config_from_env()),
    }
    return json.dumps(settings, sort_keys=True, separators=(",", ":"))


def git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT.parent,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return "unknown"


def confusion(records: list[dict]) -> dict[str, int]:
    counts = {
        "correct_answer": 0,
        "correct_abstain": 0,
        "wrong_answer": 0,
        "wrong_abstain": 0,
    }
    for record in records:
        expected = str(record.get("expected_decision") or "abstain")
        actual = str(record.get("decision") or "abstain")
        if expected == "answer" and actual == "answer":
            counts["correct_answer"] += 1
        elif expected == "abstain" and actual == "abstain":
            counts["correct_abstain"] += 1
        elif expected == "abstain" and actual == "answer":
            counts["wrong_answer"] += 1
        elif expected == "answer" and actual == "abstain":
            counts["wrong_abstain"] += 1
    return counts


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(value) for value in values)
    position = (len(ordered) - 1) * min(1.0, max(0.0, fraction))
    lower = int(position)
    upper = min(len(ordered) - 1, lower + 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight
