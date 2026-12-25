from __future__ import annotations

import asyncio
import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from app.sarec import assessment, decision, field_specs, fields, retrieval, selective
from app.services import document_evidence

TODAY = date(2026, 11, 22)

SERVICE = {
    "id": "svc-1",
    "name": "business_permit",
    "name_i18n": {"en": "Business Permit"},
}

PUBLIC_DOCUMENT = {
    "id": "doc-1",
    "title": "Business Permit Guide",
    "status": "approved",
    "published_at": "2026-01-01",
    "validity_until": None,
}


class FakeEmbedder:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def embed(self, query: str) -> list[float]:
        self.queries.append(query)
        return [float(len(query))]


class FakeRepository:
    def __init__(self, responses: list[list[dict]], documents: dict | None = None) -> None:
        self.responses = responses
        self.documents = documents or {"doc-1": PUBLIC_DOCUMENT}
        self.calls: list[tuple[str, list[float], int]] = []

    def search_field_chunks(self, service_id: str, query_vector: list[float], top_k: int) -> list[dict]:
        self.calls.append((service_id, list(query_vector), top_k))
        index = len(self.calls) - 1
        return list(self.responses[index]) if index < len(self.responses) else []

    def get_document_by_id(self, document_id: str) -> dict | None:
        return self.documents.get(document_id)


def row(chunk_id: str, similarity: float) -> dict:
    return {
        "id": chunk_id,
        "document_id": "doc-1",
        "document_title": "Business Permit Guide",
        "content": "Fees: PHP 500 processing fee.",
        "section": "Fees",
        "page_number": 2,
        "similarity": similarity,
    }


def passage(content: str, similarity: float = 0.9, document: dict | None = None) -> dict:
    return {
        "id": "chunk-1",
        "document_id": "doc-1",
        "document": document or PUBLIC_DOCUMENT,
        "content": content,
        "section": "Fees",
        "page": 2,
        "similarity": similarity,
    }


@pytest.mark.parametrize(
    ("field", "text", "expected"),
    [
        ("requirements", "Valid ID, application form", True),
        ("requirements", "ID", False),
        ("office", "Licensing Office", True),
        ("office", "Bring original copy", False),
        ("fees", "PHP 500", True),
        ("fees", "₱500", True),
        ("fees", "₱ 500 - ₱ 1,000", True),
        ("fees", "free", True),
        ("fees", "Office: Licensing Division | Fees: PHP 500", True),
        ("fees", "Office: Licensing Division | Fees: none", False),
        ("fees", "pay at the counter", False),
        ("office", "Fees: PHP 500 | Office: Licensing Division", True),
        ("office", "Fees: PHP 500 | Office: none", False),
        ("processing_time", "3 working days", True),
        ("processing_time", "3\u20135 working days", True),
        ("processing_time", "Fees: PHP 500 | Processing Time: 3 working days", True),
        ("processing_time", "Fees: PHP 500 | Processing Time: pending", False),
        ("processing_time", "soon", False),
        ("conditions", "Bring original and photocopy.", True),
        ("conditions", "short", False),
    ],
)
def test_field_type_validators(field, text, expected):
    assert field_specs.is_valid(field, text) is expected


