import argparse
import json
import os
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.db import supabase

TARGET_TOTAL_DOCUMENTS = 128
TARGET_STATUS_COUNTS = {"pending": 8, "approved": 112, "draft": 5, "archived": 3}
TARGET_SERVICES_WITH_DOCUMENTS = 12
TARGET_QUERY_LOGS = 1000
TARGET_ANSWERED = 842
TARGET_INSUFFICIENT = 158
TARGET_RECENTLY_UPDATED = 14
TARGET_REPOSITORY_PASSAGES = 6_840
TARGET_REPOSITORY_SOURCES = 111
REPOSITORY_HISTORY = (
    ("v2.3", 2, 3, 6_840, 111, 64, 0, "64 new / 0 retired passages; 111 sources"),
    ("v2.2", 2, 2, 6_776, 110, 66, 2, "66 new / 2 retired passages; 110 sources"),
    ("v2.1", 2, 1, 6_710, 108, 10, 2, "10 new / 2 retired passages; 108 sources"),
)
REPOSITORY_VERSION_IDS = {
    "v2.1": "00000000-0000-4000-8000-000000000021",
    "v2.2": "00000000-0000-4000-8000-000000000022",
    "v2.3": "00000000-0000-4000-8000-000000000023",
}
DEMO_PREFIX = "admin_demo:"
REAL_SAMPLE_DOCUMENT_TITLE = "Business Permit Applicant Guide"

try:
    MANILA_TZ = ZoneInfo(os.getenv("APP_TIMEZONE", "Asia/Manila"))
except (ZoneInfoNotFoundError, ValueError):
    MANILA_TZ = ZoneInfo("Asia/Manila")

UTC = timezone.utc

OFFICES = {
    "L&P": "Licensing & Permits Division",
    "CSWDO": "City Social Welfare and Development Office",
    "CHO": "City Health Office",
    "Brgy.": "Barangay Affairs Office",
    "LCR": "Local Civil Registry",
}

DEMO_SERVICES = [
    ("Business permit", "Business permit", "L&P"),
    ("PWD ID", "PWD ID", "CSWDO"),
    ("Health", "Health", "CHO"),
    ("Clearance", "Clearance", "Brgy."),
    ("Civil registry", "Civil registry", "LCR"),
    ("Building permit", "Building permit", "L&P"),
    ("Health certificate", "Health cert", "CHO"),
    ("Barangay certificate", "Barangay cert", "Brgy."),
    ("Social welfare", "Social welfare", "CSWDO"),
    ("Business closure", "Business closure", "L&P"),
    ("Birth certificate", "Birth cert", "LCR"),
]

SERVICE_OFFICE = {name: office_code for name, _, office_code in DEMO_SERVICES}
DEMO_SERVICE_NAMES = sorted({name for name, _, _ in DEMO_SERVICES})

FIXED_DOCUMENTS = [
    {
        "title": "Business Permit Applicant Guide v2",
        "doc_type": "pdf",
        "service": "Business permit",
        "office_code": "L&P",
        "status": "pending",
        "when": datetime(2026, 11, 17, 9, 42, tzinfo=MANILA_TZ),
    },
    {
        "title": "PWD ID service guide",
        "doc_type": "pdf",
        "service": "PWD ID",
        "office_code": "CSWDO",
        "status": "approved",
        "when": datetime(2026, 11, 17, 9, 10, tzinfo=MANILA_TZ),
    },
    {
        "title": "City health services",
        "doc_type": "webpage",
        "service": "Health",
        "office_code": "CHO",
        "status": "approved",
        "when": datetime(2026, 11, 16, 9, 0, tzinfo=MANILA_TZ),
    },
    {
        "title": "Barangay clearance guide",
        "doc_type": "pdf",
        "service": "Clearance",
        "office_code": "Brgy.",
        "status": "draft",
        "when": datetime(2026, 11, 15, 9, 0, tzinfo=MANILA_TZ),
    },
    {
        "title": "Civil registry service guide",
        "doc_type": "webpage",
        "service": "Civil registry",
        "office_code": "LCR",
        "status": "approved",
        "when": datetime(2026, 11, 14, 9, 0, tzinfo=MANILA_TZ),
    },
    {
        "title": "Permit fee schedule 2025",
        "doc_type": "pdf",
        "service": "Business permit",
        "office_code": "L&P",
        "status": "archived",
        "when": datetime(2026, 10, 20, 23, 59, tzinfo=MANILA_TZ),
    },
]


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def _metadata(key: str) -> dict:
    return {"demo": True, "demo_key": f"{DEMO_PREFIX}{key}"}


