import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.admin import repository_admin, security
from app.admin.repository import audit as repository_audit
from app.admin.repository import service as repository_service
from app.admin.review import checks as review_checks
from app.admin.review import router as review_router
from app.admin.routers import auth as auth_router
from app.admin.routers import documents as documents_router
from app.main import app
from app.sarec import retrieval
from app.services import jobs, pipeline, repository as public_repository
from app.services.jobs import create_job, get_job

PROFILE = {
    "user_id": "11111111-1111-1111-1111-111111111111",
    "full_name": "Ana Reyes",
    "role": "administrator",
    "is_active": True,
}
CSRF = {"X-Requested-With": "ConnectHub-Admin"}
DOC_ID = "22222222-2222-2222-2222-222222222222"
OTHER_DOC_ID = "33333333-3333-3333-3333-333333333333"
OLD_DOC_ID = "44444444-4444-4444-4444-444444444444"
SERVICE_ID = "55555555-5555-5555-5555-555555555555"
UPDATED_AT = "2026-11-18T09:00:00+00:00"
PUBLISHED_AT = "2026-11-19T10:00:00+00:00"
CREATOR_ID = "99999999-9999-9999-9999-999999999999"

PASSAGE_CONTENT = (
    "Requirements: Valid ID, Application form. "
    "Office: Licensing Office, City Hall. "
    "Fees: PHP 500, Processing fee. "
    "Processing time: 3 working days. "
    "Conditions: Bring original and photocopy."
)

PUBLIC_SERVICE = {
    "id": SERVICE_ID,
    "name": "business_permit",
    "name_i18n": {
        "en": "Business Permit",
        "fil": "Permit sa Negosyo",
        "ceb": "Permit sa Negosyo",
    },
    "keywords": ["business permit", "permit"],
    "exclude_keywords": ["renew"],
    "required_fields": ["requirements", "office", "fees", "processing_time", "conditions"],
    "portal_name": "Business Portal",
    "portal_description_i18n": {"en": "Apply online.", "fil": "Mag-apply online.", "ceb": "Mag-apply online."},
    "portal_url": "https://example.test/permit",
    "portal_display_url": "example.test/permit",
    "referral_office_name": "Licensing Office",
    "referral_location": "Dapitan City, Zamboanga del Norte",
    "referral_guidance_i18n": {
        "en": "Ask the Licensing Office about current permit details.",
        "fil": "Magtanong sa Licensing Office tungkol sa kasalukuyang detalye ng permit.",
        "ceb": "Pangutan-a ang Licensing Office bahin sa kasamtangang detalye sa permit.",
    },
    "referral_directory_url": "https://example.test/directory",
    "referral_contact_url": "https://example.test/contact",
}


def review_document(**overrides):
    document = {
        "id": DOC_ID,
        "title": "Business Permit Applicant Guide v2",
        "doc_type": "pdf",
        "service_id": SERVICE_ID,
        "office": "Licensing Office",
        "office_code": "L&P",
        "doc_category": "application_guide",
        "replaces_document_id": None,
        "document_date": "2026-01-01",
        "effective_date": "2026-01-01",
        "validity_until": "2030-12-31",
        "source_url": "https://example.test/permit",
        "source_type": "upload",
        "status": "pending",
        "published_at": None,
        "is_sample": False,
        "page_count": 1,
        "file_path": "documents/business-permit.pdf",
        "created_by": CREATOR_ID,
        "created_at": "2026-01-01T08:00:00+00:00",
        "updated_at": UPDATED_AT,
        "wizard_step": 5,
        "service_fields": {
            "service_id": SERVICE_ID,
            "doc_category": "application_guide",
            "office_code": "L&P",
            "document_date": "2026-01-01",
            "valid_from": "2026-01-01",
            "valid_until": "2030-12-31",
            "source_url": "https://example.test/permit",
            "fees": "PHP 500",
            "processing_time": "3 working days",
            "requirements": ["Valid ID", "Application form"],
            "conditions": "Bring original and photocopy.",
            "office": "Licensing Office",
        },
    }
    document.update(overrides)
    return document


def candidate(document_id=OTHER_DOC_ID, **overrides):
    document = {
        "id": document_id,
        "title": "Other Business Permit Guide",
        "service_id": SERVICE_ID,
        "doc_category": "application_guide",
        "replaces_document_id": None,
        "status": "approved",
        "published_at": None,
        "wizard_step": 5,
        "validity_until": "2030-12-31",
        "updated_at": UPDATED_AT,
    }
    document.update(overrides)
    return document


