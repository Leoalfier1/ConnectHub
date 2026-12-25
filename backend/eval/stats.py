from __future__ import annotations

import argparse
import csv
import math
import random
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import harness  # noqa: E402


def _read_rows(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _is_correct(row: dict, services: list[dict]) -> bool:
    if str(row.get("infrastructure_error") or "0") in {"1", "true", "True"}:
        return False
    expected_decision = str(row.get("expected_decision") or "abstain").strip().casefold()
    actual_decision = str(row.get("decision") or "abstain").strip().casefold()
    if expected_decision != actual_decision:
        return False
    if expected_decision == "answer":
        expected_service = harness.resolve_expected_service(str(row.get("expected_service") or ""), services)
        actual_service = str(row.get("_mapped_service_id") or "")
        if not actual_service:
            mapped_name = str(row.get("mapped_service") or "")
            actual_service = str(harness.resolve_expected_service(mapped_name, services) or "")
        return bool(expected_service) and str(expected_service) == str(actual_service)
    return True


def _paired(rows_a: list[dict], rows_b: list[dict]) -> tuple[list[int], list[int]]:
    by_id_a = {str(row.get("id") or idx): row for idx, row in enumerate(rows_a)}
    by_id_b = {str(row.get("id") or idx): row for idx, row in enumerate(rows_b)}
    keys = [key for key in by_id_a if key in by_id_b]
    services: list[dict] = []
    correct_a = [1 if _is_correct(by_id_a[key], services) else 0 for key in keys]
    correct_b = [1 if _is_correct(by_id_b[key], services) else 0 for key in keys]
    return correct_a, correct_b


def mcnemar_exact(correct_a: list[int], correct_b: list[int]) -> dict:
    b = sum(1 for a, bb in zip(correct_a, correct_b) if a == 1 and bb == 0)
    c = sum(1 for a, bb in zip(correct_a, correct_b) if a == 0 and bb == 1)
    n = b + c
    if n == 0:
        p_value = 1.0
    else:
        tail = min(b, c)
        p_value = min(
            1.0,
            2 * sum(math.comb(n, k) * (0.5**n) for k in range(0, tail + 1)),
        )
    return {"n": len(correct_a), "b_sarec_only_correct": b, "c_other_only_correct": c, "p_value": p_value}


def bootstrap_accuracy_delta(
    correct_a: list[int],
    correct_b: list[int],
    *,
    samples: int = 1000,
    seed: int = 20261122,
) -> dict:
    rng = random.Random(seed)
    n = len(correct_a)
    if n == 0:
        return {"n": 0, "delta": 0.0, "ci_low": 0.0, "ci_high": 0.0, "samples": samples, "seed": seed}
    deltas = []
    for _ in range(samples):
        idxs = [rng.randrange(n) for _ in range(n)]
        acc_a = sum(correct_a[i] for i in idxs) / n
        acc_b = sum(correct_b[i] for i in idxs) / n
        deltas.append(acc_a - acc_b)
    deltas.sort()
    low_idx = max(0, int(0.025 * samples) - 1)
    high_idx = min(samples - 1, int(0.975 * samples) - 1)
    delta = (sum(correct_a) / n) - (sum(correct_b) / n)
    return {
        "n": n,
        "delta": delta,
        "ci_low": deltas[low_idx],
        "ci_high": deltas[high_idx],
        "samples": samples,
        "seed": seed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Paired significance stats for system comparison CSVs.")
    parser.add_argument("--sarec", type=Path, required=True)
    parser.add_argument("--other", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261122)
    parser.add_argument("--samples", type=int, default=1000)
    args = parser.parse_args(argv)

    rows_a = _read_rows(args.sarec)
    rows_b = _read_rows(args.other)
    correct_a, correct_b = _paired(rows_a, rows_b)
    m = mcnemar_exact(correct_a, correct_b)
    b = bootstrap_accuracy_delta(correct_a, correct_b, samples=args.samples, seed=args.seed)
    print(
        f"n={m['n']} mcnemar_b={m['b_sarec_only_correct']} mcnemar_c={m['c_other_only_correct']} "
        f"p_exact={m['p_value']:.6f} delta={b['delta']:.6f} "
        f"ci95=[{b['ci_low']:.6f},{b['ci_high']:.6f}] samples={b['samples']} seed={b['seed']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