def _demo_key(row: dict) -> str:
    metadata = row.get("metadata")
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except json.JSONDecodeError:
            return ""
    if not isinstance(metadata, dict):
        return ""
    return str(metadata.get("demo_key") or "")


def _parse_timestamp(value: object) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _insert_batches(table_name: str, rows: list[dict], batch_size: int = 200) -> None:
    for start in range(0, len(rows), batch_size):
        supabase.table(table_name).insert(rows[start:start + batch_size]).execute()


def _delete_demo_data() -> None:
    documents = supabase.table("documents").select("id, metadata").execute().data or []
    document_ids = [
        str(row["id"])
        for row in documents
        if _demo_key(row).startswith(DEMO_PREFIX)
    ]

    if document_ids:
        for table_name in ("chunks", "document_fields", "demo_passage_counts"):
            supabase.table(table_name).delete().in_("document_id", document_ids).execute()
        supabase.table("documents").delete().in_("id", document_ids).execute()

    supabase.table("repository_versions").delete().gte("major", 0).execute()
    supabase.table("query_logs").delete().eq("is_demo", True).execute()
    supabase.table("admin_audit_log").delete().eq("is_demo", True).execute()
    supabase.table("services").delete().in_("name", DEMO_SERVICE_NAMES).execute()


def _insert_services() -> dict[str, str]:
    rows = []
    for name, short_name, office_code in DEMO_SERVICES:
        rows.append(
            {
                "id": str(uuid.uuid4()),
                "name": name,
                "short_name": short_name,
                "description": "SAMPLE administrator demo service.",
                "office": OFFICES[office_code],
                "name_i18n": {},
                "keywords": [],
                "exclude_keywords": [],
                "required_fields": [
                    "requirements",
                    "office",
                    "fees",
                    "processing_time",
                    "conditions",
                ],
                "is_demo": True,
            }
        )
    supabase.table("services").insert(rows).execute()
    stored = supabase.table("services").select("id, name").in_("name", DEMO_SERVICE_NAMES).execute().data or []
    return {str(row["name"]): str(row["id"]) for row in stored}


def _real_document_state() -> tuple[list[dict], Counter, set[str], int]:
    rows = supabase.table("documents").select("id, status, service_id, updated_at").execute().data or []
    statuses = Counter(str(row.get("status") or "") for row in rows)
    service_ids = {str(row["service_id"]) for row in rows if row.get("service_id")}
    cutoff = datetime.now(UTC) - timedelta(days=30)
    recent = sum(
        1
        for row in rows
        if row.get("updated_at") and _parse_timestamp(row["updated_at"]) >= cutoff
    )
    return rows, statuses, service_ids, recent


def _real_repository_state() -> tuple[int, int]:
    today = datetime.now(MANILA_TZ).date().isoformat()
    rows = (
        supabase.table("documents")
        .select("id, status, published_at, validity_until")
        .execute()
        .data
        or []
    )
    published_ids = [
        str(row["id"])
        for row in rows
        if row.get("status") == "approved"
        and row.get("published_at")
        and (
            not row.get("validity_until")
            or str(row["validity_until"])[:10] >= today
        )
    ]
    passages = 0
    if published_ids:
        chunks = (
            supabase.table("chunks")
            .select("document_id")
            .in_("document_id", published_ids)
            .execute()
            .data
            or []
        )
        passages = len(chunks)
    return len(published_ids), passages


def _source_fields(doc_type: str, key: str) -> dict:
    if doc_type == "webpage":
        return {
            "source_url": f"https://dapitancity.gov.ph/admin-demo/{key}",
            "file_path": None,
        }
    return {"source_url": None, "file_path": f"demo/admin/{key}.pdf"}