def published_document(document_id=OLD_DOC_ID, **overrides):
    document = {
        "id": document_id,
        "title": "Old Business Permit Guide",
        "service_id": SERVICE_ID,
        "doc_category": "application_guide",
        "published_at": "2026-01-01T00:00:00+00:00",
    }
    document.update(overrides)
    return document


def chunk(document_id=DOC_ID, chunk_id="chunk-1", **overrides):
    item = {
        "id": chunk_id,
        "document_id": document_id,
        "position": 0,
        "section": "Requirements",
        "page_number": 1,
        "content": PASSAGE_CONTENT,
        "char_count": len(PASSAGE_CONTENT),
        "content_sha256": "a" * 64,
        "embedding": [0.0] * 1024,
    }
    item.update(overrides)
    return item


def index_run(**overrides):
    run = {
        "status": "completed",
        "is_stub": False,
        "embedding_dim": 1024,
        "embedding_dimensions": 1024,
        "chunk_count": 1,
        "fingerprint": "fp-v1",
        "completed_at": "2026-11-18T10:00:00+08:00",
    }
    run.update(overrides)
    return run


@pytest.fixture(autouse=True)
def state(monkeypatch):
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "c" * 48)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ADMIN_SESSION_HOURS", "8")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("APP_ENV", "development")
    security.reset_admin_security_state()

    state = {
        "document": review_document(),
        "chunks": {DOC_ID: [chunk()]},
        "runs": {DOC_ID: index_run()},
        "document_fields": {DOC_ID: []},
        "other_candidates": [],
        "published": [],
        "live": None,
        "counts": {"sources": 0, "passages": 0},
        "audit": [],
        "decide_calls": [],
        "cache_clears": [],
        "versions": [],
        "version_no": 0,
        "rpc_error": None,
    }

    def fake_audit(
        admin,
        action,
        *args,
        entity_type=None,
        entity_id=None,
        entity_title=None,
        summary=None,
        request=None,
        **kwargs,
    ):
        if args:
            entity_type = args[0] if len(args) > 0 else entity_type
            entity_id = args[1] if len(args) > 1 else entity_id
            entity_title = args[2] if len(args) > 2 else entity_title
            summary = args[3] if len(args) > 3 else summary
            request = args[4] if len(args) > 4 else request
        state["audit"].append(
            {
                "action": action,
                "entity_type": entity_type,
                "entity_id": str(entity_id) if entity_id else None,
                "entity_title": entity_title,
                "summary": summary,
                "request": request,
            }
        )

    def fake_decide(document_id, action, user_id, full_name, note, expected_updated_at, fields):
        state["decide_calls"].append(
            {
                "document_id": document_id,
                "action": action,
                "user_id": user_id,
                "full_name": full_name,
                "note": note,
                "expected_updated_at": expected_updated_at,
                "fields": fields,
            }
        )
        if state["rpc_error"] is not None:
            raise state["rpc_error"]
        if action != "approved":
            state["document"] = dict(state["document"], status=action)
            return {
                "status": action,
                "submission_no": 1,
                "published": False,
                "version_label": None,
                "published_at": None,
            }

        state["version_no"] += 1
        state["document_fields"][DOC_ID] = [
            {
                "id": f"field-{index}",
                "document_id": DOC_ID,
                "service_id": item.get("service_id"),
                "field_key": item.get("field_key"),
                "value": item.get("value"),
                "evidence_chunk_id": item.get("evidence_chunk_id"),
            }
            for index, item in enumerate(fields or [], start=1)
        ]
        state["document"] = dict(
            state["document"],
            status="approved",
            wizard_step=5,
        )
        return {
            "status": "approved",
            "submission_no": 1,
            "published": False,
            "version_label": None,
            "published_at": None,
            "publication": None,
        }

    monkeypatch.setattr(
        repository_admin,
        "authenticate_admin",
        lambda email, password: (
            {"id": PROFILE["user_id"], "email": email}
            if email == "ana@example.gov.ph" and password == "correct-password"
            else None
        ),
    )
    monkeypatch.setattr(repository_admin, "get_admin_profile", lambda user_id: dict(PROFILE))
    monkeypatch.setattr(repository_admin, "get_auth_user_email", lambda user_id: "ana@example.gov.ph")
    monkeypatch.setattr(repository_admin, "insert_audit_log", fake_audit)
    monkeypatch.setattr(
        repository_admin,
        "get_review_document",
        lambda document_id: dict(state["document"]) if document_id == DOC_ID else None,
    )
    monkeypatch.setattr(
        repository_admin,
        "get_admin_document_fields",
        lambda document_id: [dict(item) for item in state["document_fields"].get(document_id, [])],
    )
    monkeypatch.setattr(
        repository_admin,
        "get_document_chunks",
        lambda document_id: [dict(item) for item in state["chunks"].get(document_id, [])],
    )
    monkeypatch.setattr(
        repository_admin,
        "get_latest_index_run",
        lambda document_id: dict(state["runs"][document_id]) if document_id in state["runs"] else None,
    )
    monkeypatch.setattr(
        repository_admin,
        "get_live_repository_version",
        lambda: dict(state["live"]) if state["live"] is not None else None,
    )
    monkeypatch.setattr(repository_admin, "get_repository_counts", lambda today: dict(state["counts"]))

    def plan_documents():
        return (
            [dict(item) for item in state["other_candidates"]],
            [dict(item) for item in state["published"]],
        )

    def repository_chunks(document_ids):
        chunks = {
            str(document_id): [
                dict(item) for item in state["chunks"].get(str(document_id), [])
            ]
            for document_id in document_ids
        }
        missing = {
            document_id
            for document_id, rows in chunks.items()
            if any(item.get("embedding") is None for item in rows)
        }
        return chunks, missing

    monkeypatch.setattr(repository_admin, "get_repository_plan_documents", plan_documents)
    monkeypatch.setattr(repository_admin, "get_repository_chunks", repository_chunks)
    monkeypatch.setattr(repository_admin, "get_source_extraction", lambda document_id: None)
    monkeypatch.setattr(repository_admin, "get_document_clean_text", lambda document_id: None)
    monkeypatch.setattr(
        repository_admin,
        "get_repository_index_runs",
        lambda document_ids: {
            str(document_id): dict(state["runs"][str(document_id)])
            for document_id in document_ids
            if str(document_id) in state["runs"]
        },
    )
    monkeypatch.setattr(repository_admin, "decide_document_review", fake_decide)
    def _freshness(document, chunks, *, extraction=None, index_run=None, clean_text_sha256=None):
        stored = str((index_run or {}).get("fingerprint") or "")
        stale = bool(index_run) and stored != "fp-v1"
        return {
            "fingerprint": "fp-v1",
            "index_fingerprint": stored or None,
            "fresh": bool(index_run) and not stale,
            "stale": stale,
            "stale_components": ["metadata:title"] if stale else [],
            "clean_text_stale": False,
            "expected_payload": {},
            "index_payload": {},
        }

    monkeypatch.setattr(repository_service, "evaluate_index_freshness", _freshness)
    monkeypatch.setattr(review_checks, "evaluate_index_freshness", _freshness)
    monkeypatch.setattr(repository_audit, "write_audit", fake_audit)
    monkeypatch.setattr(review_router, "write_audit", fake_audit)
    monkeypatch.setattr(auth_router, "write_audit", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        public_repository,
        "clear_repository_caches",
        lambda: state["cache_clears"].append(True),
    )
    return state


