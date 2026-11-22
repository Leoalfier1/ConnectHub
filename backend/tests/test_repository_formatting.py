from app.admin.repository.formatting import (
    banner_body,
    banner_label,
    dialog_lines,
    publication_summary,
    success_body,
    version_summary,
)


def plan_item(item_id, *, title="Business Permit Applicant Guide v2", category="applicant_guide", kind="new", passages=64, retired_passages=0, retired=None):
    return {
        "id": item_id,
        "title": title,
        "display_title": title.replace(" v", " · v"),
        "doc_category": category,
        "kind": kind,
        "new_passages": passages,
        "retired": retired or [],
        "retired_passages": retired_passages,
    }


def make_plan(items, *, ready_count=None, new_passages=None, retired_passages=None, next_plan=None):
    return {
        "items": items,
        "ready_count": ready_count if ready_count is not None else len(items),
        "new_passages": new_passages if new_passages is not None else sum(item["new_passages"] for item in items),
        "retired_passages": retired_passages if retired_passages is not None else sum(item["retired_passages"] for item in items),
        "next": next_plan or {"label": "v2.4", "passages": 6856, "sources": 111},
    }


def test_banner_label_variants():
    assert banner_label(make_plan([plan_item("a", kind="replacement")])) == "1 approved replacement ready"
    assert banner_label(make_plan([plan_item("a", kind="replacement"), plan_item("b", kind="replacement")])) == "2 approved replacements ready"
    assert banner_label(make_plan([plan_item("a")])) == "1 approved source ready"
    assert banner_label(make_plan([plan_item("a"), plan_item("b", title="City health services")])) == "2 approved sources ready"
    mixed = make_plan([plan_item("a", kind="replacement"), plan_item("b")], ready_count=2)
    assert banner_label(mixed) == "2 approved updates ready"


def test_banner_body_one_replacement_singular_and_plural():
    plan = make_plan([plan_item("a", kind="replacement", passages=1, retired_passages=1)])
    assert banner_body(plan) == (
        "1 new passage is staged; 1 older passage will be retired. "
        "The public repository still uses the previous guide."
    )
    plan = make_plan([plan_item("a", kind="replacement", passages=1_024, retired_passages=48)])
    assert banner_body(plan) == (
        "1,024 new passages are staged; 48 older passages will be retired. "
        "The public repository still uses the previous guide."
    )


def test_banner_body_multiple_with_retirements():
    plan = make_plan(
        [
            plan_item("a", kind="replacement", retired_passages=48),
            plan_item("b", kind="new"),
        ],
        new_passages=70,
        retired_passages=48,
    )
    assert banner_body(plan) == (
        "70 new passages are staged; 48 older passages will be retired. "
        "The public repository still uses the current versions."
    )


def test_banner_body_only_new_sources():
    assert banner_body(make_plan([plan_item("a", passages=64)])) == (
        "64 new passages are staged. The public repository does not include this source yet."
    )
    assert banner_body(make_plan([plan_item("a", passages=1), plan_item("b", passages=1, title="Health services")])) == (
        "2 new passages are staged. The public repository does not include these sources yet."
    )


def test_dialog_lines_variants():
    replacement = make_plan(
        [plan_item("a", kind="replacement", retired_passages=48)],
        new_passages=64,
        retired_passages=48,
        next_plan={"label": "v2.4", "passages": 6856, "sources": 111},
    )
    assert dialog_lines(replacement) == (
        "1 approved replacement · 64 new / 48 retired passages",
        "111 approved sources · 6,856 total passages",
    )
    mixed = make_plan(
        [plan_item("a", kind="replacement", retired_passages=48), plan_item("b")],
        new_passages=70,
        retired_passages=48,
    )
    assert dialog_lines(mixed)[0] == "1 approved replacement, 1 new source · 70 new / 48 retired passages"
    new_only = make_plan([plan_item("a", passages=64)], new_passages=64, retired_passages=0)
    assert dialog_lines(new_only)[0] == "1 new source · 64 new passages"
    assert dialog_lines(new_only)[1] == "111 approved sources · 6,856 total passages"


def test_version_summary_variants():
    assert version_summary([{"title": "Business Permit Applicant Guide v2", "doc_category": "applicant_guide"}]) == "Applicant guide v2 published"
    assert version_summary([{"title": "Business Permit Applicant Guide", "doc_category": "applicant_guide"}]) == "Business Permit Applicant Guide published"
    assert version_summary([{"title": "Permit fee schedule v3", "doc_category": "fee_schedule"}]) == "Fee schedule v3 published"
    assert version_summary([{"title": "Other source v3", "doc_category": "other"}]) == "Other source v3 published"
    assert version_summary([{"title": "a"}, {"title": "b"}]) == "2 sources published"


def test_publication_summary_variants():
    assert publication_summary(64, 0, 1) == "64 new / 0 retired passages; 1 source"
    assert publication_summary(1_024, 48, 111) == "1,024 new / 48 retired passages; 111 sources"


def test_success_body_single_replacements():
    guide = [{"title": "Guide v2", "doc_category": "applicant_guide", "action": "replaced", "passages": 64}]
    version = {"new_passages": 64, "retired_passages": 48}
    assert success_body(version, guide) == (
        "The approved guide is now live. 64 new passages replace 48 retired passages; "
        "only the current guide grounds future answers."
    )
    source = [{"title": "Fee schedule v2", "doc_category": "fee_schedule", "action": "replaced", "passages": 1}]
    assert success_body({"new_passages": 1, "retired_passages": 1}, source) == (
        "The approved source is now live. 1 new passage replaces 1 retired passage; "
        "only the current source grounds future answers."
    )


def test_success_body_single_new_and_multiple():
    single = [{"title": "Health services", "doc_category": "service_guide", "action": "added", "passages": 1}]
    assert success_body({"new_passages": 1, "retired_passages": 0}, single) == (
        "The approved source is now live. 1 new passage was added."
    )
    multiple = [
        {"title": "one", "action": "added", "passages": 1},
        {"title": "two", "action": "replaced", "passages": 2},
        {"title": "old", "action": "retired", "passages": 1},
    ]
    assert success_body({"new_passages": 3, "retired_passages": 1}, multiple) == (
        "The approved sources are now live. 3 new passages were added and 1 older passage was retired."
    )


def test_success_body_falls_back_to_version_items():
    version = {
        "items": [
            {"title": "Guide", "doc_category": "applicant_guide", "action": "replaced", "passages": 10},
            {"title": "Old", "doc_category": "applicant_guide", "action": "retired", "passages": 5},
        ]
    }
    assert success_body(version, version["items"]) == (
        "The approved guide is now live. 10 new passages replace 5 retired passages; "
        "only the current guide grounds future answers."
    )