def test_thresholds_come_from_environment(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.88")
    monkeypatch.setenv("SAREC_COVERAGE", "0.62")
    monkeypatch.setenv("SAREC_ASSESS_TOPK", "7")

    spec = field_specs.get_spec("fees")

    assert spec.tau == 0.88
    assert spec.coverage == 0.62
    assert field_specs.assess_top_k() == 7
    assert spec.primary_query == "fees and charges for {service_en}"
    assert spec.synonyms
    assert field_specs.field_queries("Business Permit", "fees")[0] == (
        "fees and charges for Business Permit"
    )


def test_retrieval_blends_question_and_merges_best_score(monkeypatch):
    monkeypatch.setenv("SAREC_BLEND", "on")
    embedder = FakeEmbedder()
    repository = FakeRepository(
        [
            [row("chunk-a", 0.80), row("chunk-b", 0.60)],
            [row("chunk-a", 0.93), row("chunk-c", 0.70)],
        ]
    )

    passages = retrieval.retrieve_for_field(
        SERVICE,
        "fees",
        top_k=3,
        question="How much is the permit fee?",
        embedder=embedder,
        repository=repository,
    )

    assert [item["id"] for item in passages] == ["chunk-a", "chunk-c", "chunk-b"]
    assert [item["similarity"] for item in passages] == [0.93, 0.70, 0.60]
    assert embedder.queries[0] == "fees and charges for Business Permit"
    assert "How much is the permit fee?" in embedder.queries[1]
    assert all(item["document"]["status"] == "approved" for item in passages)
    assert all(item["page"] == 2 for item in passages)


def test_retrieval_reports_unavailable_embedder_as_empty():
    class BrokenEmbedder:
        def embed(self, query: str) -> list[float]:
            raise RuntimeError("secret model path")

    passages = retrieval.retrieve_for_field(
        SERVICE,
        "fees",
        embedder=BrokenEmbedder(),
        repository=FakeRepository([]),
    )

    assert passages == []


def test_assessment_supports_all_criteria(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.8")
    candidate = {"amount": "PHP 500", "note": "Processing fee"}

    result = assessment.assess_field(
        "fees",
        [passage("Fees: PHP 500 processing fee.")],
        candidate,
        today=TODAY,
    )

    assert result["status"] == "supported"
    assert result["checks"] == {
        "similarity_ok": True,
        "type_ok": True,
        "corroborated": True,
        "validity_ok": True,
    }
    assert result["reason"] == "ok"
    assert result["coverage"] == 1.0


def test_assessment_similarity_failure_is_independent(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.8")

    result = assessment.assess_field(
        "fees",
        [passage("Fees: PHP 500 processing fee.", 0.7)],
        {"amount": "PHP 500", "note": "Processing fee"},
        today=TODAY,
    )

    assert result["status"] == "missing"
    assert result["checks"]["similarity_ok"] is False
    assert result["checks"]["type_ok"] is True
    assert result["checks"]["corroborated"] is True
    assert result["checks"]["validity_ok"] is True
    assert result["reason"] == "similarity_below_threshold"


def test_assessment_generic_section_labeled_passage_bypasses_similarity(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.8")
    item = passage("Fees and charges for guide: Sample fee: ₱150 sample fee.", 0.69)
    item["section"] = "SANITARY PERMIT APPLICANT GUIDE"

    result = assessment.assess_field(
        "fees",
        [item],
        {"note": "", "amount": "₱150 — example only"},
        today=TODAY,
    )

    assert result["status"] == "supported"
    assert result["similarity"] == 0.69
    assert result["field_aligned"] is True
    assert result["reason"] == "ok"


def test_assessment_type_failure_is_independent(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_REQUIREMENTS", "0.5")

    result = assessment.assess_field(
        "requirements",
        [passage("Please bring ID.")],
        "ID",
        today=TODAY,
    )

    assert result["status"] == "missing"
    assert result["checks"]["similarity_ok"] is True
    assert result["checks"]["type_ok"] is False
    assert result["checks"]["corroborated"] is True
    assert result["checks"]["validity_ok"] is True
    assert result["reason"] == "type_invalid"


def test_assessment_coverage_failure_is_independent(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_CONDITIONS", "0.5")

    result = assessment.assess_field(
        "conditions",
        [passage("Bring original copy.")],
        "Bring original and photocopy.",
        today=TODAY,
    )

    assert result["status"] == "missing"
    assert result["checks"]["similarity_ok"] is True
    assert result["checks"]["type_ok"] is True
    assert result["checks"]["corroborated"] is False
    assert result["checks"]["validity_ok"] is True
    assert result["reason"] == "not_corroborated"


def test_assessment_number_mismatch_fails_corroboration(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.8")

    result = assessment.assess_field(
        "fees",
        [passage("Fees: PHP 600 processing fee.")],
        {"amount": "PHP 500", "note": "Processing fee"},
        today=TODAY,
    )

    assert result["status"] == "missing"
    assert result["coverage"] >= 0.75
    assert result["checks"]["similarity_ok"] is True
    assert result["checks"]["type_ok"] is True
    assert result["checks"]["corroborated"] is False
    assert result["checks"]["validity_ok"] is True
    assert result["reason"] == "not_corroborated"


def test_assessment_selects_lower_ranked_passage_that_passes_all_checks(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_OFFICE", "0.8")
    wrong = passage("Sample requirements: valid identification and application form.", 0.95)
    correct = passage("Sample office: Licensing & Permits Division, Dapitan City.", 0.81)
    candidate = {"name": "Licensing & Permits Division", "location": "Dapitan City"}

    result = assessment.assess_field("office", [wrong, correct], candidate, today=TODAY)

    assert result["status"] == "supported"
    assert result["reason"] == "ok"
    assert result["passed_rank"] == 2
    assert result["best_passage"] is correct
    assert result["similarity"] == 0.81


def test_assessment_mixed_section_chunk_supports_office():
    passage_data = passage(
        "Sample office: Licensing & Permits Division, Dapitan City. "
        "Sample fee: ₱500 base fee. Sample processing time: 3 working days.",
        0.527,
    )
    passage_data["section"] = "Office, fees and processing time"
    candidate = {"name": "Licensing & Permits Division", "location": "Dapitan City"}

    result = assessment.assess_field("office", [passage_data], candidate, today=TODAY)

    assert result["status"] == "supported"
    assert result["reason"] == "ok"
    assert result["field_aligned"] is True
    assert result["similarity"] == 0.527
    assert all(result["checks"].values())


def test_assessment_mixed_section_chunk_supports_fees():
    passage_data = passage(
        "Sample office: Licensing & Permits Division, Dapitan City. "
        "Sample fee: ₱500 base fee. Sample processing time: 3 working days.",
        0.546,
    )
    passage_data["section"] = "Office, fees and processing time"
    candidate = {"note": "Example only; not an official rate", "amount": "₱500"}

    result = assessment.assess_field("fees", [passage_data], candidate, today=TODAY)

    assert result["status"] == "supported"
    assert result["reason"] == "ok"
    assert result["field_aligned"] is True
    assert result["similarity"] == 0.546
    assert all(result["checks"].values())


def test_assessment_mixed_section_chunk_supports_processing_time():
    passage_data = passage(
        "Sample office: Licensing & Permits Division, Dapitan City. "
        "Sample fee: ₱500 base fee. Sample processing time: 3 working days after documents are complete.",
        0.568,
    )
    passage_data["section"] = "Office, fees and processing time"
    candidate = "3 working days after complete submission"

    result = assessment.assess_field("processing_time", [passage_data], candidate, today=TODAY)

    assert result["status"] == "supported"
    assert result["reason"] == "ok"
    assert result["field_aligned"] is True
    assert result["similarity"] == 0.568
    assert all(result["checks"].values())


def test_assessment_conditions_plural_wording_matches_candidate():
    passage_data = passage(
        "Sample conditions: for new sole proprietorships only; renewal follows a different process "
        "and other business types may need additional clearances.",
        0.686,
    )
    passage_data["section"] = "Conditions"

    result = assessment.assess_field(
        "conditions",
        [passage_data],
        "New sole proprietorship only; renewal excluded.",
        today=TODAY,
    )

    assert result["status"] == "supported"
    assert result["reason"] == "ok"
    assert result["coverage"] >= 0.75
    assert result["checks"]["corroborated"] is True


def test_assessment_honors_topk_limit(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_OFFICE", "0.8")
    monkeypatch.setenv("SAREC_ASSESS_TOPK", "2")
    wrong = passage("Sample requirements: valid identification and application form.", 0.95)
    also_wrong = passage("Sample content: this guide is only a sample.", 0.90)
    correct = passage("Sample office: Licensing & Permits Division, Dapitan City.", 0.81)
    candidate = {"name": "Licensing & Permits Division", "location": "Dapitan City"}

    result = assessment.assess_field("office", [wrong, also_wrong, correct], candidate, today=TODAY)

    assert result["status"] == "missing"
    assert result["passed_rank"] is None
    assert result["evaluated_count"] == 3


def test_assessment_ignores_disclaimer_note_in_candidate():
    candidate = {
        "note": "Example only; not an official rate",
        "amount": "₱500",
    }

    result = assessment.assess_field(
        "fees",
        [passage("Sample fee: ₱ 500 base fee.", 0.9)],
        candidate,
        today=TODAY,
    )

    assert result["status"] == "supported"
    assert result["checks"]["corroborated"] is True


def test_assessment_expired_document_fails_validity(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.8")
    expired = dict(PUBLIC_DOCUMENT, validity_until="2026-11-21")

    result = assessment.assess_field(
        "fees",
        [passage("Fees: PHP 500 processing fee.", document=expired)],
        {"amount": "PHP 500", "note": "Processing fee"},
        today=TODAY,
    )

    assert result["status"] == "missing"
    assert result["checks"]["similarity_ok"] is True
    assert result["checks"]["type_ok"] is True
    assert result["checks"]["corroborated"] is True
    assert result["checks"]["validity_ok"] is False
    assert result["reason"] == "document_not_public"


def test_assessment_missing_candidate_value_is_missing(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.8")

    result = assessment.assess_field(
        "fees",
        [passage("Fees: PHP 500 processing fee.")],
        None,
        today=TODAY,
    )

    assert result["status"] == "missing"
    assert result["checks"]["corroborated"] is False
    assert result["reason"] == "no_candidate_value"


def test_assessment_partial_results(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.8")
    supported = assessment.assess_field(
        "fees",
        [passage("Fees: PHP 500 processing fee.")],
        {"amount": "PHP 500", "note": "Processing fee"},
        today=TODAY,
    )
    missing = assessment.assess_field(
        "office",
        [passage("Fees: PHP 500 processing fee.")],
        None,
        today=TODAY,
    )

    assert [supported["status"], missing["status"]] == ["supported", "missing"]


def test_assessment_office_corroborates_name_without_location(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_OFFICE", "0.8")
    candidate = {"name": "City Health Office", "location": "Dapitan City"}

    result = assessment.assess_field(
        "office",
        [passage("Office: City Health Office")],
        candidate,
        today=TODAY,
    )

    assert result["status"] == "supported"
    assert result["reason"] == "ok"
    assert result["checks"]["corroborated"] is True


def test_assessment_office_rejects_different_office(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_OFFICE", "0.8")
    candidate = {"name": "City Health Office", "location": "Dapitan City"}

    result = assessment.assess_field(
        "office",
        [passage("Office: Licensing Division")],
        candidate,
        today=TODAY,
    )

    assert result["status"] == "missing"
    assert result["reason"] == "not_corroborated"
    assert result["checks"]["type_ok"] is True


def test_assessment_office_accepts_known_office_code(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_OFFICE", "0.8")
    monkeypatch.setattr(
        fields,
        "load_offices",
        lambda: [{"code": "CHO", "name": "City Health Office"}],
    )
    candidate = {"name": "City Health Office", "location": "Dapitan City"}

    result = assessment.assess_field(
        "office",
        [passage("Office: CHO")],
        candidate,
        today=TODAY,
    )

    assert field_specs.is_valid("office", "Office: CHO") is True
    assert result["status"] == "supported"
    assert result["reason"] == "ok"


def test_assessment_requirements_list_corroborates_each_item(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_REQUIREMENTS", "0.6")
    candidate = [
        "completed sanitary permit form",
        "sample food safety seminar certificate",
        "valid identification",
    ]
    item = passage(
        "Requirements: completed sanitary permit form; "
        "sample food safety seminar certificate; valid identification.",
    )
    item["section"] = "Requirements"

    result = assessment.assess_field("requirements", [item], candidate, today=TODAY)

    assert result["status"] == "supported"
    assert result["coverage"] == 1.0
    assert result["checks"]["corroborated"] is True


def test_assessment_requirements_list_needs_75_percent_of_items(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_REQUIREMENTS", "0.6")
    candidate = [
        "completed sanitary permit form",
        "sample food safety seminar certificate",
        "valid identification",
    ]
    item = passage("Requirements: completed sanitary permit form; valid identification.")
    item["section"] = "Requirements"

    result = assessment.assess_field("requirements", [item], candidate, today=TODAY)

    assert result["status"] == "missing"
    assert result["coverage"] == pytest.approx(2 / 3)
    assert result["reason"] == "not_corroborated"


def test_assessment_requirements_list_rejects_contradicted_item(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_REQUIREMENTS", "0.6")
    candidate = ["valid ID", "application form", "valid identification"]
    item = passage("Requirements: valid ID, application form; no valid identification accepted.")
    item["section"] = "Requirements"

    result = assessment.assess_field("requirements", [item], candidate, today=TODAY)

    assert result["status"] == "missing"
    assert result["reason"] == "not_corroborated"


def test_assessment_fees_normalizes_money_formats(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_FEES", "0.8")
    candidate = {"amount": "₱150 — example only", "note": ""}

    result = assessment.assess_field(
        "fees",
        [passage("Sample fee: Php150.00 base fee.")],
        candidate,
        today=TODAY,
    )

    assert result["status"] == "supported"
    assert result["coverage"] == 1.0
    assert result["checks"]["corroborated"] is True


def test_assessment_processing_time_normalizes_duration_words(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_PROCESSING_TIME", "0.6")
    candidate = "four (4) working days, sample"

    result = assessment.assess_field(
        "processing_time",
        [passage("Processing Time: 4 business days after complete submission.")],
        candidate,
        today=TODAY,
    )

    assert result["status"] == "supported"
    assert result["coverage"] >= 0.75
    assert result["checks"]["corroborated"] is True


def test_assessment_processing_time_number_mismatch_fails_corroboration(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_PROCESSING_TIME", "0.6")

    result = assessment.assess_field(
        "processing_time",
        [passage("Processing Time: 5 working days and processing.")],
        "4 working days and processing",
        today=TODAY,
    )

    assert result["status"] == "missing"
    assert result["coverage"] >= 0.75
    assert result["checks"]["corroborated"] is False
    assert result["reason"] == "not_corroborated"


def test_assessment_joins_adjacent_passages_from_same_document_and_section(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_REQUIREMENTS", "0.6")
    candidate = [
        "completed sanitary permit form",
        "sample food safety seminar certificate",
        "valid identification",
    ]
    first = passage("Requirements: completed sanitary permit form;", 0.9)
    first["id"] = "chunk-a"
    first["section"] = "Requirements"
    second = passage("sample food safety seminar certificate; valid identification.", 0.9)
    second["id"] = "chunk-b"
    second["section"] = "Requirements"

    result = assessment.assess_field("requirements", [first, second], candidate, today=TODAY)

    assert result["status"] == "supported"
    assert result["reason"] == "ok"
    assert "completed sanitary permit form" in result["best_passage"]["content"]
    assert "valid identification" in result["best_passage"]["content"]


def test_assessment_does_not_join_passages_from_different_sections(monkeypatch):
    monkeypatch.setenv("SAREC_TAU_REQUIREMENTS", "0.6")
    candidate = [
        "completed sanitary permit form",
        "sample food safety seminar certificate",
        "valid identification",
    ]
    first = passage("Requirements: completed sanitary permit form;", 0.9)
    first["id"] = "chunk-a"
    first["section"] = "Requirements"
    second = passage("sample food safety seminar certificate; valid identification.", 0.9)
    second["id"] = "chunk-b"
    second["section"] = "Fees"

    result = assessment.assess_field("requirements", [first, second], candidate, today=TODAY)

    assert result["status"] == "missing"
    assert result["evaluated_count"] == 2


def test_decide_uses_pure_field_statuses_and_public_gate():
    sufficient = decision.decide(
        SERVICE,
        [
            {"field": "fees", "status": "supported", "reason": "ok"},
            {"field": "office", "status": "supported", "reason": "ok"},
        ],
    )
    missing = decision.decide(
        SERVICE,
        [
            {"field": "fees", "status": "missing", "reason": "similarity_below_threshold"},
            {"field": "office", "status": "supported", "reason": "ok"},
        ],
    )
    gated = decision.decide(SERVICE, [], public_gate_reason="expired_source")

    assert sufficient["status"] == "sufficient"
    assert sufficient["all_fields_supported"] is True
    assert missing["status"] == "insufficient"
    assert missing["reason_code"] == "missing_fields"
    assert missing["missing_fields"] == ["fees"]
    assert missing["field_reasons"]["fees"] == "similarity_below_threshold"
    assert decision.decide(None, [])["reason_code"] == "no_service_match"
    assert gated["reason_code"] == "expired_source"


def test_mode_and_retrieval_settings_validate_environment(monkeypatch):
    monkeypatch.setenv("SAREC_MODE", "no_assessment")
    monkeypatch.setenv("APP_ENV", "production")
    assert field_specs.current_mode() == "full"

    monkeypatch.setenv("APP_ENV", "development")
    assert field_specs.current_mode() == "no_assessment"

    monkeypatch.setenv("SAREC_MODE", "unknown")
    assert field_specs.current_mode() == "full"

    monkeypatch.setenv("SAREC_MAX_ROUNDS", "9")
    monkeypatch.setenv("SAREC_TOPK_ROUND2", "3")
    assert field_specs.max_rounds() == 5
    assert field_specs.top_k_round2() == 3


def test_selective_retrieval_uses_synonym_for_unresolved_field():
    embedder = FakeEmbedder()
    repository = FakeRepository([[row("chunk-high", 0.95)]])

    result = asyncio.run(
        selective.run_selective(
            SERVICE,
            ["fees"],
            {"fees": {"amount": "PHP 500", "note": "Processing fee"}},
            {"fees": ["fees and charges for Business Permit"]},
            embedder=embedder,
            repository=repository,
            max_rounds=2,
            top_k=15,
        )
    )

    assert result["attempted"] is True
    assert result["resolved_fields"] == ["fees"]
    assert result["outcomes"]["fees"]["status"] == "supported"
    assert "how much is Business Permit" in embedder.queries
    assert repository.calls[0][2] == 15
    assert "content" not in json.dumps(result["rounds"])


def test_selective_retrieval_stops_when_round_adds_no_support():
    embedder = FakeEmbedder()
    repository = FakeRepository([[row("chunk-low", 0.4)]])

    result = asyncio.run(
        selective.run_selective(
            SERVICE,
            ["fees"],
            {"fees": {"amount": "PHP 500", "note": "Processing fee"}},
            {"fees": ["fees and charges for Business Permit"]},
            embedder=embedder,
            repository=repository,
            max_rounds=2,
            top_k=15,
        )
    )

    assert result["attempted"] is True
    assert len(result["rounds"]) == 1
    assert result["resolved_fields"] == []
    assert result["reason"] == "no_new_support"
    assert result["timings"]["retrieval_ms"] >= 0.0


def test_retrieval_check_prints_per_field_output(monkeypatch, capsys):
    path = Path(__file__).resolve().parents[1] / "eval" / "retrieval_check.py"
    spec = importlib.util.spec_from_file_location("retrieval_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    monkeypatch.setattr(module, "get_services", lambda: [dict(SERVICE, required_fields=["fees"])])
    monkeypatch.setattr(module, "map_question", lambda question, language, services: {"service_id": "svc-1"})
    monkeypatch.setattr(
        document_evidence.repository,
        "get_approved_documents_for_service",
        lambda service_id: [PUBLIC_DOCUMENT],
    )
    monkeypatch.setattr(
        document_evidence.repository,
        "get_document_fields_for_documents",
        lambda document_ids, service_id=None: {
            "doc-1": [
                {
                    "field_key": "fees",
                    "value": {"en": {"amount": "PHP 500", "note": "Processing fee"}},
                }
            ]
        },
    )
    monkeypatch.setattr(
        module,
        "retrieve_for_field",
        lambda service, field, **kwargs: [passage("Fees: PHP 500 processing fee.")],
    )

    module.main()
    output = capsys.readouterr().out

    assert "Thresholds:" in output
    assert "Question 1" in output
    assert "fees: similarity=0.900 status=supported" in output


def test_field_debug_prints_top_passages_and_checks(monkeypatch, capsys):
    path = Path(__file__).resolve().parents[1] / "eval" / "field_debug.py"
    spec = importlib.util.spec_from_file_location("field_debug", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    monkeypatch.setattr(module, "detect_language", lambda question, ui_language: {"language": "ceb"})
    monkeypatch.setattr(module, "get_services", lambda: [dict(SERVICE, required_fields=["fees"])])
    monkeypatch.setattr(
        module,
        "map_question",
        lambda question, language, services: {"service_id": "svc-1", "method": "keyword"},
    )
    monkeypatch.setattr(
        document_evidence.repository,
        "get_approved_documents_for_service",
        lambda service_id: [PUBLIC_DOCUMENT],
    )
    monkeypatch.setattr(
        document_evidence.repository,
        "get_document_fields_for_documents",
        lambda document_ids, service_id=None: {
            "doc-1": [
                {
                    "field_key": "fees",
                    "value": {
                        "en": {"amount": "₱500", "note": "Example only; not an official rate"}
                    },
                }
            ]
        },
    )
    monkeypatch.setattr(
        module,
        "retrieve_for_field",
        lambda service, field, top_k, **kwargs: [
            passage("Fees: PHP 500 processing fee.", 0.9),
            passage("Fees: PHP 600 processing fee.", 0.8),
        ],
    )

    module.main(["Unsa ang requirements sa business permit?", "--top-k", "2"])
    output = capsys.readouterr().out

    assert "mapped_service=svc-1" in output
    assert "fees: status=supported reason=ok passed_rank=1" in output
    assert "candidate=" in output and "₱500" in output
    assert "[1] similarity=0.900 section=Fees page=2" in output
    assert "checks=similarity_ok=P type_ok=P corroborated=P validity_ok=P" in output
    assert "[2] similarity=0.800" in output


def test_field_debug_preserves_structured_candidate_without_language_keys(monkeypatch, capsys):
    path = Path(__file__).resolve().parents[1] / "eval" / "field_debug.py"
    spec = importlib.util.spec_from_file_location("field_debug_structured", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    monkeypatch.setattr(module, "detect_language", lambda question, ui_language: {"language": "en"})
    monkeypatch.setattr(module, "get_services", lambda: [dict(SERVICE, required_fields=["office"])])
    monkeypatch.setattr(
        module,
        "map_question",
        lambda question, language, services: {"service_id": "svc-1", "method": "keyword"},
    )
    monkeypatch.setattr(
        document_evidence.repository,
        "get_approved_documents_for_service",
        lambda service_id: [PUBLIC_DOCUMENT],
    )
    monkeypatch.setattr(
        document_evidence.repository,
        "get_document_fields_for_documents",
        lambda document_ids, service_id=None: {
            "doc-1": [
                {
                    "field_key": "office",
                    "value": {"name": "City Health Office", "location": "Dapitan City"},
                }
            ]
        },
    )
    monkeypatch.setattr(
        module,
        "retrieve_for_field",
        lambda service, field, top_k, **kwargs: [passage("Office: City Health Office")],
    )

    module.main(["Where is the sanitary permit office?"])
    output = capsys.readouterr().out

    assert "office: status=supported reason=ok" in output
    assert "City Health Office" in output
