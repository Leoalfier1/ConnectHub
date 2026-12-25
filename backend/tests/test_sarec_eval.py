from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"


def load_eval_module(name: str):
    path = EVAL_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"sarec_eval_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def eval_modules():
    return (
        load_eval_module("harness"),
        load_eval_module("run_pipeline"),
        load_eval_module("calibrate"),
    )


def test_dev_questions_have_expected_decisions(eval_modules):
    harness, _, _ = eval_modules
    rows = harness.load_rows(harness.DEFAULT_CSV)

    assert len(rows) == 24
    assert all(row["expected_decision"] in {"answer", "abstain"} for row in rows)
    assert sum(row["expected_decision"] == "answer" for row in rows) == 5


def test_confusion_and_percentile_helpers(eval_modules):
    harness, _, _ = eval_modules
    records = [
        {"expected_decision": "answer", "decision": "answer"},
        {"expected_decision": "abstain", "decision": "abstain"},
        {"expected_decision": "abstain", "decision": "answer"},
        {"expected_decision": "answer", "decision": "abstain"},
    ]

    assert harness.confusion(records) == {
        "correct_answer": 1,
        "correct_abstain": 1,
        "wrong_answer": 1,
        "wrong_abstain": 1,
    }
    assert harness.percentile([10, 20, 30, 40], 0.5) == 25
    assert harness.percentile([], 0.95) == 0


def test_evaluate_rows_runs_in_process_pipeline_steps(eval_modules, monkeypatch):
    harness, run_pipeline, _ = eval_modules
    job = SimpleNamespace(
        id="job-1",
        question="What are the requirements for a business permit?",
        detected_language="en",
        evidence_summary={},
        result=None,
    )

    monkeypatch.setattr(
        run_pipeline,
        "detect_language",
        lambda question, ui_language: {"language": "en", "confidence": 0.9, "method": "test"},
    )
    monkeypatch.setattr(
        run_pipeline, "classify_scope", lambda question, language, keywords: {"supported": True}
    )
    monkeypatch.setattr(run_pipeline, "get_services", lambda: [{"id": "svc-1", "name": "Permit"}])
    monkeypatch.setattr(run_pipeline, "get_service_keywords_cached", lambda: [])

    async def fake_create_job(question, ui_language, client_ip):
        return job

    async def fake_get_job(job_id):
        return job

    async def fake_set_detected_language(job_id, language):
        job.detected_language = language

    async def fake_set_evidence_summary(job_id, summary):
        job.evidence_summary.update(summary)

    async def fake_find_service(current):
        current.evidence_summary["mapping"] = {
            "service": {"id": "svc-1"},
            "service_title": "Permit",
            "method": "keyword",
        }

    async def fake_check_evidence(current):
        current.evidence_summary.update(
            {
                "decision": {"status": "sufficient", "missing_fields": []},
                "assessment": [
                    {
                        "field": "fees",
                        "status": "supported",
                        "similarity": 0.91,
                    }
                ],
                 "selective_retrieval": {"rounds": []},
                 "mapping_stats": {"llm": 0, "keyword": 1, "embedding": 0, "none": 0},
                 "timings": {

                    "retrieval_ms": 2.0,
                    "assessment_ms": 1.0,
                    "selective_ms": 0.5,
                    "total_ms": 4.0,
                },
            }
        )

    async def fake_prepare_answer(current):
        current.result = {"status": "sufficient"}

    mapping_stats_sequence = [
        {"llm": 0, "keyword": 0, "embedding": 0, "none": 0},
        {"llm": 0, "keyword": 1, "embedding": 0, "none": 0},
    ]
    mapping_stats_iter = iter(mapping_stats_sequence)
    monkeypatch.setattr(
        run_pipeline,
        "mapping_stats",
        lambda: next(mapping_stats_iter, mapping_stats_sequence[-1]),
    )
    monkeypatch.setattr(run_pipeline, "create_job", fake_create_job)
    monkeypatch.setattr(run_pipeline, "get_job", fake_get_job)
    monkeypatch.setattr(run_pipeline, "set_detected_language", fake_set_detected_language)
    monkeypatch.setattr(run_pipeline, "set_evidence_summary", fake_set_evidence_summary)
    monkeypatch.setattr(run_pipeline.pipeline, "find_service", fake_find_service)
    monkeypatch.setattr(run_pipeline.pipeline, "check_evidence", fake_check_evidence)
    monkeypatch.setattr(run_pipeline.pipeline, "prepare_answer", fake_prepare_answer)

    rows = harness.load_rows(harness.DEFAULT_CSV)[:1]
    records = __import__("asyncio").run(run_pipeline.evaluate_rows(rows, "full", seed=7))

    assert len(records) == 1
    record = records[0]
    assert record["decision"] == "answer"
    assert record["detected_language"] == "en"
    assert record["mapped_service"] == "Permit"
    assert record["_mapped_service_id"] == "svc-1"
    assert record["fees_similarity"] == 0.91
    assert record["fees_status"] == "supported"
    assert record["_mapping_stats"]["keyword"] == 1
    assert record["retrieval_ms"] == 2.0
    assert record["selective_ms"] == 0.5
    assert record["seed"] == 7
    assert json.loads(record["settings"])["seed"] == 7