def _build_documents(
    service_ids: dict[str, str],
    real_total: int,
    real_status_counts: Counter,
    real_recent: int,
) -> list[dict]:
    demo_total = TARGET_TOTAL_DOCUMENTS - real_total
    if demo_total < len(FIXED_DOCUMENTS):
        raise SystemExit("Real documents already exceed the demo target.")

    fixed_status_counts = Counter(str(row["status"]) for row in FIXED_DOCUMENTS)
    needed_statuses = {}
    for status, target in TARGET_STATUS_COUNTS.items():
        available = target - real_status_counts.get(status, 0) - fixed_status_counts.get(status, 0)
        if available < 0:
            raise SystemExit(f"Real documents already exceed the {status} target.")
        needed_statuses[status] = available

    fixed_count = len(FIXED_DOCUMENTS)
    remaining_count = demo_total - fixed_count
    if sum(needed_statuses.values()) != remaining_count:
        raise SystemExit("Demo status counts cannot satisfy the requested total.")

    cutoff = datetime.now(UTC) - timedelta(days=30)
    fixed_recent = sum(
        1 for row in FIXED_DOCUMENTS if row["when"].astimezone(UTC) >= cutoff
    )
    recent_slots = TARGET_RECENTLY_UPDATED - real_recent - fixed_recent
    if recent_slots < 0 or recent_slots > remaining_count:
        raise SystemExit("Demo recent-update count cannot satisfy the requested total.")

    status_pool = []
    for status in ("pending", "approved", "draft", "archived"):
        status_pool.extend([status] * needed_statuses[status])

    documents = []
    for index, fixed in enumerate(FIXED_DOCUMENTS):
        key = _slug(fixed["title"])
        source_type = "city_site" if fixed["doc_type"] == "webpage" else "upload"
        documents.append(
            {
                "id": str(uuid.uuid4()),
                "title": fixed["title"],
                "doc_type": fixed["doc_type"],
                "service_id": service_ids[fixed["service"]],
                "office": OFFICES[fixed["office_code"]],
                "office_code": fixed["office_code"],
                "source_type": source_type,
                "status": fixed["status"],
                "is_sample": True,
                "effective_date": "2026-01-01",
                "validity_until": "2027-12-31",
                "description": "SAMPLE administrator demo document. Not an official city source.",
                "metadata": _metadata(key),
                "created_at": fixed["when"].isoformat(),
                "updated_at": fixed["when"].isoformat(),
                "published_at": (
                    fixed["when"].isoformat() if fixed["status"] == "approved" else None
                ),
                **_source_fields(fixed["doc_type"], key),
            }
        )

    recent_base = datetime(2026, 10, 20, 23, 58, tzinfo=MANILA_TZ)
    seed_now = datetime.now(MANILA_TZ)
    for index in range(remaining_count):
        status = status_pool[index]
        service_name = DEMO_SERVICES[index % len(DEMO_SERVICES)][0]
        office_code = SERVICE_OFFICE[service_name]
        doc_type = "webpage" if index % 4 == 2 else "pdf"
        source_type = "city_site" if doc_type == "webpage" else "upload"
        title = f"SAMPLE {service_name} reference {index + 1:03d}"
        key = _slug(title)
        if index < recent_slots:
            updated_at = recent_base - timedelta(minutes=index)
        else:
            older_index = index - recent_slots
            updated_at = seed_now - timedelta(days=45 + (older_index * 13) % 330)
        documents.append(
            {
                "id": str(uuid.uuid4()),
                "title": title,
                "doc_type": doc_type,
                "service_id": service_ids[service_name],
                "office": OFFICES[office_code],
                "office_code": office_code,
                "source_type": source_type,
                "status": status,
                "is_sample": True,
                "effective_date": "2026-01-01",
                "validity_until": "2027-12-31",
                "description": "SAMPLE administrator demo document. Not an official city source.",
                "metadata": _metadata(key),
                "created_at": updated_at.isoformat(),
                "updated_at": updated_at.isoformat(),
                "published_at": (
                    updated_at.isoformat() if status == "approved" else None
                ),
                **_source_fields(doc_type, key),
            }
        )

    return documents


def _insert_query_logs(seed_now: datetime) -> None:
    rows = []
    for index in range(TARGET_QUERY_LOGS):
        created_at = seed_now - timedelta(minutes=(index * 37) % (30 * 24 * 60))
        rows.append(
            {
                "question": None,
                "detected_language": "en",
                "decision": "answered" if index < TARGET_ANSWERED else "insufficient",
                "reason_code": None,
                "service_id": None,
                "response_ms": 100 + index % 400,
                "is_demo": True,
                "created_at": created_at.isoformat(),
            }
        )
    _insert_batches("query_logs", rows)


