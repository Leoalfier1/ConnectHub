import pytest

from app.admin.sources import edits


def _block(block_id, block_type="paragraph", text="Text"):
    return {
        "id": block_id,
        "type": block_type,
        "text": text,
        "page": 1,
        "bbox": [0, 0, 100, 20],
        "source": {"page": 1, "bbox": [0, 0, 100, 20], "source": "text"},
        "confidence": 0.99,
    }


def _table():
    return {
        "id": "table",
        "type": "table",
        "cells": [
            [
                {"text": "Name", "is_header": True, "row": 0, "col": 0, "page": 1, "bbox": [0, 0, 10, 10]},
                {"text": "Fee", "is_header": True, "row": 0, "col": 1, "page": 1, "bbox": [10, 0, 20, 10]},
            ],
            [
                {"text": "Permit", "is_header": False, "row": 1, "col": 0, "page": 1, "bbox": [0, 10, 10, 20]},
                {"text": "₱500", "is_header": False, "row": 1, "col": 1, "page": 1, "bbox": [10, 10, 20, 20]},
            ],
        ],
        "rows": [],
        "header": [],
        "row_count": 2,
        "column_count": 2,
        "page": 1,
        "bbox": [0, 0, 20, 20],
        "source": {"page": 1, "bbox": [0, 0, 20, 20], "source": "text"},
        "confidence": 0.99,
    }


def test_text_operations():
    blocks = [_block("a", text="Hello world"), _block("b", text="Second")]
    result = edits.apply_edits(
        blocks,
        [
            {"op": "edit_text", "block_id": "a", "text": "  Hello   world\u00a0"},
            {"op": "split", "block_id": "a", "position": 5},
            {"op": "merge", "block_id": "a", "with_id": "a-s2"},
            {"op": "set_type", "block_id": "b", "type": "heading"},
            {"op": "set_heading_level", "block_id": "b", "level": 3},
            {"op": "move", "block_id": "b", "to_index": 0},
            {"op": "delete", "block_id": "a"},
        ],
    )
    assert [block["id"] for block in result] == ["b"]
    assert result[0]["type"] == "heading"
    assert result[0]["level"] == 3
    assert result[0]["order"] == 0


def test_list_nesting_operation():
    blocks = [_block("parent", "list_item"), _block("child", "list_item")]
    result = edits.apply_edits(
        blocks,
        [
            {"op": "set_list_level", "block_id": "child", "level": 2, "parent_id": "parent"},
        ],
    )
    assert result[1]["level"] == 2
    assert result[1]["parent_id"] == "parent"


def test_table_operations():
    result = edits.apply_edits(
        [_table()],
        [
            {"op": "set_table_header", "block_id": "table", "row_index": 1},
            {"op": "edit_cell", "block_id": "table", "row": 1, "column": 1, "text": "₱650"},
            {"op": "add_row", "block_id": "table", "cells": ["Other", "₱50"]},
            {"op": "add_column", "block_id": "table", "cells": ["Code", "P-01", "O-01"]},
            {"op": "delete_row", "block_id": "table", "row": 2},
            {"op": "delete_column", "block_id": "table", "column": 2},
        ],
    )[0]
    assert result["row_count"] == 2
    assert result["column_count"] == 2
    assert result["cells"][1][1]["text"] == "₱650"
    assert result["cells"][1][0]["is_header"] is True


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "unknown", "block_id": "a"},
        {"op": "edit_text", "block_id": "missing", "text": "x"},
        {"op": "split", "block_id": "a", "position": -1},
        {"op": "set_heading_level", "block_id": "a", "level": 3},
        {"op": "edit_cell", "block_id": "a", "row": 0, "column": 0, "text": "x"},
    ],
)
def test_invalid_operations_raise(operation):
    with pytest.raises(ValueError):
        edits.apply_edits([_block("a")], [operation])


def test_operation_limit_and_counts():
    operations = [{"op": "delete", "block_id": "a"}] * 501
    with pytest.raises(ValueError):
        edits.apply_edits([_block("a")], operations)
    assert edits.operation_counts([{"op": "delete"}, {"op": "merge"}, {"op": "delete"}]) == {
        "delete": 2,
        "merge": 1,
    }
