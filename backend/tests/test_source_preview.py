import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import repository

DOCUMENT_ID = "11111111-1111-1111-1111-111111111111"
SERVICE_ID = "22222222-2222-2222-2222-222222222222"

DOCUMENT = {
    "id": DOCUMENT_ID,
    "service_id": SERVICE_ID,
    "title": "Business Permit Applicant Guide",
    "office": "Licensing & Permits Division",
    "status": "approved",
    "is_sample": True,
    "document_date": "2026-11-17",
    "effective_date": "2026-01-01",
    "validity_until": "2030-12-31",
    "description": "Sample content.",
    "published_at": "2026-11-17T09:00:00+08:00",
}

SERVICE = {
    "id": SERVICE_ID,
    "name": "Business permit",
    "name_i18n": {
        "en": "New business permit",
        "fil": "Bagong permit sa negosyo",
    },
}

FIELDS = [
    {
        "field_key": "requirements",
        "value": {
            "en": [
                "Completed application form",
                "Business registration certificate",
                "Barangay clearance",
                "Valid identification",
            ],
            "fil": [
                "Kumpletong application form",
                "Business registration certificate",
                "Barangay clearance para sa lokasyon ng negosyo",
                "Balidong ID ng aplikante",
            ],
        },
    },
    {
        "field_key": "office",
        "value": {"*": {"name": "Licensing & Permits Division", "location": "Dapitan City"}},
    },
    {
        "field_key": "fees",
        "value": {
            "en": {"amount": "₱500", "note": "Example only; not an official rate"},
            "fil": {"amount": "₱500", "note": "Halimbawa lamang; hindi opisyal na halaga"},
        },
    },
    {
        "field_key": "processing_time",
        "value": {
            "en": "3 working days after complete submission",
            "fil": "3 araw ng trabaho matapos makumpleto ang mga dokumento",
        },
    },
    {
        "field_key": "conditions",
        "value": {
            "en": "New sole proprietorship only; renewal excluded.",
            "fil": "Para lamang sa bagong sole proprietorship; hindi kasama ang renewal.",
        },
    },
]


@pytest.fixture(autouse=True)
def clear_preview_cache():
    repository.clear_repository_caches()
    yield
    repository.clear_repository_caches()


@pytest.fixture
def client():
    return TestClient(app)


def patch_repository(monkeypatch, document=None, fields=None, service=None, chunks=None):
    monkeypatch.setattr(repository, "get_document_by_id", lambda _: document)
    monkeypatch.setattr(repository, "get_document_fields", lambda _: fields or [])
    monkeypatch.setattr(repository, "get_service_by_id", lambda _: service)
    if chunks is None:
        def fail(*_args, **_kwargs):
            raise AssertionError("Preview must not read chunk text")
        monkeypatch.setattr(repository, "get_chunks_for_document", fail)
    else:
        monkeypatch.setattr(repository, "get_chunks_for_document", lambda _: chunks)


def test_preview_en_uses_document_date_and_field_values(client, monkeypatch):
    patch_repository(monkeypatch, DOCUMENT, FIELDS, SERVICE)

    response = client.get(f"/api/sources/{DOCUMENT_ID}/preview?lang=en")

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "id": DOCUMENT_ID,
        "title": "Business Permit Applicant Guide",
        "is_sample": True,
        "language": "en",
        "language_fallback": False,
        "office": {"name": "Licensing & Permits Division", "location": "Dapitan City"},
        "service_title": "New business permit",
        "requirements": [
            "Completed application form",
            "Business registration certificate",
            "Barangay clearance",
            "Valid identification",
        ],
        "fees": {"amount": "₱500", "note": "Example only; not an official rate"},
        "processing_time": "3 working days after complete submission",
        "conditions": "New sole proprietorship only; renewal excluded.",
        "issue_date": "2026-11-17",
        "valid_until": "2030-12-31",
    }


def test_preview_fil_has_no_fallback_and_ceb_falls_back_to_english(client, monkeypatch):
    patch_repository(monkeypatch, DOCUMENT, FIELDS, SERVICE)

    fil = client.get(f"/api/sources/{DOCUMENT_ID}/preview?lang=fil").json()
    ceb = client.get(f"/api/sources/{DOCUMENT_ID}/preview?lang=ceb").json()

    assert fil["language_fallback"] is False
    assert fil["service_title"] == "Bagong permit sa negosyo"
    assert fil["requirements"][0] == "Kumpletong application form"
    assert ceb["language_fallback"] is True
    assert ceb["service_title"] == "New business permit"
    assert ceb["requirements"][0] == "Completed application form"
    assert ceb["office"] == {"name": "Licensing & Permits Division", "location": "Dapitan City"}