def _insert_audit_rows(seed_now: datetime) -> None:
    today = seed_now.date()
    yesterday = today - timedelta(days=1)
    rows = [
        {
            "admin_id": None,
            "admin_name": "Maria Santos",
            "action": "document_submitted",
            "entity_type": "document",
            "entity_title": "Business Permit Applicant Guide v2",
            "summary": "SAMPLE administrator audit entry.",
            "is_demo": True,
            "created_at": datetime(today.year, today.month, today.day, 9, 42, tzinfo=MANILA_TZ).isoformat(),
        },
        {
            "admin_id": None,
            "admin_name": "Ana Reyes",
            "action": "document_approved",
            "entity_type": "document",
            "entity_title": "PWD ID service guide",
            "summary": "SAMPLE administrator audit entry.",
            "is_demo": True,
            "created_at": datetime(today.year, today.month, today.day, 9, 10, tzinfo=MANILA_TZ).isoformat(),
        },
        {
            "admin_id": None,
            "admin_name": "Maria Santos",
            "action": "document_metadata_updated",
            "entity_type": "document",
            "entity_title": "City health services",
            "summary": "SAMPLE administrator audit entry.",
            "is_demo": True,
            "created_at": datetime(yesterday.year, yesterday.month, yesterday.day, 9, 0, tzinfo=MANILA_TZ).isoformat(),
        },
        {
            "admin_id": None,
            "admin_name": "Ana Reyes",
            "action": "repository_published",
            "entity_type": "repository",
            "entity_title": "Repository v2.3",
            "summary": "SAMPLE administrator audit entry.",
            "is_demo": True,
            "created_at": datetime(2026, 11, 16, 9, 0, tzinfo=MANILA_TZ).isoformat(),
        },
    ]
    supabase.table("admin_audit_log").insert(rows).execute()


def _insert_demo_passage_counts(documents: list[dict], real_passages: int) -> None:
    approved_documents = [
        document
        for document in documents
        if document["status"] == "approved" and document.get("published_at")
    ]
    if not approved_documents:
        raise SystemExit("No approved demo documents are available for repository counts.")
    remaining = TARGET_REPOSITORY_PASSAGES - real_passages
    if remaining < 0:
        raise SystemExit("Real repository already exceeds the demo passage target.")
    base, extra = divmod(remaining, len(approved_documents))
    rows = [
        {
            "document_id": document["id"],
            "passages": base + (1 if index < extra else 0),
        }
        for index, document in enumerate(approved_documents)
    ]
    _insert_batches("demo_passage_counts", rows)


def _insert_repository_versions() -> None:
    published_times = (
        datetime(2026, 11, 16, 9, 0, tzinfo=MANILA_TZ),
        datetime(2026, 9, 1, 9, 0, tzinfo=MANILA_TZ),
        datetime(2026, 8, 1, 9, 0, tzinfo=MANILA_TZ),
    )
    rows = []
    for index, (
        label,
        major,
        minor,
        passages,
        sources,
        new_passages,
        retired_passages,
        summary,
    ) in enumerate(REPOSITORY_HISTORY):
        rows.append(
            {
                "id": REPOSITORY_VERSION_IDS[label],
                "major": major,
                "minor": minor,
                "label": label,
                "status": "live" if index == 0 else "superseded",
                "published_at": published_times[index].isoformat(),
                "published_by_name": "Ana Reyes",
                "passages_count": passages,
                "sources_count": sources,
                "new_passages": new_passages,
                "retired_passages": retired_passages,
                "summary": summary,
                "is_demo": True,
            }
        )
    supabase.table("repository_versions").insert(rows).execute()

    item_rows = []
    for label, title, action, passages, created_at in (
        ("v2.1", "Business Permit Applicant Guide", "added", 6_710, "2026-08-01T09:00:00+08:00"),
        ("v2.1", "Old fee schedule", "retired", 2, "2026-08-01T09:00:01+08:00"),
        ("v2.2", "Business Permit Applicant Guide v2", "replaced", 1_024, "2026-09-01T09:00:00+08:00"),
        ("v2.2", "Business Permit Applicant Guide", "retired", 48, "2026-09-01T09:00:01+08:00"),
        ("v2.3", "Business Permit Applicant Guide v2", "replaced", 64, "2026-11-16T09:00:00+08:00"),
    ):
        item_rows.append(
            {
                "version_id": REPOSITORY_VERSION_IDS[label],
                "document_id": None,
                "document_title": title,
                "action": action,
                "passages": passages,
                "created_at": created_at,
            }
        )
    supabase.table("repository_version_items").insert(item_rows).execute()


