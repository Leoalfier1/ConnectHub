from app.admin import repository_admin

FINGERPRINT_ROW_COLUMNS = {
    "title", "service_id", "doc_category", "office_code", "source_url",
    "effective_date", "validity_until", "service_fields", "field_status",
}


def _columns(value: str) -> set[str]:
    return {item.strip() for item in value.split(",")}


def test_every_document_loader_includes_all_fingerprint_inputs():
    for name in (
        "SOURCE_DOCUMENT_COLUMNS",
        "REVIEW_DOCUMENT_COLUMNS",
        "REPOSITORY_PLAN_DOCUMENT_COLUMNS",
    ):
        missing = FINGERPRINT_ROW_COLUMNS - _columns(getattr(repository_admin, name))
        assert not missing, f"{name} is missing fingerprint inputs: {sorted(missing)}"