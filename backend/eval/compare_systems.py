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
from app.sarec.baselines import SYSTEMS, naive_tau, naive_topk  # noqa: E402
from app.sarec.mapping import map_question  # noqa: E402
from app.services.language import detect_language  # noqa: E402
from app.services.repository import get_service_keywords_cached, get_services  # noqa: E402
from app.services.scope import classify_scope  # noqa: E402


def _prepared_rows(rows: list[dict]) -> list[dict]:
    services = get_services()
    keywords = get_service_keywords_cached()
    prepared: list[dict] = []
    for row in rows:
        question = str(row.get("question") or "")
        detection = detect_language(question, "en")
        language = str(detection.get("language") or "en")
        scope = classify_scope(question, language, keywords)
        mapping = map_question(question, language, services) if bool(scope.get("supported")) else {}
        prepared.append(
            {
                **row,
                "_detection": detection,
                "_scope": scope,
                "_mapping": mapping,
                "_services": services,
                "_keywords": keywords,
            }
        )
    return prepared


async def _run_system(rows: list[dict], system: str, seed: int) -> list[dict]:
    records: list[dict] = []
    settings = harness.settings_snapshot(run_pipeline.SYSTEM_TO_MODE.get(system, "full"), seed)
    commit = harness.git_commit()
    for row in rows:
        started = time.perf_counter()
        result = await run_pipeline.run_system(
            system,
            str(row.get("question") or ""),
            "en",
            mapping=row.get("_mapping"),
            detection=row.get("_detection"),
            scope=row.get("_scope"),
            services=row.get("_services"),
        )
        record = run_pipeline._record_from_result(
            row,
            settings=settings,
            commit=commit,
            system=system,
            seed=seed,
            result=result,
            detection=row.get("_detection") or {},
            scope=row.get("_scope") or {},
            scope_ms=0.0,
            started_monotonic=started,
        )
        records.append(record)
    return records


def _is_correct(record: dict) -> bool:
    if int(record.get("infrastructure_error") or 0):
        return False
    expected_decision = str(record.get("expected_decision") or "abstain")
    actual_decision = str(record.get("decision") or "abstain")
    if expected_decision != actual_decision:
        return False
    if expected_decision == "answer":
        expected_service = str(record.get("_expected_service_id") or "")
        actual_service = str(record.get("_mapped_service_id") or "")
        return bool(expected_service) and expected_service == actual_service
    return True


def _service_id(record: dict) -> str | None:
    expected = str(record.get("expected_service") or "").strip()
    return expected or None


def _prepare_expected(rows: list[dict]) -> list[dict]:
    services = get_services()
    prepared = []
    for row in rows:
        expected_id = harness.resolve_expected_service(str(row.get("expected_service") or ""), services)
        prepared.append({**row, "_expected_service_id": expected_id})
    return prepared


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in fieldnames})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare evaluation systems on the same questions.")
    parser.add_argument("--file", type=Path, default=harness.TEST_CSV)
    parser.add_argument("--seed", type=int, default=harness.DEFAULT_SEED)
    parser.add_argument("--output-dir", type=Path, default=EVAL_DIR / "results")
    args = parser.parse_args(argv)

    rows = harness.load_rows(args.file)
    rows = _prepare_expected(rows)
    prepared = _prepared_rows(rows)
    if not prepared:
        print(f"No usable rows found in {args.file}")
        return 1

    system_records: dict[str, list[dict]] = {}
    for system in SYSTEMS:
        system_records[system] = asyncio.run(_run_system(prepared, system, args.seed))
        for raw, record in zip(prepared, system_records[system]):
            record["_expected_service_id"] = raw.get("_expected_service_id")

    for system, records in system_records.items():
        run_pipeline.write_results(records, args.output_dir, system)

    timestamp = time.strftime("%Y%m%dT%H%M%S%z")
    summary_rows = []
    for system, records in system_records.items():
        confusion = harness.confusion([r for r in records if not int(r.get("infrastructure_error") or 0)])
        scored = [r for r in records if not int(r.get("infrastructure_error") or 0)]
        correct = sum(1 for r in scored if _is_correct(r))
        latencies = [float(r.get("total_ms") or 0.0) for r in records]
        summary_rows.append(
            {
                "system": system,
                "n": len(scored),
                "correct": correct,
                "accuracy": f"{(correct / len(scored)):.6f}" if scored else "0.000000",
                "wrong_answer": confusion["wrong_answer"],
                "wrong_abstain": confusion["wrong_abstain"],
                "p50_ms": f"{harness.percentile(latencies, 0.5):.2f}",
                "p95_ms": f"{harness.percentile(latencies, 0.95):.2f}",
                "naive_tau": naive_tau() if system == "naive_rag" else "",
                "naive_topk": naive_topk() if system == "naive_rag" else "",
                "git_commit": harness.git_commit(),
                "seed": args.seed,
            }
        )

    summary_path = args.output_dir / f"comparison_summary_{timestamp}.csv"
    _write_csv(
        summary_path,
        summary_rows,
        ["system", "n", "correct", "accuracy", "wrong_answer", "wrong_abstain", "p50_ms", "p95_ms", "naive_tau", "naive_topk", "git_commit", "seed"],
    )

    disagreement_rows = []
    sarec = system_records["sarec"]
    for idx, base in enumerate(sarec):
        row = prepared[idx]
        for system in SYSTEMS:
            if system == "sarec":
                continue
            rec = system_records[system][idx]
            same = (
                str(base.get("decision") or "") == str(rec.get("decision") or "")
                and str(base.get("_mapped_service_id") or "") == str(rec.get("_mapped_service_id") or "")
                and str(base.get("reason_code") or "") == str(rec.get("reason_code") or "")
            )
            if same:
                continue
            disagreement_rows.append(
                {
                    "question_id": row.get("id") or "",
                    "question": row.get("question") or "",
                    "expected_decision": row.get("expected_decision") or "",
                    "expected_service": row.get("expected_service") or "",
                    "system_a": "sarec",
                    "system_a_decision": base.get("decision") or "",
                    "system_a_service": base.get("mapped_service") or "",
                    "system_a_reason": base.get("reason_code") or "",
                    "system_b": system,
                    "system_b_decision": rec.get("decision") or "",
                    "system_b_service": rec.get("mapped_service") or "",
                    "system_b_reason": rec.get("reason_code") or "",
                }
            )
    disagreements_path = args.output_dir / f"disagreements_{timestamp}.csv"
    _write_csv(
        disagreements_path,
        disagreement_rows,
        ["question_id", "question", "expected_decision", "expected_service", "system_a", "system_a_decision", "system_a_service", "system_a_reason", "system_b", "system_b_decision", "system_b_service", "system_b_reason"],
    )

    print(f"Wrote {summary_path}")
    print(f"Wrote {disagreements_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