@pytest.fixture
def client():
    return TestClient(app, base_url="http://testserver")


def login(client):
    response = client.post(
        "/api/admin/auth/login",
        json={"email": "ana@example.gov.ph", "password": "correct-password"},
        headers=CSRF,
    )
    assert response.status_code == 200
    return response


def decide(client, action="approved", **overrides):
    payload = {
        "action": action,
        "note": None,
        "expected_updated_at": UPDATED_AT,
    }
    payload.update(overrides)
    return client.post(f"/api/admin/review/{DOC_ID}/decide", json=payload, headers=CSRF)


def audit_actions(state):
    return [item["action"] for item in state["audit"]]


def assert_blocked(state, client, message):
    login(client)
    response = decide(client)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "checks_failed"
    assert message in detail["message"]
    assert any(message == value for value in (detail.get("fields") or {}).values())
    assert state["document"]["status"] == "pending"
    assert state["document"].get("published_at") is None
    assert state["decide_calls"] == []
    assert state["versions"] == []
    assert state["cache_clears"] == []


def test_approval_does_not_publish(client, state):
    login(client)
    response = decide(client)

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "approved"
    assert payload["published"] is False
    assert payload["version_label"] is None
    assert payload["published_at"] is None
    assert state["document"]["status"] == "approved"
    assert state["document"]["published_at"] is None
    assert state["decide_calls"][0]["action"] == "approved"
    assert state["versions"] == []
    assert state["cache_clears"] == []
    assert audit_actions(state) == ["document_approved"]


