import importlib.util
from pathlib import Path

from app.services import document_evidence, pipeline
from app.services.document_evidence import ServiceEvidence

ROOT = Path(__file__).resolve().parents[1]


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def install_repository(monkeypatch, documents, rows):
    monkeypatch.setattr(
        document_evidence.repository,
        "get_approved_documents_for_service",
        lambda service_id: documents,
    )
    monkeypatch.setattr(
        document_evidence.repository,
        "get_document_fields_for_documents",
        lambda document_ids, service_id=None: {"doc-2": rows},
    )


def test_shared_selection_uses_latest_published_document(monkeypatch):
    documents = [
        {"id": "doc-1", "published_at": "2026-01-01", "title": "Older"},
        {"id": "doc-2", "published_at": "2026-02-01", "title": "Current"},
    ]
    install_repository(monkeypatch, documents, [])

    evidence = document_evidence.select_service_evidence("svc-1")

    assert evidence.document_id == "doc-2"
    assert evidence.document["title"] == "Current"


def test_shared_candidates_preserve_structured_values_and_skip_empty_language_maps(monkeypatch):
    install_repository(
        monkeypatch,
        [{"id": "doc-2", "published_at": "2026-02-01"}],
        [
            {"field_key": "requirements", "value": ["Valid ID", "Application form"]},
            {"field_key": "office", "value": {"name": "City Health Office", "location": "City Hall"}},
            {"field_key": "fees", "value": {"amount": "PHP 500", "note": ""}},
            {"field_key": "processing_time", "value": {"en": "", "fil": "3 ka adlaw"}},
            {"field_key": "conditions", "value": {"en": "Bring originals"}},
        ],
    )

    evidence = document_evidence.select_service_evidence("svc-1")

    assert evidence.candidates["requirements"] == ["Valid ID", "Application form"]
    assert evidence.candidates["office"] == {
        "name": "City Health Office",
        "location": "City Hall",
    }
    assert evidence.candidates["fees"] == {"amount": "PHP 500", "note": ""}
    assert "processing_time" not in evidence.candidates
    assert evidence.candidates["conditions"] == "Bring originals"
    assert set(evidence.rows) == set(evidence.candidates)


def test_pipeline_candidates_use_shared_selection(monkeypatch):
    evidence = ServiceEvidence(
        {"id": "doc-2"},
        "doc-2",
        {"office": {"name": "City Health Office"}},
        {"office": {"field_key": "office"}},
    )
    monkeypatch.setattr(
        pipeline,
        "select_service_evidence",
        lambda service_id, documents=None: evidence,
    )

    candidates, rows, document_id = pipeline._candidate_values([], "svc-1")

    assert candidates == evidence.candidates
    assert rows == evidence.rows
    assert document_id == "doc-2"


def test_field_debug_candidates_use_shared_selection(monkeypatch):
    module = load_module(ROOT / "eval" / "field_debug.py", "field_debug_shared")
    monkeypatch.setattr(
        module,
        "select_service_evidence",
        lambda service_id: ServiceEvidence(
            {"id": "doc-2"}, "doc-2", {"fees": {"amount": "PHP 500"}}, {}
        ),
    )

    assert module._candidate_values("svc-1") == {"fees": {"amount": "PHP 500"}}


def test_answerability_check_uses_shared_document_and_candidates(monkeypatch, capsys):
    module = load_module(
        ROOT / "scripts" / "check_service_answerability.py",
        "check_service_answerability_shared",
    )
    monkeypatch.setattr(
        module,
        "select_service_evidence",
        lambda service_id: ServiceEvidence(
            {"id": "doc-2", "title": "Sanitary Permit Guide"},
            "doc-2",
            {"fees": {"amount": "PHP 150"}},
            {},
        ),
    )
    monkeypatch.setattr(
        module.repository,
        "get_services",
        lambda: [
            {
                "id": "svc-1",
                "name": "Sanitary Permit",
                "name_i18n": {"en": "Sanitary Permit"},
                "required_fields": ["fees"],
            }
        ],
    )
    monkeypatch.setattr(module.repository, "count_approved_chunks", lambda service_id: 1)
    monkeypatch.setattr(module.repository, "count_embedded_chunks_for_service", lambda service_id: 1)
    monkeypatch.setattr(module, "retrieve_for_field", lambda *args, **kwargs: [{}])
    monkeypatch.setattr(
        module,
        "assess_field",
        lambda field, passages, candidate: {"status": "supported", "reason": "ok"},
    )

    assert module.check_service("Sanitary Permit") == 0
    output = capsys.readouterr().out
    assert "Sanitary Permit Guide (doc-2)" in output
    assert "fees" in output and "PHP 150" in output


def test_answerability_check_reports_unavailable_vectors(monkeypatch, capsys):
    module = load_module(
        ROOT / "scripts" / "check_service_answerability.py",
        "check_service_answerability_vectors",
    )
    monkeypatch.setattr(
        module,
        "select_service_evidence",
        lambda service_id: ServiceEvidence(
            {"id": "doc-2", "title": "Sanitary Permit Guide"},
            "doc-2",
            {"fees": {"amount": "PHP 150"}},
            {},
        ),
    )
    monkeypatch.setattr(
        module.repository,
        "get_services",
        lambda: [
            {
                "id": "svc-1",
                "name": "Sanitary Permit",
                "name_i18n": {"en": "Sanitary Permit"},
                "required_fields": ["fees"],
            }
        ],
    )
    monkeypatch.setattr(module.repository, "count_approved_chunks", lambda service_id: 1)
    monkeypatch.setattr(
        module.repository,
        "count_embedded_chunks_for_service",
        lambda service_id: None,
    )
    monkeypatch.setattr(module, "retrieve_for_field", lambda *args, **kwargs: [{}])
    monkeypatch.setattr(
        module,
        "assess_field",
        lambda field, passages, candidate: {"status": "supported", "reason": "ok"},
    )

    assert module.check_service("Sanitary Permit") == 0
    assert "Vectors: unavailable" in capsys.readouterr().out