def test_summarize_excludes_infrastructure_errors_from_confusion(eval_modules, capsys):
    _, run_pipeline, _ = eval_modules
    records = [
        {
            "expected_decision": "answer",
            "decision": "answer",
            "infrastructure_error": 0,
            "_mapping_stats": {"llm": 1, "keyword": 0, "embedding": 0, "none": 0},
            "total_ms": 10,
        },
        {
            "expected_decision": "answer",
            "decision": "abstain",
            "infrastructure_error": 0,
            "_mapping_stats": {"llm": 0, "keyword": 1, "embedding": 0, "none": 0},
            "total_ms": 20,
        },
        {
            "expected_decision": "answer",
            "decision": "abstain",
            "infrastructure_error": 1,
            "total_ms": 30,
        },
    ]

    run_pipeline.summarize(records, [])

    output = capsys.readouterr().out
    assert "Infrastructure errors: 1 (excluded from confusion)" in output
    assert "correct answer=1" in output
    assert "wrong abstain=1" in output
    assert "Mapping method usage: llm=1, keyword=1, embedding=0, none=0" in output
    assert "Gemini mapping diagnostics:" in output


def test_summarize_reports_step_timings_slowest_questions_and_check_failures(eval_modules, capsys):
    _, run_pipeline, _ = eval_modules
    checks = {
        "similarity_ok": False,
        "type_ok": True,
        "corroborated": False,
        "validity_ok": True,
    }
    records = [
        {
            "id": "en-01",
            "expected_decision": "abstain",
            "decision": "abstain",
            "infrastructure_error": 0,
            "missing_fields": "fees|office",
            "_mapping_stats": {"llm": 1, "keyword": 0, "embedding": 0, "none": 0},
            "total_ms": 100.0,
            "language_ms": 1.0,
            "scope_ms": 1.0,
            "mapping_ms": 2.0,
            "retrieval_ms": 40.0,
            "assessment_ms": 20.0,
            "selective_ms": 10.0,
            "decision_ms": 1.0,
            "check_ms": 75.0,
            "prepare_ms": 1.0,
            "_assessment_checks": {"fees": checks},
            "_warmup": True,
            "_model_load_ms": 55.0,
            "_retry_count": 1,
            "_retry_sleep_ms": 300.0,
            "_dominant_step": "check_ms",
        },
        {
            "id": "en-02",
            "expected_decision": "answer",
            "decision": "answer",
            "infrastructure_error": 0,
            "missing_fields": "",
            "_mapping_stats": {"llm": 0, "keyword": 1, "embedding": 0, "none": 0},
            "total_ms": 10.0,
            "_assessment_checks": {},
            "_dominant_step": "retrieval_ms",
        },
    ]

    run_pipeline.summarize(records, [])

    output = capsys.readouterr().out
    assert "Per-step latency (ms):" in output
    assert "retrieval_ms: median=" in output
    assert "Missing-field criterion breakdown: 1 record(s) with missing fields" in output
    assert "similarity_ok=2" in output
    assert "corroborated=2" in output
    assert "5 slowest questions:" in output
    assert "first-query model warm-up (55 ms)" in output
    assert "1 repository retries (300 ms backoff)" in output
    assert "p95 cause:" in output


