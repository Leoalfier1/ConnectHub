from __future__ import annotations

import argparse
import asyncio
import csv
import os
import sys
import time
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parents[0]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import harness  # noqa: E402
import run_pipeline  # noqa: E402
from app.sarec.baselines import naive_tau, naive_topk  # noqa: E402
from app.sarec.mapping import map_question  # noqa: E402
from app.services.repository import get_services  # noqa: E402


DEV_FILES = (
    EVAL_DIR / "dev_questions_v3_adversarial.csv",
    EVAL_DIR / "dev_questions.csv",
)
TAU_VALUES = [round(value / 100, 2) for value in range(0, 101, 5)]
TOPK_VALUES = [1, 3, 5, 8, 10]


def _resolve_dev_file(path: Path | None) -> Path:
    if path is not None:
        return path
    for candidate in DEV_FILES:
        if candidate.exists():
            return candidate
    return DEV_FILES[-1]


def _load_rows(path: Path) -> list[dict]:
    rows = harness.load_rows(path)
    return [row for row in rows if str(row.get("expected_decision") or "").strip()]


def _prepare_rows(rows: list[dict], services: list[dict]) -> list[dict]:
    prepared = []
    for row in rows:
        mapping = map_question(str(row.get("question") or ""), "en", services)
        service_ref = mapping.get("service") if isinstance(mapping.get("service"), dict) else {}
        prepared.append(
            {
                **row,
                "_mapping": mapping,
                "_mapped_service_id": str(service_ref.get("id") or "") or None,
            }
        )
    return prepared


async def _evaluate_naive(rows: list[dict], tau: float, top_k: int, seed: int) -> list[dict]:
    previous_tau = os.getenv("NAIVE_TAU")
    previous_topk = os.getenv("NAIVE_TOPK")
    os.environ["NAIVE_TAU"] = str(tau)
    os.environ["NAIVE_TOPK"] = str(top_k)
    try:
        return await run_pipeline.evaluate_system_rows(rows, "naive_rag", seed=seed)
    finally:
        if previous_tau is None:
            os.environ.pop("NAIVE_TAU", None)
        else:
            os.environ["NAIVE_TAU"] = previous_tau
        if previous_topk is None:
            os.environ.pop("NAIVE_TOPK", None)
        else:
            os.environ["NAIVE_TOPK"] = previous_topk


def _score(records: list[dict]) -> dict:
    counts = harness.confusion(records)
    return {
        **counts,
        "wrong_total": counts["wrong_answer"] + counts["wrong_abstain"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate naive_rag threshold and top-k.")
    parser.add_argument("--file", type=Path, default=None, help="Development questions CSV")
    parser.add_argument("--seed", type=int, default=harness.DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=EVAL_DIR / "results" / "naive_calibration.csv")
    args = parser.parse_args(argv)

    path = _resolve_dev_file(args.file)
    resolved = path.resolve()
    if resolved == harness.TEST_CSV.resolve() or resolved.name == "test_questions.csv":
        print("Refusing to calibrate on test_questions.csv; it is held out for final comparison.")
        return 2
    if not path.exists():
        print(f"Calibration file not found: {path}")
        return 2

    rows = _load_rows(path)
    if not rows:
        print(f"No usable rows found in {path}")
        return 1

    services = get_services()
    prepared = _prepare_rows(rows, services)
    results: list[dict] = []
    for tau in TAU_VALUES:
        for top_k in TOPK_VALUES:
            records = asyncio.run(_evaluate_naive(prepared, tau, top_k, args.seed))
            score = _score(records)
            results.append(
                {
                    "tau": f"{tau:.2f}",
                    "top_k": top_k,
                    "correct_answer": score["correct_answer"],
                    "correct_abstain": score["correct_abstain"],
                    "wrong_answer": score["wrong_answer"],
                    "wrong_abstain": score["wrong_abstain"],
                    "wrong_total": score["wrong_total"],
                }
            )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "tau",
                "top_k",
                "correct_answer",
                "correct_abstain",
                "wrong_answer",
                "wrong_abstain",
                "wrong_total",
            ],
        )
        writer.writeheader()
        writer.writerows(results)

    best = min(results, key=lambda item: (item["wrong_total"], item["wrong_answer"], -item["correct_answer"]))
    print(f"Calibration rows: {len(results)}")
    print(f"Best: NAIVE_TAU={best['tau']} NAIVE_TOPK={best['top_k']} wrong_total={best['wrong_total']}")
    print(f"Wrote {args.out}")
    print("Set NAIVE_TAU and NAIVE_TOPK in the environment before running compare_systems.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
