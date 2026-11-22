import uuid

from app.admin.sources.config import storage_bucket
from app.admin.sources.schemas import SourceProblem
from app.db import supabase


def document_path(document_id: str, sha256: str) -> str:
    return f"sources/{document_id}/{sha256}.pdf"


def upload_pdf(document_id: str, sha256: str, data: bytes) -> str:
    path = document_path(document_id, sha256)
    try:
        supabase.storage.from_(storage_bucket()).upload(
            path,
            data,
            {"content-type": "application/pdf", "upsert": False},
        )
    except Exception:
        raise SourceProblem(503, "storage_unavailable", "File storage is unavailable. Please try again.")
    return path


def download_pdf(path: str) -> bytes:
    try:
        result = supabase.storage.from_(storage_bucket()).download(path)
    except Exception:
        raise SourceProblem(404, "original_not_found", "The original file is not available.")
    if isinstance(result, bytes):
        return result
    try:
        return bytes(result)
    except Exception:
        raise SourceProblem(404, "original_not_found", "The original file is not available.")


def remove_file(path: str | None) -> None:
    if not path:
        return
    try:
        supabase.storage.from_(storage_bucket()).remove([path])
    except Exception:
        pass


def new_document_id() -> str:
    return str(uuid.uuid4())