def test_preview_never_invents_missing_fields(client, monkeypatch):
    fields = [row for row in FIELDS if row["field_key"] not in {"conditions", "fees"}]
    fields.append({"field_key": "fees", "value": {"en": {"amount": "", "note": ""}}})
    patch_repository(monkeypatch, DOCUMENT, fields, SERVICE)

    body = client.get(f"/api/sources/{DOCUMENT_ID}/preview?lang=en").json()

    assert body["conditions"] is None
    assert body["fees"] is None


def test_preview_office_falls_back_to_document_office_without_location(monkeypatch):
    document = dict(DOCUMENT)
    document["office"] = "City Hall"
    patch_repository(monkeypatch, document, [], None)

    preview = repository.get_document_preview(DOCUMENT_ID, "en")

    assert preview["office"] == {"name": "City Hall", "location": None}
    assert preview["service_title"] is None
    assert preview["requirements"] is None


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "draft"},
        {"status": "pending"},
        {"status": "approved", "published_at": None},
        {"status": "archived"},
        {"status": "approved", "validity_until": "2020-01-01"},
    ],
)
def test_unavailable_documents_return_404(client, monkeypatch, changes):
    document = dict(DOCUMENT)
    document.update(changes)
    document["id"] = str(uuid.uuid4())
    patch_repository(monkeypatch, document, FIELDS, SERVICE)

    response = client.get(f"/api/sources/{document['id']}/preview?lang=en")

    assert response.status_code == 404
    assert response.json() == {
        "detail": {"code": "source_not_found", "message": "This source is not available."}
    }


def test_unknown_and_malformed_ids_return_404(client, monkeypatch):
    patch_repository(monkeypatch, None, [], None)

    for document_id in ("33333333-3333-3333-3333-333333333333", "not-a-uuid"):
        response = client.get(f"/api/sources/{document_id}/preview")
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "source_not_found"


def test_preview_result_is_cached_and_cleared(monkeypatch):
    calls = {"documents": 0, "fields": 0, "services": 0}

    def document(_):
        calls["documents"] += 1
        return DOCUMENT

    def fields(_):
        calls["fields"] += 1
        return FIELDS

    def service(_):
        calls["services"] += 1
        return SERVICE

    monkeypatch.setattr(repository, "get_document_by_id", document)
    monkeypatch.setattr(repository, "get_document_fields", fields)
    monkeypatch.setattr(repository, "get_service_by_id", service)

    first = repository.get_document_preview(DOCUMENT_ID, "en")
    first["title"] = "mutated"
    second = repository.get_document_preview(DOCUMENT_ID, "en")

    assert second["title"] == "Business Permit Applicant Guide"
    assert calls == {"documents": 1, "fields": 1, "services": 1}

    repository.clear_repository_caches()
    repository.get_document_preview(DOCUMENT_ID, "en")
    assert calls == {"documents": 2, "fields": 2, "services": 2}


def test_clear_document_preview_cache_targets_one_document(monkeypatch):
    calls = {"documents": 0}
    other_id = "44444444-4444-4444-4444-444444444444"

    def document(document_id):
        calls["documents"] += 1
        return dict(DOCUMENT, id=document_id)

    monkeypatch.setattr(repository, "get_document_by_id", document)
    monkeypatch.setattr(repository, "get_document_fields", lambda _: FIELDS)
    monkeypatch.setattr(repository, "get_service_by_id", lambda _: SERVICE)

    repository.get_document_preview(DOCUMENT_ID, "en")
    repository.get_document_preview(other_id, "en")
    repository.clear_document_preview_cache(DOCUMENT_ID)

    repository.get_document_preview(DOCUMENT_ID, "en")
    assert calls["documents"] == 3
    repository.get_document_preview(other_id, "en")
    assert calls["documents"] == 3


def test_openapi_schema_has_new_shape_without_sections():
    schema = app.openapi()
    response = schema["components"]["schemas"]["SourcePreviewResponse"]

    assert "sections" not in response["properties"]
    assert set(response["properties"]) >= {
        "id",
        "title",
        "is_sample",
        "language",
        "language_fallback",
        "office",
        "service_title",
        "requirements",
        "fees",
        "processing_time",
        "conditions",
        "issue_date",
        "valid_until",
    }