def test_approval_writes_all_review_fields_without_explicit_payload(client, state):
    login(client)
    response = decide(client)

    assert response.status_code == 200
    keys = {row["field_key"] for row in state["document_fields"][DOC_ID]}
    assert keys == {
        "requirements",
        "office",
        "fees",
        "processing_time",
        "conditions",
    }
    assert all(row["service_id"] == SERVICE_ID for row in state["document_fields"][DOC_ID])
    assert {
        (
            item["field_key"],
            json.dumps(item["value"], sort_keys=True, default=str),
            item["evidence_chunk_id"],
        )
        for item in state["decide_calls"][0]["fields"]
    } == {
        (
            row["field_key"],
            json.dumps(row["value"], sort_keys=True, default=str),
            row["evidence_chunk_id"],
        )
        for row in state["document_fields"][DOC_ID]
    }


def test_expired_validity_blocks_approval(client, state):
    state["document"]["validity_until"] = "2020-01-01"
    state["document"]["service_fields"]["valid_until"] = "2020-01-01"
    assert_blocked(state, client, "Its validity period has ended.")


def test_no_passages_blocks_approval(client, state):
    state["chunks"][DOC_ID] = []
    state["runs"][DOC_ID]["chunk_count"] = 0
    assert_blocked(state, client, "It has no evidence passages.")


def test_missing_vectors_block_approval(client, state):
    state["chunks"][DOC_ID][0]["embedding"] = None
    assert_blocked(state, client, "Some passages have no vectors. Prepare them again.")


