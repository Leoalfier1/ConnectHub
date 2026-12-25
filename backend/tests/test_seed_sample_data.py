from types import SimpleNamespace

from scripts import seed_sample_data


class FakeTable:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.filters = {}
        self.limit_value = None
        self.pending_update = None
        self.pending_insert = None

    def select(self, _columns):
        return self

    def match(self, values):
        self.filters.update(values)
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def update(self, payload):
        self.pending_update = dict(payload)
        return self

    def insert(self, payload):
        self.pending_insert = dict(payload)
        return self

    def execute(self):
        if self.pending_insert is not None:
            row = {"id": f"new-{len(self.rows) + 1}", **self.pending_insert}
            self.rows.append(row)
            self._reset()
            return SimpleNamespace(data=[row])

        selected = [
            row
            for row in self.rows
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]
        if self.limit_value is not None:
            selected = selected[: self.limit_value]
        if self.pending_update is not None:
            for row in selected:
                row.update(self.pending_update)
        self._reset()
        return SimpleNamespace(data=selected)

    def _reset(self):
        self.filters = {}
        self.limit_value = None
        self.pending_update = None
        self.pending_insert = None


class FakeClient:
    def __init__(self, tables=None):
        self.tables = {
            name: FakeTable(rows) for name, rows in (tables or {}).items()
        }

    def table(self, name):
        return self.tables.setdefault(name, FakeTable())


def _seed_service(name):
    return next(service for service in seed_sample_data.SERVICES if service["name"] == name)


def test_main_updates_existing_services_and_prints_exclude_keywords(capsys):
    barangay = {
        "id": "svc-bg",
        "name": "Barangay Clearance",
        "name_i18n": {},
        "keywords": ["stale barangay"],
        "exclude_keywords": ["old-barangay"],
    }
    sanitary = {
        "id": "svc-sn",
        "name": "Permit sa kahinlo",
        "name_i18n": {"en": "Sanitary Permit"},
        "keywords": ["stale sanitary"],
        "exclude_keywords": ["old-sanitary"],
    }
    client = FakeClient({"services": [barangay, sanitary]})

    seed_sample_data.main(client=client)

    output = capsys.readouterr().out
    assert "Before: Barangay Clearance exclude_keywords=[['old-barangay']]" in output
    assert "After: Barangay Clearance exclude_keywords=[['renew', 'renewal', 'pag-renew', 'pagre-renew']]" in output
    assert "Before: Sanitary Permit exclude_keywords=[['old-sanitary']]" in output
    assert "After: Sanitary Permit exclude_keywords=[['renew', 'renewal', 'pag-renew', 'pagre-renew']]" in output

    assert barangay["keywords"] == _seed_service("Barangay Clearance")["keywords"]
    assert barangay["exclude_keywords"] == _seed_service("Barangay Clearance")["exclude_keywords"]
    assert sanitary["keywords"] == _seed_service("Sanitary Permit")["keywords"]
    assert sanitary["exclude_keywords"] == _seed_service("Sanitary Permit")["exclude_keywords"]
    assert len(client.table("services").rows) == len(seed_sample_data.SERVICES)


def test_main_is_idempotent_for_chunks():
    client = FakeClient()

    seed_sample_data.main(client=client)
    first_count = len(client.table("chunks").rows)

    seed_sample_data.main(client=client)

    assert len(client.table("chunks").rows) == first_count


def test_seed_services_matches_translated_existing_service_without_duplicating():
    existing = {
        "id": "svc-sn",
        "name": "Permit sa kahinlo",
        "name_i18n": {"ceb": "Permit sa kahinlo", "en": "Sanitary Permit"},
        "keywords": ["old"],
        "exclude_keywords": ["old"],
    }
    client = FakeClient({"services": [existing]})

    seed_sample_data.seed_services(client)

    assert existing["keywords"] == _seed_service("Sanitary Permit")["keywords"]
    assert existing["exclude_keywords"] == _seed_service("Sanitary Permit")["exclude_keywords"]
    assert len([row for row in client.table("services").rows if row["id"] == "svc-sn"]) == 1


def test_get_or_create_preserves_document_status_and_publication():
    existing = {
        "id": "doc-1",
        "title": seed_sample_data.DOCUMENT["title"],
        "status": "approved",
        "published_at": "2026-11-19T10:00:00+00:00",
        "description": "Old description.",
    }
    client = FakeClient({"documents": [existing]})
    payload = {
        **seed_sample_data.DOCUMENT,
        "status": "draft",
        "published_at": None,
        "description": "New description.",
    }

    document_id = seed_sample_data.get_or_create(
        "documents",
        {"title": seed_sample_data.DOCUMENT["title"]},
        payload,
        client=client,
    )

    assert document_id == "doc-1"
    assert existing["status"] == "approved"
    assert existing["published_at"] == "2026-11-19T10:00:00+00:00"
    assert existing["description"] == "New description."
