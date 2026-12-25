import hashlib
import json
import re
from datetime import date, datetime

BLOCKER_MESSAGES = {
    "validity_ended": "Its validity period has ended.",
    "no_passages": "It has no evidence passages.",
    "embeddings_missing": "Some passages have no vectors. Prepare them again.",
    "stub_embeddings": "Development test vectors cannot be published.",
    "index_not_fresh": "Its passages are out of date. Prepare them again.",
    "index_integrity": "Its index failed integrity checks. Prepare it again.",
    "conflict_in_batch": "Another approved document for the same service and category is also waiting. Archive or send back one of them.",
}
BLOCKER_ORDER = tuple(BLOCKER_MESSAGES)
V_TAG_PATTERN = re.compile(r"\s+v(\d+)$")
VERSION_LABEL_PATTERN = re.compile(r"^v(\d+)\.(\d+)$")


def display_title(title: object) -> str:
    text = str(title or "")
    return V_TAG_PATTERN.sub(lambda match: f" · v{match.group(1)}", text)


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "")[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _passages(document: dict, passage_counts: dict) -> int:
    document_id = str(document.get("id") or "")
    value = passage_counts.get(document_id, document.get("passages", 0))
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _blockers(
    document: dict,
    passage_counts: dict,
    today: date,
    app_env: str,
) -> list[dict]:
    codes: set[str] = set()
    validity = _as_date(document.get("validity_until"))
    if validity is not None and validity < today:
        codes.add("validity_ended")
    if _passages(document, passage_counts) == 0:
        codes.add("no_passages")
    has_unembedded = bool(
        document.get("has_unembedded_chunks", document.get("has_unembedded", False))
    )
    if document.get("wizard_step") is not None and has_unembedded:
        codes.add("embeddings_missing")
    index_run = document.get("latest_index_run", document.get("index_run"))
    if not isinstance(index_run, dict):
        index_run = None
    if index_run is not None and bool(index_run.get("is_stub")) and app_env.strip().lower() != "development":
        codes.add("stub_embeddings")
    current_fingerprint = str(document.get("current_fingerprint") or "")
    if (
        index_run is None
        or str(index_run.get("status") or "") != "completed"
        or not current_fingerprint
        or str(index_run.get("fingerprint") or "") != current_fingerprint
    ):
        codes.add("index_not_fresh")
    integrity = index_run.get("integrity") if index_run is not None else None
    if isinstance(integrity, dict) and integrity.get("ok") is False:
        codes.add("index_integrity")
    blockers = []
    for code in BLOCKER_ORDER:
        if code not in codes:
            continue
        item = {"code": code, "message": BLOCKER_MESSAGES[code]}
        if code == "index_not_fresh":
            components = document.get("stale_components") or []
            if components:
                item["components"] = list(components)
        blockers.append(item)
    return blockers


def _next_label(live_version: dict | None) -> str:
    if not isinstance(live_version, dict):
        return "v1.0"
    major = live_version.get("major")
    minor = live_version.get("minor")
    if major is None or minor is None:
        match = VERSION_LABEL_PATTERN.match(str(live_version.get("label") or ""))
        if match is None:
            return "v1.0"
        major, minor = match.group(1), match.group(2)
    try:
        return f"v{int(major)}.{int(minor) + 1}"
    except (TypeError, ValueError):
        return "v1.0"


def _plan_token(live_version: dict | None, ready_items: list[dict]) -> str:
    live_id = str(live_version.get("id") or "") if isinstance(live_version, dict) else None
    payload = {
        "live_version_id": live_id,
        "items": sorted(
            [
                {"id": str(item["id"]), "updated_at": str(item.get("updated_at") or "")}
                for item in ready_items
            ],
            key=lambda item: item["id"],
        ),
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _retired_for(document: dict, published_docs: list[dict], passage_counts: dict) -> list[dict]:
    document_id = str(document.get("id") or "")
    service_id = document.get("service_id")
    doc_category = document.get("doc_category")
    replaces_id = str(document.get("replaces_document_id") or "")
    retired: list[dict] = []
    seen: set[str] = set()
    for published in published_docs:
        published_id = str(published.get("id") or "")
        if not published_id or published_id == document_id or published_id in seen:
            continue
        same_reference = bool(replaces_id) and published_id == replaces_id
        matching_pair = bool(
            service_id
            and doc_category
            and published.get("service_id")
            and published.get("doc_category")
            and str(published["service_id"]) == str(service_id)
            and str(published["doc_category"]) == str(doc_category)
        )
        if same_reference or matching_pair:
            seen.add(published_id)
            retired.append(
                {
                    "id": published_id,
                    "title": str(published.get("title") or ""),
                    "display_title": display_title(published.get("title")),
                    "passages": _passages(published, passage_counts),
                }
            )
    return retired


def build_plan(
    live_version: dict | None,
    approved_unpublished_docs: list[dict],
    published_docs: list[dict],
    passage_counts: dict,
    today: date,
    app_env: str = "production",
) -> dict:
    items: list[dict] = []
    for document in approved_unpublished_docs:
        blockers = _blockers(document, passage_counts, today, app_env)
        items.append(
            {
                "id": str(document.get("id") or ""),
                "title": str(document.get("title") or ""),
                "display_title": display_title(document.get("title")),
                "doc_category": str(document.get("doc_category") or "") or None,
                "service_id": str(document.get("service_id") or "") or None,
                "replaces_document_id": str(document.get("replaces_document_id") or "") or None,
                "kind": "new",
                "new_passages": _passages(document, passage_counts),
                "retired": [],
                "retired_passages": 0,
                "ready": not blockers,
                "blockers": blockers,
                "updated_at": str(document.get("updated_at") or ""),
            }
        )

    provisional_ids = {item["id"] for item in items if item["ready"]}
    for index, item in enumerate(items):
        if not item["ready"]:
            continue
        for other in items[index + 1 :]:
            if not other["ready"]:
                continue
            shares_pair = bool(
                item["service_id"]
                and item["doc_category"]
                and item["service_id"] == other["service_id"]
                and item["doc_category"] == other["doc_category"]
            )
            replaces_other = bool(item["replaces_document_id"] and item["replaces_document_id"] == other["id"])
            replaced_by_other = bool(other["replaces_document_id"] and other["replaces_document_id"] == item["id"])
            if shares_pair or replaces_other or replaced_by_other:
                for target in (item, other):
                    if not any(block["code"] == "conflict_in_batch" for block in target["blockers"]):
                        target["blockers"].append(
                            {"code": "conflict_in_batch", "message": BLOCKER_MESSAGES["conflict_in_batch"]}
                        )
                    target["ready"] = False
    provisional_ids = {item["id"] for item in items if item["ready"]}

    ready_items = [item for item in items if item["ready"]]
    ready_documents = {
        str(document.get("id") or ""): document
        for document in approved_unpublished_docs
        if str(document.get("id") or "") in provisional_ids
    }
    published_list = [dict(document) for document in published_docs]
    unique_retired: dict[str, dict] = {}
    for item in ready_items:
        document = ready_documents[item["id"]]
        retired = _retired_for(document, published_list, passage_counts)
        for retired_item in retired:
            if retired_item["id"] in provisional_ids:
                item["blockers"].append(
                    {"code": "conflict_in_batch", "message": BLOCKER_MESSAGES["conflict_in_batch"]}
                )
                item["ready"] = False
                continue
            unique_retired[retired_item["id"]] = retired_item
        item["retired"] = retired
        item["retired_passages"] = sum(entry["passages"] for entry in retired)
        item["kind"] = "replacement" if retired else "new"

    ready_items = [item for item in items if item["ready"]]

    new_passages = sum(item["new_passages"] for item in ready_items)
    retired_passages = sum(entry["passages"] for entry in unique_retired.values())
    replacements = sum(1 for item in ready_items if item["kind"] == "replacement")
    new_sources = sum(1 for item in ready_items if item["kind"] == "new")
    ready_count = len(ready_items)
    blocked_count = len(items) - ready_count
    current_passages = 0
    current_sources = 0
    if isinstance(live_version, dict):
        try:
            current_passages = int(live_version.get("passages") or 0)
        except (TypeError, ValueError):
            current_passages = 0
        try:
            current_sources = int(live_version.get("sources") or 0)
        except (TypeError, ValueError):
            current_sources = 0

    next_plan = None
    if ready_count > 0:
        next_plan = {
            "label": _next_label(live_version),
            "passages": current_passages + new_passages - retired_passages,
            "sources": current_sources + ready_count - len(unique_retired),
        }

    return {
        "items": items,
        "ready_count": ready_count,
        "blocked_count": blocked_count,
        "new_passages": new_passages,
        "retired_passages": retired_passages,
        "replacements": replacements,
        "new_sources": new_sources,
        "next": next_plan,
        "plan_token": _plan_token(live_version, ready_items),
    }