def _verify() -> None:
    documents = supabase.table("documents").select("id, status, service_id, updated_at, title, is_sample, metadata").execute().data or []
    services = supabase.table("services").select("id, is_demo").execute().data or []
    statuses = Counter(str(row.get("status") or "") for row in documents)
    service_demo_flags = {str(row["id"]): bool(row.get("is_demo")) for row in services}
    sample_document_services = {
        str(row["service_id"])
        for row in documents
        if row.get("service_id")
        and (
            _demo_key(row).startswith(DEMO_PREFIX)
            or (row.get("title") == REAL_SAMPLE_DOCUMENT_TITLE and row.get("is_sample"))
        )
    }
    service_ids = {
        str(row["service_id"])
        for row in documents
        if row.get("service_id")
        and str(row["service_id"]) in service_demo_flags
        and (not service_demo_flags[str(row["service_id"])] or str(row["service_id"]) in sample_document_services)
    }
    cutoff = datetime.now(UTC) - timedelta(days=30)
    recent = sum(
        1
        for row in documents
        if row.get("updated_at") and _parse_timestamp(row["updated_at"]) >= cutoff
    )
    logs = supabase.table("query_logs").select("decision").eq("is_demo", True).execute().data or []
    decisions = Counter(str(row.get("decision") or "") for row in logs)
    repository_counts = (
        supabase.rpc(
            "admin_repository_counts",
            {"p_today": datetime.now(MANILA_TZ).date().isoformat()},
        )
        .execute()
        .data
        or {}
    )
    versions = (
        supabase.table("repository_versions")
        .select("label, status, passages_count, sources_count")
        .order("published_at", desc=True)
        .execute()
        .data
        or []
    )
    version_labels = [str(row.get("label") or "") for row in versions]
    live_version = next((row for row in versions if row.get("status") == "live"), {})

    summary = (
        f"documents={len(documents)} "
        f"pending={statuses.get('pending', 0)} approved={statuses.get('approved', 0)} "
        f"draft={statuses.get('draft', 0)} archived={statuses.get('archived', 0)} "
        f"services_with_documents={len(service_ids)} "
        f"demo_logs={len(logs)} answered={decisions.get('answered', 0)} "
        f"insufficient={decisions.get('insufficient', 0)} recently_updated={recent} "
        f"repository_sources={repository_counts.get('sources')} "
        f"repository_passages={repository_counts.get('passages')} "
        f"live_version={live_version.get('label')} history={','.join(version_labels)}"
    )
    print(summary)

    problems = []
    if len(documents) != TARGET_TOTAL_DOCUMENTS:
        problems.append("document total")
    for status, target in TARGET_STATUS_COUNTS.items():
        if statuses.get(status, 0) != target:
            problems.append(f"{status} count")
    if len(service_ids) != TARGET_SERVICES_WITH_DOCUMENTS:
        problems.append("services with documents")
    if len(logs) != TARGET_QUERY_LOGS:
        problems.append("demo log total")
    if decisions.get("answered", 0) != TARGET_ANSWERED:
        problems.append("answered log count")
    if decisions.get("insufficient", 0) != TARGET_INSUFFICIENT:
        problems.append("insufficient log count")
    if recent != TARGET_RECENTLY_UPDATED:
        problems.append("recently updated count")
    if int(repository_counts.get("sources") or 0) != TARGET_REPOSITORY_SOURCES:
        problems.append("repository source count")
    if int(repository_counts.get("passages") or 0) != TARGET_REPOSITORY_PASSAGES:
        problems.append("repository passage count")
    if version_labels != [row[0] for row in REPOSITORY_HISTORY]:
        problems.append("repository history")
    if str(live_version.get("label") or "") != REPOSITORY_HISTORY[0][0]:
        problems.append("live repository version")
    if problems:
        raise SystemExit("Seed verification failed: " + ", ".join(problems))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args()

    if args.remove:
        _delete_demo_data()
        print("administrator demo data removed")
        return

    seed_now = datetime.now(MANILA_TZ)
    _delete_demo_data()
    service_ids = _insert_services()
    real_rows, real_status_counts, _, real_recent = _real_document_state()
    _, real_passages = _real_repository_state()
    documents = _build_documents(service_ids, len(real_rows), real_status_counts, real_recent)
    _insert_batches("documents", documents)
    _insert_demo_passage_counts(documents, real_passages)
    _insert_query_logs(seed_now)
    _insert_audit_rows(seed_now)
    _insert_repository_versions()
    _verify()
    print("administrator demo data seeded")


if __name__ == "__main__":
    main()
