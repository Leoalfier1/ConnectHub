from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parents[0]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import harness  # noqa: E402
import run_pipeline  # noqa: E402
from app.sarec import field_specs  # noqa: E402
from app.services.repository import get_services  # noqa: E402

TAU_GRID: dict[str, tuple[float, ...]] = {
    "requirements": (0.50, 0.55, 0.60, 0.65, 0.70),
    "office": (0.50, 0.55, 0.60, 0.65, 0.70),
    "fees": (0.60, 0.65, 0.70, 0.75, 0.80),
    "processing_time": (0.55, 0.60, 0.66, 0.70, 0.75),
    "conditions": (0.50, 0.55, 0.58, 0.62, 0.68),
}
COVERAGE_GRID = (0.60, 0.65, 0.70, 0.75, 0.80, 0.90)
ENV_KEYS = {
    **{field: f"SAREC_TAU_{field.upper()}" for field in field_specs.FIELD_ORDER},
    "coverage": "SAREC_COVERAGE",
}


def candidate_settings() -> list[tuple[str, dict[str, float]]]:
    candidates: list[tuple[str, dict[str, float]]] = [("defaults", {})]
    for field in field_specs.FIELD_ORDER:
        default = field_specs.DEFAULT_TAU[field]
        for value in TAU_GRID[field]:
            if value == default:
                continue
            candidates.append((f"{field}={value:.2f}", {field: value}))
    for value in COVERAGE_GRID:
        if value == field_specs.DEFAULT_COVERAGE:
            continue
        candidates.append((f"coverage={value:.2f}", {"coverage": value}))
    return candidates


def setting_env(values: dict[str, float]) -> dict[str, str]:
    settings = {
        field: str(field_specs.DEFAULT_TAU[field]) for field in field_specs.FIELD_ORDER
    }
    settings["coverage"] = str(field_specs.DEFAULT_COVERAGE)
    settings.update({key: str(value) for key, value in values.items()})
    return {ENV_KEYS[key]: value for key, value in settings.items()}


def setting_label(values: dict[str, float]) -> str:
    if not values:
        return "defaults"
    return ", ".join(f"{ENV_KEYS[key]}={value}" for key, value in sorted(values.items()))


def is_test_file(path: Path) -> bool:
    return path.resolve() == harness.TEST_CSV.resolve() or path.name == harness.TEST_CSV.name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sweep SAREC thresholds on the development set.")
    parser.add_argument("--file", type=Path, default=harness.DEFAULT_CSV, help="Development questions CSV")
    parser.add_argument("--seed", type=int, default=harness.DEFAULT_SEED)
    args = parser.parse_args(argv)

    if is_test_file(args.file):
        print(
            f"Refusing to calibrate on {args.file.name}: the test set is held out and must not be used for tuning."
        )
        return 2

    rows = harness.load_rows(args.file)
    if not rows:
        print(f"No usable rows found in {args.file}")
        return 1

    services = get_services()
    original_env = {key: os.environ.get(key) for key in ENV_KEYS.values()}
    results: list[dict] = []

    try:
        for label, values in candidate_settings():
            for key, value in setting_env(values).items():
                os.environ[key] = value
            records = asyncio.run(run_pipeline.evaluate_rows(rows, "full", args.seed))
            counts = harness.confusion(records)
            mapping_total = len(records)
            mapping_correct = sum(
                1
                for record in records
                if harness.resolve_expected_service(
                    str(record.get("expected_service") or ""), services
                ) == (record.get("_mapped_service_id") or None)
            )
            language_total = sum(1 for record in records if record.get("_expected_language"))
            language_correct = sum(
                1
                for record in records
                if record.get("_expected_language")
                and str(record.get("detected_language") or "") == str(record.get("_expected_language"))
            )
            results.append(
                {
                    "label": label,
                    "settings": setting_label(values),
                    "values": values,
                    "wrong_answer": counts["wrong_answer"],
                    "wrong_abstain": counts["wrong_abstain"],
                    "correct_answer": counts["correct_answer"],
                    "correct_abstain": counts["correct_abstain"],
                    "mapping": f"{mapping_correct}/{mapping_total}",
                    "language": f"{language_correct}/{language_total}",
                }
            )
    finally:
        for key, value in original_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    results.sort(key=lambda item: (item["wrong_answer"], item["wrong_abstain"], item["label"]))
    header = (
        f"{'setting':<28} {'wrong_answers':>13} {'wrong_abstains':>14} "
        f"{'correct_answers':>15} {'correct_abstains':>16} {'mapping':>10} {'language':>10}"
    )
    print(header)
    print("-" * len(header))
    for item in results:
        print(
            f"{item['label']:<28} {item['wrong_answer']:>13} {item['wrong_abstain']:>14} "
            f"{item['correct_answer']:>15} {item['correct_abstain']:>16} "
            f"{item['mapping']:>10} {item['language']:>10}"
        )

    best = results[0]
    qualifier = "zero" if best["wrong_answer"] == 0 else "minimal"
    print(
        f"\nSuggested setting ({qualifier} wrong answers, fewest wrong abstains): {best['settings']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
