import io
import os
import subprocess
import tempfile
from pathlib import Path

from app.admin.sources import docx_extract, presentation_extract, spreadsheet_extract, text_extract
from app.admin.sources.common import LIST_PATTERN, clean_text, finalize, unsupported_type, warning
from app.admin.sources.config import libreoffice_cmd
from app.admin.sources.schemas import SourceProblem

LEGACY_MESSAGE = (
    "Legacy Word files need LibreOffice on the server. Save the file as .docx and upload again."
)
CONVERSIONS = {
    "doc": "docx",
    "xls": "xlsx",
    "ppt": "pptx",
    "odt": "docx",
    "ods": "xlsx",
    "odp": "pptx",
}


def convert(data: bytes, source_format: str) -> tuple[bytes, str]:
    executable = libreoffice_cmd()
    if not executable:
        raise SourceProblem(422, "libreoffice_missing", LEGACY_MESSAGE)
    target = CONVERSIONS.get(source_format)
    if not target:
        raise unsupported_type(source_format, "unsupported_legacy_format")
    with tempfile.TemporaryDirectory(prefix="connecthub-lo-") as directory:
        root = Path(directory)
        profile = root / "profile"
        source = root / f"input.{source_format}"
        source.write_bytes(data)
        environment = dict(os.environ)
        environment["HOME"] = str(root)
        environment["USERPROFILE"] = str(root)
        arguments = [
            executable,
            f"-env:UserInstallation={profile.as_uri()}",
            "--headless",
            "--norestore",
            "--invisible",
            "--nodefault",
            "--nolockcheck",
            "--convert-to",
            target,
            "--outdir",
            str(root),
            str(source),
        ]
        try:
            completed = subprocess.run(
                arguments,
                capture_output=True,
                timeout=60,
                env=environment,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise SourceProblem(422, "conversion_failed", "This file could not be converted.")
        converted = root / f"input.{target}"
        if completed.returncode != 0 or not converted.is_file():
            raise SourceProblem(422, "conversion_failed", "This file could not be converted.")
        return converted.read_bytes(), target


def _odt_blocks(data: bytes) -> list[dict]:
    try:
        from odf.opendocument import load
        from odf.element import Element
        from odf.namespaces import TEXTNS
    except ImportError:
        raise SourceProblem(422, "libreoffice_missing", LEGACY_MESSAGE)
    try:
        document = load(io.BytesIO(data))
    except Exception:
        raise SourceProblem(422, "corrupt_file", "This document could not be read.")
    blocks: list[dict] = []
    for element in document.text.childNodes:
        if not isinstance(element, Element):
            continue
        text = clean_text(element.textContent())
        if not text:
            continue
        if element.qname == (TEXTNS, "h"):
            blocks.append({"type": "heading", "page": 1, "text": text})
        elif element.qname == (TEXTNS, "list-item"):
            blocks.append({"type": "list_item", "page": 1, "text": text})
        elif LIST_PATTERN.match(text):
            blocks.append({"type": "list_item", "page": 1, "text": text})
        else:
            blocks.append({"type": "paragraph", "page": 1, "text": text})
    return blocks


def extract_legacy(data: bytes, source_format: str, filename: str = "") -> dict:
    if source_format == "rtf":
        return text_extract.extract_text(data, filename, "rtf")
    if source_format == "odt":
        try:
            blocks = _odt_blocks(data)
            return finalize(
                blocks,
                page_count=1,
                warnings=[warning("odf_read_directly", "OpenDocument text was read directly.")],
                filename=filename,
            )
        except SourceProblem as problem:
            if problem.code != "libreoffice_missing":
                raise
    converted, target = convert(data, source_format)
    if target == "docx":
        return docx_extract.extract_docx(converted, filename)
    if target == "xlsx":
        return spreadsheet_extract.extract_spreadsheet(converted, filename, target)
    if target == "pptx":
        return presentation_extract.extract_presentation(converted, filename)
    raise unsupported_type(source_format, "unsupported_conversion_target")