def test_summarize_reports_ceb03_mapping_breakdown(eval_modules, capsys):
    _, run_pipeline, _ = eval_modules
    records = [
        {
            "id": "ceb-03",
            "expected_decision": "abstain",
            "decision": "abstain",
            "infrastructure_error": 0,
            "total_ms": 21742.05,
            "mapping_ms": 21742.05,
            "map_cache_ms": 0.2,
            "map_llm_ms": 1.1,
            "map_keyword_ms": 0.3,
            "map_embedding_ms": 21730.4,
            "map_total_ms": 21741.9,
            "map_timeout_ms": 0.0,
            "_mapping_stats": {"llm": 0, "keyword": 0, "embedding": 1, "none": 0},
        }
    ]

    run_pipeline.summarize(records, [])

    output = capsys.readouterr().out
    assert "Mapping sub-step latency (ms):" in output
    assert "ceb-03 mapping breakdown (ms):" in output
    assert "llm_ms=1.10" in output
    assert "keyword_ms=0.30" in output
    assert "embedding_ms=21730.40" in output
    assert "cache_ms=0.20" in output


def test_run_pipeline_writes_result_csv(eval_modules, monkeypatch, tmp_path, capsys):
    _, run_pipeline, _ = eval_modules
    record = {
        "id": "en-01",
        "question": "Question",
        "expected_service": "Permit",
        "expected_decision": "answer",
        "detected_language": "en",
        "mapped_service": "Permit",
        "method": "keyword",
        "decision": "answer",
        "reason_code": "",
        "missing_fields": "",
        "requirements_similarity": 0.9,
        "requirements_status": "supported",
        "rounds": 0,
        "total_ms": 12.5,
        "mode": "full",
        "seed": 20261122,
        "git_commit": "abc123",
        "settings": "{}",
    }

    async def fake_evaluate_rows(rows, mode, seed, llm_pace_seconds):
        return [record]

    monkeypatch.setattr(run_pipeline, "evaluate_rows", fake_evaluate_rows)
    monkeypatch.setattr(run_pipeline, "get_services", lambda: [])

    monkeypatch.setenv("EVAL_MODE", "true")
    exit_code = run_pipeline.main(
        ["--file", str(harness_path()), "--output-dir", str(tmp_path)]
    )

    assert exit_code == 0
    assert "Embedding warm-up:" in capsys.readouterr().out
    paths = list(tmp_path.glob("*_sarec_full.csv"))
    assert len(paths) == 1
    header = paths[0].read_text(encoding="utf-8").splitlines()[0]
    assert "git_commit" in header
    assert "settings" in header
    assert "requirements_similarity" in header
    assert "total_ms" in header
    assert "system" in header
    assert "naive_tau" in header


def test_calibrate_refuses_test_file(eval_modules, capsys):
    _, _, calibrate = eval_modules

    exit_code = calibrate.main(["--file", str(EVAL_DIR / "test_questions.csv")])

    output = capsys.readouterr().out
    assert exit_code == 2
    assert "Refusing to calibrate" in output
    assert "held out" in output


def test_calibrate_sweeps_and_restores_environment(eval_modules, monkeypatch, capsys):
    _, _, calibrate = eval_modules
    monkeypatch.setenv("SAREC_TAU_FEES", "0.55")
    monkeypatch.setattr(calibrate, "get_services", lambda: [])
    monkeypatch.setattr(
        calibrate,
        "candidate_settings",
        lambda: [("default", {}), ("tight", {"fees": 0.8}), ("loose", {"fees": 0.6})],
    )
    seen: list[tuple[str, str | None]] = []

    async def fake_evaluate_rows(rows, mode, seed):
        seen.append((mode, __import__("os").getenv("SAREC_TAU_FEES")))
        return [
            {
                "expected_service": "",
                "_mapped_service_id": None,
                "_expected_language": "en",
                "detected_language": "en",
                "expected_decision": "answer",
                "decision": "abstain",
            }
        ]

    monkeypatch.setattr(calibrate.run_pipeline, "evaluate_rows", fake_evaluate_rows)

    exit_code = calibrate.main(["--file", str(EVAL_DIR / "dev_questions.csv")])

    output = capsys.readouterr().out
    assert exit_code == 0
    assert len(seen) == 3
    assert [float(value) for _, value in seen] == [0.70, 0.8, 0.6]
    assert __import__("os").getenv("SAREC_TAU_FEES") == "0.55"
    assert "wrong_answers" in output
    assert "wrong_abstains" in output
    assert "Suggested setting" in output


def harness_path() -> Path:
    return EVAL_DIR / "dev_questions.csv"
