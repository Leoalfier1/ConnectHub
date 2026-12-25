import csv
import io

from openpyxl import load_workbook

from app.admin.sources.common import clean_text, detect_delimiter, finalize, warning
from app.admin.sources.schemas import SourceProblem

MAX_ROWS = 2000


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return clean_text(value)


def _table(rows: list[list[str]], page: int) -> dict | None:
    rows = [row for row in rows if any(row)]
    if not rows:
        return None
    header = rows[0]
    body = rows[1:]
    if not any(header) or not any(any(cell for cell in row) for row in body):
        return None
    if not any(isinstance(cell, str) and cell for cell in header):
        header = [cell or f"Column {index + 1}" for index, cell in enumerate(header)]
    return {"type": "table", "page": page, "header": header, "rows": body}


def _workbook_tables(data: bytes) -> tuple[list[dict], int, list[dict]]:
    try:
        cached = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        formulas = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
    except Exception:
        raise SourceProblem(422, "corrupt_file", "This spreadsheet could not be read.")
    blocks: list[dict] = []
    warnings: list[dict] = []
    page = 0
    for sheet in cached.worksheets:
        rows: list[list[str]] = []
        for row in sheet.iter_rows(max_row=MAX_ROWS, values_only=True):
            rows.append([_cell_text(value) for value in row])
            if len([entry for entry in rows if any(entry)]) >= MAX_ROWS:
                warnings.append(
                    warning(
                        "row_limit",
                        f"Only the first {MAX_ROWS} rows of sheet “{sheet.title}” were read.",
                        page=page + 1,
                    )
                )
                break
        table = _table(rows, page + 1)
        if table is None:
            continue
        page += 1
        blocks.append({"type": "heading", "page": page, "text": clean_text(sheet.title)})
        blocks.append(table)
        if sheet.max_row and sheet.max_row > MAX_ROWS and not any(item["code"] == "row_limit" for item in warnings):
            warnings.append(
                warning(
                    "row_limit",
                    f"Only the first {MAX_ROWS} rows of sheet “{sheet.title}” were read.",
                    page=page,
                )
            )
        formula_sheet = formulas[sheet.title] if sheet.title in formulas.sheetnames else None
        if formula_sheet is not None:
            uncached = 0
            for cached_row, formula_row in zip(
                sheet.iter_rows(max_row=MAX_ROWS, values_only=True),
                formula_sheet.iter_rows(max_row=MAX_ROWS, values_only=True),
                strict=False,
            ):
                for cached_value, formula_value in zip(cached_row, formula_row, strict=False):
                    if isinstance(formula_value, str) and formula_value.startswith("=") and cached_value is None:
                        uncached += 1
            if uncached:
                warnings.append(
                    warning(
                        "formulas_not_evaluated",
                        f"{uncached} formulas had no saved value and were not evaluated.",
                        page=page,
                    )
                )
    cached.close()
    formulas.close()
    return blocks, page, warnings


def _csv_table(data: bytes, encoding: str) -> tuple[list[dict], int, list[dict]]:
    text = data.decode(encoding, errors="replace")
    delimiter = detect_delimiter(text) or ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    table = _table([[clean_text(cell) for cell in row] for row in rows[:MAX_ROWS]], 1)
    warnings: list[dict] = []
    if len(rows) > MAX_ROWS:
        warnings.append(warning("row_limit", f"Only the first {MAX_ROWS} rows were read.", page=1))
    if table is None:
        return [], 0, warnings
    return [table], 1, warnings


def extract_spreadsheet(
    data: bytes,
    filename: str = "",
    source_format: str = "xlsx",
    encoding: str = "utf-8",
) -> dict:
    if source_format == "csv":
        blocks, page_count, warnings = _csv_table(data, encoding)
    else:
        blocks, page_count, warnings = _workbook_tables(data)
    return finalize(blocks, page_count=page_count, warnings=warnings, filename=filename)
