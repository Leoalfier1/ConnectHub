from app.admin.sources import ocr, quality
from app.admin.sources.common import finalize
from app.admin.sources.schemas import SourceProblem


def extract_image(data: bytes, filename: str = "") -> dict:
    result = ocr.recognize_pages([data])
    try:
        finalized = finalize(
            result["blocks"],
            page_count=1,
            warnings=result["warnings"],
            filename=filename,
            source_format="image",
            ocr=True,
            dehyphenate=True,
        )
    except SourceProblem as problem:
        if problem.code == "no_readable_text":
            raise SourceProblem(
                422,
                "no_readable_text",
                "We could not read enough text from this image. Use a clearer photo of the page.",
            )
        raise
    return with_ocr_metadata(finalized, result)


def extract_images(pages: list[bytes], filename: str = "") -> dict:
    if not pages:
        raise SourceProblem(422, "empty_file", "The selected files are empty.")
    result = ocr.recognize_pages(pages)
    try:
        finalized = finalize(
            result["blocks"],
            page_count=result["page_count"],
            warnings=result["warnings"],
            filename=filename,
            source_format="image",
            ocr=True,
            dehyphenate=True,
        )
    except SourceProblem as problem:
        if problem.code == "no_readable_text":
            raise SourceProblem(
                422,
                "no_readable_text",
                "We could not read enough text from these images. Use clearer photos of the pages.",
            )
        raise
    return with_ocr_metadata(finalized, result)


def with_ocr_metadata(result: dict, ocr_result: dict) -> dict:
    result.update(
        {
            "ocr_used": True,
            "ocr_confidence": ocr_result["ocr_confidence"],
            "ocr_engine": ocr_result["ocr_engine"],
            "low_confidence_pages": ocr_result["low_confidence_pages"],
        }
    )
    secondary_pages = {
        int(page): str(text)
        for page, text in (ocr_result.get("secondary_pages") or {}).items()
        if str(text)
    }
    secondary_text = str(ocr_result.get("secondary_text") or "")
    if not secondary_pages and secondary_text:
        secondary_pages = {1: secondary_text}
    source_pages = quality.page_texts(result.get("blocks") or [])
    quality.finalize_result(
        result,
        source_format="image",
        source_text=" ".join(source_pages[page] for page in sorted(source_pages)),
        source_pages=source_pages,
        secondary_text=secondary_text,
        secondary_pages=secondary_pages,
        ocr=True,
        dehyphenate=True,
        extractor=str(ocr_result.get("ocr_engine") or "tesseract"),
    )
    result["char_count"] = len(quality.all_text(result["blocks"]))
    return result
