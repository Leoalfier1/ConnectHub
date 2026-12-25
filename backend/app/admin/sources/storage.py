import uuid
from pathlib import Path

from app.admin.sources.config import storage_bucket
from app.admin.sources.schemas import SourceProblem
from app.db import supabase


def document_path(document_id: str, sha256: str, extension: str = "pdf") -> str:
    safe_extension = "".join(character for character in str(extension or "pdf") if character.isalnum())[:10] or "pdf"
    return f"sources/{document_id}/{sha256}.{safe_extension}"


def page_path(file_path: str, page: int) -> str:
    if page <= 1:
        return file_path
    path = Path(file_path)
    return str(path.with_name(f"{path.stem}-{page}{path.suffix}"))


def upload_bytes(path: str, data: bytes, mime_type: str = "application/octet-stream") -> str:
    try:
        supabase.storage.from_(storage_bucket()).upload(
            path,
            data,
            {"content-type": mime_type or "application/octet-stream", "upsert": False},
        )
    except Exception:
        raise SourceProblem(503, "storage_unavailable", "File storage is unavailable. Please try again.")
    return path


def upload_file(
    document_id: str,
    sha256: str,
    data: bytes,
    extension: str = "pdf",
    mime_type: str = "application/pdf",
) -> str:
    return upload_bytes(
        document_path(document_id, sha256, extension),
        data,
        mime_type,
    )


def upload_pdf(document_id: str, sha256: str, data: bytes) -> str:
    return upload_file(document_id, sha256, data, "pdf", "application/pdf")


def download_file(path: str) -> bytes:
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


def download_pdf(path: str) -> bytes:
    return download_file(path)


def remove_file(path: str | None) -> None:
    if not path:
        return
    try:
        supabase.storage.from_(storage_bucket()).remove([path])
    except Exception:
        pass


def remove_pages(file_path: str | None, count: int) -> None:
    if not file_path:
        return
    for page in range(2, max(1, int(count)) + 1):
        remove_file(page_path(file_path, page))


def new_document_id() -> str:
    return str(uuid.uuid4())
