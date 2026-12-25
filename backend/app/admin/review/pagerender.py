import pymupdf

from app.admin.review.schemas import ReviewProblem
from app.admin.sources import storage
from app.admin.sources.schemas import SourceProblem


def render_page(file_path: str | None, page_number: int) -> bytes:
    if not file_path:
        raise ReviewProblem(404, "page_not_available", "This source has no original pages to display.")
    if page_number < 1:
        raise ReviewProblem(422, "invalid_page", "Page must be 1 or greater.")
    try:
        data = storage.download_pdf(file_path)
    except SourceProblem as exc:
        raise ReviewProblem(exc.status_code, exc.code, exc.message) from exc
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ReviewProblem(404, "page_not_available", "The original file is not available.") from exc
    try:
        if page_number > document.page_count:
            raise ReviewProblem(422, "invalid_page", "That page is outside this document.")
        page = document.load_page(page_number - 1)
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6), alpha=False)
        return pixmap.tobytes("png")
    finally:
        document.close()
