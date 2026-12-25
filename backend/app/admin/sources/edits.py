from app.admin.sources import quality

OPERATIONS = {
    "edit_text", "merge", "split", "set_type", "set_heading_level", "set_list_level",
    "delete", "set_table_header", "edit_cell", "add_row", "delete_row", "add_column",
    "delete_column", "move",
}
BLOCK_TYPES = {"paragraph", "heading", "list_item", "table", "footnote", "caption"}


def _index(blocks: list[dict], block_id: str) -> int:
    for index, block in enumerate(blocks):
        if str(block.get("id") or "") == block_id:
            return index
    raise ValueError("unknown_block")


def _integer(operation: dict, key: str, default: int | None = None) -> int:
    value = operation.get(key, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError("invalid_" + key)


def _sync(blocks: list[dict]) -> list[dict]:
    for order, block in enumerate(blocks):
        block["order"] = order
        if block.get("type") == "table":
            quality._sync_table_views(block)
    return blocks


def _table(block: dict) -> list[list[dict]]:
    if block.get("type") != "table":
        raise ValueError("not_a_table")
    return [list(row) for row in block.get("cells") or []]


def apply_edits(blocks: list[dict], operations: list[dict]) -> list[dict]:
    if len(operations or []) > 500:
        raise ValueError("too_many_operations")
    result = [dict(block) for block in blocks or []]
    for operation in operations or []:
        if not isinstance(operation, dict):
            raise ValueError("invalid_operation")
        name = str(operation.get("op") or operation.get("operation") or "")
        if name not in OPERATIONS:
            raise ValueError("unknown_operation")
        block_id = str(operation.get("block_id") or "")
        index = _index(result, block_id)
        block = result[index]
        if name == "edit_text":
            text = operation.get("text")
            if not isinstance(text, str):
                raise ValueError("invalid_text")
            if block.get("type") == "table":
                raise ValueError("table_cell_edit_required")
            block["text"] = quality.normalize_text(text)
        elif name == "merge":
            target_id = str(operation.get("with_id") or operation.get("target_id") or "")
            target_index = _index(result, target_id)
            if target_index == index:
                raise ValueError("merge_target_same_block")
            target = result.pop(target_index)
            if index > target_index:
                index -= 1
                block = result[index]
            if block.get("type") == "table" and target.get("type") == "table":
                block["cells"] = list(block.get("cells") or []) + list(target.get("cells") or [])
                block["pages"] = sorted(set(list(block.get("pages") or []) + list(target.get("pages") or [])))
                quality._sync_table_views(block)
            else:
                block["text"] = " ".join(
                    part for part in (str(block.get("text") or ""), str(target.get("text") or "")) if part
                )
                if block.get("type") == "table":
                    block["rows"] = list(block.get("rows") or []) + list(target.get("rows") or [])
        elif name == "split":
            if block.get("type") == "table":
                raise ValueError("split_table_not_supported")
            text = str(block.get("text") or "")
            position = _integer(operation, "position", len(text))
            if position < 0 or position > len(text):
                raise ValueError("invalid_position")
            left = text[:position].strip()
            right = text[position:].strip()
            if not left or not right:
                raise ValueError("invalid_split")
            new_block = dict(block)
            new_block["id"] = f"{block.get('id')}-s{len(result)}"
            new_block["text"] = right
            block["text"] = left
            result.insert(index + 1, new_block)
        elif name == "set_type":
            block_type = str(operation.get("type") or "")
            if block_type not in BLOCK_TYPES:
                raise ValueError("invalid_type")
            block["type"] = block_type
            if block_type == "heading":
                block.setdefault("level", 2)
            if block_type == "list_item":
                block.setdefault("marker", "-")
                block.setdefault("level", 1)
                block.setdefault("ordered", False)
        elif name == "set_heading_level":
            if block.get("type") != "heading":
                raise ValueError("not_a_heading")
            level = _integer(operation, "level")
            if level < 1 or level > 6:
                raise ValueError("invalid_level")
            block["level"] = level
        elif name == "set_list_level":
            if block.get("type") != "list_item":
                raise ValueError("not_a_list_item")
            level = _integer(operation, "level")
            if level < 1 or level > 6:
                raise ValueError("invalid_level")
            block["level"] = level
            parent_id = operation.get("parent_id")
            if parent_id is None:
                block.pop("parent_id", None)
            else:
                block["parent_id"] = str(parent_id)
        elif name == "delete":
            result.pop(index)
        elif name == "set_table_header":
            rows = _table(block)
            row = _integer(operation, "row_index")
            if row < 0 or row >= len(rows):
                raise ValueError("invalid_row")
            for number, cells in enumerate(rows):
                for cell in cells:
                    cell["is_header"] = number == row
            block["cells"] = rows
            quality._sync_table_views(block)
        elif name == "edit_cell":
            rows = _table(block)
            row = _integer(operation, "row")
            column = _integer(operation, "column")
            if row < 0 or row >= len(rows) or column < 0 or column >= len(rows[row]):
                raise ValueError("invalid_cell")
            text = operation.get("text")
            if not isinstance(text, str):
                raise ValueError("invalid_text")
            rows[row][column]["text"] = quality.normalize_text(text)
            block["cells"] = rows
            quality._sync_table_views(block)
        elif name == "add_row":
            rows = _table(block)
            values = operation.get("cells") or []
            if not isinstance(values, list):
                raise ValueError("invalid_cells")
            width = max((len(row) for row in rows), default=len(values)) or 1
            row = [
                quality._cell(str(values[column]) if column < len(values) else "", header=False)
                for column in range(width)
            ]
            position = _integer(operation, "after_row", len(rows) - 1) + 1
            rows.insert(max(0, min(position, len(rows))), row)
            block["cells"] = rows
            quality._sync_table_views(block)
        elif name == "delete_row":
            rows = _table(block)
            row = _integer(operation, "row")
            if row < 0 or row >= len(rows):
                raise ValueError("invalid_row")
            rows.pop(row)
            block["cells"] = rows
            quality._sync_table_views(block)
        elif name == "add_column":
            rows = _table(block)
            values = operation.get("cells") or []
            if not isinstance(values, list):
                raise ValueError("invalid_cells")
            for row_number, cells in enumerate(rows):
                cells.append(quality._cell(
                    str(values[row_number]) if row_number < len(values) else "",
                    header=any(cell.get("is_header") for cell in cells),
                ))
            block["cells"] = rows
            quality._sync_table_views(block)
        elif name == "delete_column":
            rows = _table(block)
            column = _integer(operation, "column")
            if column < 0 or any(column >= len(row) for row in rows):
                raise ValueError("invalid_column")
            for cells in rows:
                cells.pop(column)
            block["cells"] = rows
            quality._sync_table_views(block)
        elif name == "move":
            block = result.pop(index)
            position = _integer(operation, "to_index")
            result.insert(max(0, min(position, len(result))), block)
    return _sync(result)


def operation_counts(operations: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for operation in operations or []:
        name = str(operation.get("op") or operation.get("operation") or "unknown")
        counts[name] = counts.get(name, 0) + 1
    return counts
