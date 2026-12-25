from datetime import date

from app.admin.repository.plan import build_plan, display_title

TODAY = date(2026, 11, 19)
LIVE = {"id": "live-1", "label": "v2.3", "major": 2, "minor": 3, "passages": 6840, "sources": 112}


def candidate(
    document_id,
    *,
    title="Business Permit Applicant Guide",
    service="svc-1",
    category="applicant_guide",
    replaces=None,
    wizard=5,
    validity="2027-12-31",
    updated="2026-11-18T09:00:00+00:00",
    passages=64,
    unembedded=False,
    index_status="completed",
    fingerprint="fp-1",
    run_fingerprint="fp-1",
    is_stub=False,
):
    return {
        "id": document_id,
        "title": title,
        "service_id": service,
        "doc_category": category,
        "replaces_document_id": replaces,
        "wizard_step": wizard,
        "validity_until": validity,
        "updated_at": updated,
        "passages": passages,
        "has_unembedded_chunks": unembedded,
        "current_fingerprint": fingerprint,
        "latest_index_run": (
            {
                "status": index_status,
                "fingerprint": run_fingerprint,
                "is_stub": is_stub,
            }
            if index_status is not None
            else None
        ),
    }


def published(document_id, *, service="svc-1", category="applicant_guide", title="Old Guide", passages=48):
    return {
        "id": document_id,
        "title": title,
        "service_id": service,
        "doc_category": category,
        "published_at": "2026-11-01T00:00:00+00:00",
        "passages": passages,
    }


def plan_for(candidates, published_docs=None, live=LIVE, counts=None, app_env="production"):
    counts = counts if counts is not None else {}
    for document in list(candidates) + list(published_docs or []):
        counts.setdefault(document["id"], document.get("passages", 0))
    return build_plan(live, candidates, published_docs or [], counts, TODAY, app_env)


def test_display_title_converts_trailing_version_marker():
    assert display_title("Business Permit Applicant Guide v2") == "Business Permit Applicant Guide · v2"
    assert display_title("City health services") == "City health services"
    assert display_title("Guide v2 updated") == "Guide v2 updated"


def test_validity_ended_blocks_candidate():
    plan = plan_for([candidate("a", validity="2026-11-18")])
    assert plan["items"][0]["blockers"] == [
        {"code": "validity_ended", "message": "Its validity period has ended."}
    ]
    assert plan["ready_count"] == 0
    assert plan["next"] is None


def test_no_passages_blocks_candidate():
    plan = plan_for([candidate("a", passages=0)])
    assert "no_passages" in [block["code"] for block in plan["items"][0]["blockers"]]


def test_embeddings_missing_blocks_only_wizard_documents():
    blocked = plan_for([candidate("a", unembedded=True)])
    seeded = plan_for([candidate("b", wizard=None, unembedded=True)])
    assert "embeddings_missing" in [block["code"] for block in blocked["items"][0]["blockers"]]
    assert not [block for block in seeded["items"][0]["blockers"] if block["code"] == "embeddings_missing"]


def test_stub_embeddings_blocked_outside_development():
    production = plan_for([candidate("a", is_stub=True)], app_env="production")
    development = plan_for([candidate("a", is_stub=True)], app_env="development")
    codes = [block["code"] for block in production["items"][0]["blockers"]]
    assert "stub_embeddings" in codes
    assert "stub_embeddings" not in [block["code"] for block in development["items"][0]["blockers"]]


def test_index_not_fresh_blocks_running_and_mismatched_runs():
    running = plan_for([candidate("a", index_status="running")])
    mismatch = plan_for([candidate("b", run_fingerprint="other")])
    missing = plan_for([candidate("c", index_status=None)])
    for result in (running, mismatch, missing):
        assert "index_not_fresh" in [block["code"] for block in result["items"][0]["blockers"]]


def test_index_integrity_failure_blocks_candidate():
    document = candidate("a")
    document["latest_index_run"]["integrity"] = {"ok": False, "checks": []}
    plan = plan_for([document])
    assert [block["code"] for block in plan["items"][0]["blockers"]] == ["index_integrity"]
    assert plan["items"][0]["blockers"][0]["message"] == (
        "Its index failed integrity checks. Prepare it again."
    )


def test_successful_index_integrity_does_not_block_candidate():
    document = candidate("a")
    document["latest_index_run"]["integrity"] = {"ok": True, "checks": []}
    plan = plan_for([document])
    assert plan["items"][0]["blockers"] == []
    assert plan["ready_count"] == 1


def test_conflict_in_batch_blocks_both_candidates():
    plan = plan_for(
        [
            candidate("a", service="svc-1", category="applicant_guide"),
            candidate("b", service="svc-1", category="applicant_guide", title="Other Guide"),
        ]
    )
    assert plan["blocked_count"] == 2
    for item in plan["items"]:
        assert "conflict_in_batch" in [block["code"] for block in item["blockers"]]
        assert item["ready"] is False


def test_retire_set_uses_replaces_document_id():
    plan = plan_for(
        [candidate("new", replaces="old", service=None, category=None)],
        [published("old", service=None, category=None)],
    )
    item = plan["items"][0]
    assert item["kind"] == "replacement"
    assert [entry["id"] for entry in item["retired"]] == ["old"]
    assert item["retired_passages"] == 48
    assert plan["retired_passages"] == 48


def test_retire_set_uses_service_and_category():
    plan = plan_for(
        [candidate("new")],
        [published("old-1"), published("old-2", passages=12)],
    )
    item = plan["items"][0]
    assert item["kind"] == "replacement"
    assert [entry["id"] for entry in item["retired"]] == ["old-1", "old-2"]
    assert plan["retired_passages"] == 60


def test_no_retirement_when_category_is_null():
    plan = plan_for(
        [candidate("new", service="svc-1", category=None)],
        [published("old", service="svc-1", category=None)],
    )
    assert plan["items"][0]["kind"] == "new"
    assert plan["items"][0]["retired"] == []
    assert plan["new_sources"] == 1
    assert plan["retired_passages"] == 0


def test_next_label_and_counts():
    plan = plan_for([candidate("new")], [published("old")])
    assert plan["next"] == {"label": "v2.4", "passages": 6856, "sources": 112}
    assert plan["new_passages"] == 64
    assert plan["retired_passages"] == 48
    assert plan["replacements"] == 1
    assert plan["new_sources"] == 0


def test_next_label_v1_without_live_version():
    plan = plan_for([candidate("new")], live=None)
    assert plan["next"]["label"] == "v1.0"
    assert plan["next"]["passages"] == 64
    assert plan["next"]["sources"] == 1


def test_plan_token_stable_and_changes_with_items_or_live_version():
    first = plan_for([candidate("a"), candidate("b", service="svc-2", title="Health services")])
    second = plan_for([candidate("b", service="svc-2", title="Health services"), candidate("a")])
    assert first["plan_token"] == second["plan_token"]
    changed_item = plan_for(
        [candidate("a"), candidate("b", service="svc-2", title="Health services", updated="2026-11-19T00:00:00+00:00")]
    )
    changed_live = plan_for(
        [candidate("a"), candidate("b", service="svc-2", title="Health services")],
        live={**LIVE, "id": "live-2"},
    )
    assert changed_item["plan_token"] != first["plan_token"]
    assert changed_live["plan_token"] != first["plan_token"]


def test_blockers_are_reported_for_blocked_documents():
    plan = plan_for([candidate("a", validity="2026-11-18"), candidate("b")])
    assert plan["ready_count"] == 1
    assert plan["blocked_count"] == 1
    assert [item["id"] for item in plan["items"] if item["ready"]] == ["b"]
