from types import SimpleNamespace

from app.admin.sources import storage


class FakeBucket:
    def __init__(self, files):
        self.files = files

    def upload(self, path, data, options):
        self.files[path] = bytes(data)

    def download(self, path):
        return self.files[path]


def test_pdf_upload_then_download_round_trip(monkeypatch):
    files = {}
    bucket = FakeBucket(files)
    monkeypatch.setattr(storage, "supabase", SimpleNamespace(storage=SimpleNamespace(from_=lambda name: bucket)))

    data = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
    path = storage.upload_pdf("11111111-1111-1111-1111-111111111111", "abc123", data)

    assert files[path] == data
    assert storage.download_file(path) == data
    assert storage.download_pdf(path) == data