def test_stub_embeddings_block_approval_outside_development(client, state, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    state["runs"][DOC_ID]["is_stub"] = True
    assert_blocked(state, client, "Development test vectors cannot be published.")


def test_stale_index_blocks_approval(client, state):
    state["runs"][DOC_ID]["fingerprint"] = "old-fingerprint"
    assert_blocked(state, client, "Its passages are out of date. Prepare them again.")


def test_conflicting_waiting_document_blocks_approval(client, state):
    state["other_candidates"] = [candidate()]
    state["chunks"][OTHER_DOC_ID] = [chunk(OTHER_DOC_ID, "chunk-other")]
    state["runs"][OTHER_DOC_ID] = index_run()
    assert_blocked(
        state,
        client,
        "Another approved document for the same service and category is also waiting. Archive or send back one of them.",
    )


def test_database_failure_during_approval_leaves_document_pending(client, state):
    state["rpc_error"] = RuntimeError("connection reset")
    login(client)
    response = decide(client)

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "database_unavailable"
    assert state["document"]["status"] == "pending"
    assert state["document"]["published_at"] is None
    assert state["versions"] == []
    assert audit_actions(state) == []
    assert state["cache_clears"] == []


def test_approval_does_not_retire_previous_source(client, state):
    state["published"] = [published_document()]
    state["chunks"][OLD_DOC_ID] = [chunk(OLD_DOC_ID, "chunk-old")]
    state["live"] = {
        "id": "live-1",
        "label": "v1.1",
        "major": 1,
        "minor": 1,
        "passages": 1,
        "sources": 1,
        "published_at": "2026-11-01T00:00:00+00:00",
    }
    state["version_no"] = 1

    login(client)
    response = decide(client)

    assert response.status_code == 200
    assert response.json()["published"] is False
    assert response.json()["version_label"] is None
    assert state["versions"] == []
    assert [item["id"] for item in state["published"]] == [OLD_DOC_ID]
    assert audit_actions(state) == ["document_approved"]


def test_archive_keeps_publication_timestamp(client, state, monkeypatch):
    login(client)
    state["document"] = dict(state["document"], status="approved", published_at=PUBLISHED_AT)

    monkeypatch.setattr(
        repository_admin,
        "get_admin_document_record",
        lambda document_id: dict(state["document"]) if document_id == DOC_ID else None,
    )

    def set_status(document_id, status):
        state["document"] = dict(state["document"], status=status)
        return dict(state["document"])

    monkeypatch.setattr(repository_admin, "set_admin_document_status", set_status)
    monkeypatch.setattr(
        repository_admin,
        "get_admin_document_detail",
        lambda document_id: dict(state["document"]) if document_id == DOC_ID else None,
    )
    monkeypatch.setattr(documents_router, "write_audit", lambda *args, **kwargs: None)
    monkeypatch.setattr(documents_router.service_repository, "clear_service_evidence_cache", lambda service_id: None)

    response = client.post(f"/api/admin/documents/{DOC_ID}/archive", headers=CSRF)

    assert response.status_code == 200
    assert state["document"]["status"] == "archived"
    assert state["document"]["published_at"] == PUBLISHED_AT


class FakeFieldEmbedder:
    def embed(self, query):
        return [float(len(query))]


async def generate(job):
    await pipeline.understand_question(job)
    current = await get_job(job.id)
    await pipeline.find_service(current)
    current = await get_job(job.id)
    await pipeline.check_evidence(current)
    current = await get_job(job.id)
    await pipeline.prepare_answer(current)
    return (await get_job(job.id)).result


def test_public_pipeline_requires_publication(client, state, monkeypatch):
    login(client)
    assert decide(client).status_code == 200

    def current_public_document():
        return dict(state["document"], description={"en": "Official requirements."})

    fields = [
        {
            "id": "field-1",
            "document_id": DOC_ID,
            "field_key": "requirements",
            "value": {"en": ["Valid ID", "Application form"], "fil": ["Balidong ID"], "ceb": ["Balidong ID"]},
            "evidence_chunk_id": "chunk-1",
        },
        {
            "document_id": DOC_ID,
            "field_key": "office",
            "value": {"en": {"name": "Licensing Office", "location": "City Hall"}},
            "evidence_chunk_id": "chunk-1",
        },
        {
            "document_id": DOC_ID,
            "field_key": "fees",
            "value": {"en": {"amount": "PHP 500", "note": "Processing fee"}},
            "evidence_chunk_id": "chunk-1",
        },
        {
            "document_id": DOC_ID,
            "field_key": "processing_time",
            "value": {"en": "3 working days"},
            "evidence_chunk_id": "chunk-1",
        },
        {
            "document_id": DOC_ID,
            "field_key": "conditions",
            "value": {"en": "Bring original and photocopy."},
            "evidence_chunk_id": "chunk-1",
        },
    ]
    monkeypatch.setattr(pipeline.repository, "get_services", lambda: [PUBLIC_SERVICE])
    monkeypatch.setattr(
        pipeline.repository,
        "get_service_by_id",
        lambda service_id: PUBLIC_SERVICE if service_id == SERVICE_ID else None,
    )
    monkeypatch.setattr(
        pipeline.repository, "get_documents_for_service", lambda service_id: [current_public_document()]
    )
    monkeypatch.setattr(pipeline.repository, "get_chunks_for_document", lambda document_id: state["chunks"][document_id])
    monkeypatch.setattr(
        pipeline.repository,
        "get_chunks_for_documents",
        lambda document_ids: {str(document_id): state["chunks"][str(document_id)] for document_id in document_ids},
    )
    monkeypatch.setattr(pipeline.repository, "count_embedded_chunks_for_service", lambda service_id: 1)
    monkeypatch.setattr(
        pipeline.repository,
        "get_document_fields_for_documents",
        lambda document_ids, service_id=None: {
            str(document_id): [dict(field) for field in fields] for document_id in document_ids
        },
    )
    monkeypatch.setattr(
        pipeline.repository,
        "get_document_by_id",
        lambda document_id: current_public_document() if document_id == DOC_ID else None,
    )
    monkeypatch.setattr(retrieval, "get_query_embedder", lambda: FakeFieldEmbedder())
    monkeypatch.setattr(
        retrieval.default_repository,
        "search_field_chunks",
        lambda service_id, query_vector, top_k: [
            {
                "id": "chunk-1",
                "document_id": DOC_ID,
                "document_title": current_public_document()["title"],
                "content": PASSAGE_CONTENT,
                "section": "Requirements",
                "page_number": 1,
                "similarity": 0.99,
            }
        ],
    )
    monkeypatch.setattr(pipeline, "STEP_MIN_MS", 0)

    question = "Unsa ang requirements sa business permit?"

    def run_pipeline():
        jobs._jobs.clear()
        jobs._idempotency.clear()
        job = asyncio.run(create_job(question, "ceb", "approval-test"))
        return asyncio.run(generate(job))

    unpublished = run_pipeline()
    assert unpublished["status"] != "sufficient"
    assert unpublished["reason_code"] == "not_published"

    state["document"] = dict(state["document"], published_at=PUBLISHED_AT)
    published = run_pipeline()
    assert published["status"] == "sufficient"
    assert published["service"]["id"] == SERVICE_ID
    assert "Balidong ID" in published["answer"]["requirements"]
    assert published["sources"][0]["id"] == DOC_ID
