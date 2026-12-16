
"""Tests for deterministic spreadsheet line-item extraction."""

import pytest

from qr.schemas import EvidenceBlock
from qr.intake_tools import FieldRecorder
from qr.bulk_items import (
    validate_columns,
    cell_quantity,
    extract_bulk_items,
    record_bulk_items,
)


SOURCE = "synthetic/attachments/BOM.xlsx"

COLUMNS = {
    "line_number": "A",
    "part_number": "B",
    "description": "C",
    "quantity": "D",
}


def make_cell(
    coordinate,
    column,
    value,
    display=None,
    formula=None,
    cached=None,
):

    return {
        "coordinate": coordinate,
        "column_number": column,
        "value": value,
        "display_value": (
            str(value) if display is None and value is not None
            else display
        ),
        "formula": formula,
        "cached_value": cached,
        "number_format": "General",
        "data_type": "f" if formula else "s",
    }


def make_row(row, line, part, description, quantity):

    cells = [
        make_cell(f"A{row}", 1, line),
        make_cell(f"B{row}", 2, part),
        make_cell(f"C{row}", 3, description),
        make_cell(f"D{row}", 4, quantity),
    ]

    text = " | ".join(
        f"{cell['coordinate']}: {cell['display_value']}"
        for cell in cells
        if cell["value"] is not None
    )

    return EvidenceBlock.create(
        solicitation_id="synthetic",
        source_file=SOURCE,
        source_type="xlsx",
        location=f"'BoM'!A{row}:D{row}",
        text=text,
        extraction_method="spreadsheet",
        metadata={
            "sheet_name": "BoM",
            "sheet_state": "visible",
            "row_number": row,
            "cells": cells,
        },
    )


class FakeIndex:

    def __init__(self, blocks):

        self.blocks = blocks

    def get(self, evidence_id):

        return next(
            (
                block for block in self.blocks
                if block.evidence_id == evidence_id
            ),
            None,
        )

    def list_documents(self, solicitation=None):

        if solicitation not in (None, "synthetic"):
            return []

        return [{
            "solicitation_id": "synthetic",
            "source_file": SOURCE,
            "blocks": len(self.blocks),
        }]

    def read_document(self, source, offset=0, limit=20):

        if source != SOURCE:
            return []

        return self.blocks[offset:offset + limit]


def extract(index, start=1, end=4, columns=None):

    return extract_bulk_items(
        index=index,
        solicitation_id="synthetic",
        source=SOURCE,
        sheet_name="BoM",
        start_row=start,
        end_row=end,
        columns=COLUMNS if columns is None else columns,
    )


def test_extract_preserves_identifiers():

    index = FakeIndex([
        make_row(1, "0001", "0000123", "Router", 4),
        make_row(2, "1.10", "ABC-123", "License", 2),
    ])

    result = extract(index, end=2)

    assert result["item_count"] == 2
    assert result["items"][0]["line_number"] == "0001"
    assert result["items"][0]["part_number"] == "0000123"
    assert result["items"][1]["line_number"] == "1.10"
    assert result["items"][0]["quantity"] == 4


def test_skip_header_and_total():

    index = FakeIndex([
        make_row(1, "Line Number", "Part", "Description", "Qty"),
        make_row(2, "0001", "ABC", "Router", 4),
        make_row(4, None, None, "Grand Total", 4),
    ])

    result = extract(index)

    assert result["item_count"] == 1
    assert len(result["skipped_rows"]) == 3


def test_missing_quantity_remains_null():

    index = FakeIndex([
        make_row(1, "0001", "ABC", "Router", None),
    ])

    result = extract(index, end=1)

    assert result["items"][0]["quantity"] is None
    assert result["warnings"]


def test_missing_line_number_uses_source_locator():

    index = FakeIndex([
        make_row(1, None, "ABC", "Router", 4),
    ])

    result = extract(index, end=1)

    assert result["items"][0]["line_number"] == "ROW-1"
    assert result["row_audit"][0][
        "official_line_number_present"
    ] is False


def test_duplicate_lines_are_retained():

    index = FakeIndex([
        make_row(1, "0001", "ABC", "Router", 4),
        make_row(2, "0001", "DEF", "License", 2),
    ])

    result = extract(index, end=2)

    assert result["item_count"] == 2
    assert any(
        "Duplicate line" in warning
        for warning in result["warnings"]
    )


def test_formula_uses_cached_quantity():

    cell = make_cell(
        "D1", 4, 12,
        formula="=SUM(A1:C1)",
        cached=12,
    )

    assert cell_quantity(cell) == 12


def test_formula_without_cache_remains_null():

    cell = make_cell(
        "D1", 4, None,
        formula="=SUM(A1:C1)",
    )

    assert cell_quantity(cell) is None


@pytest.mark.parametrize(
    "value",
    [-1, True, "unknown", float("inf")],
)
def test_invalid_quantities_rejected(value):

    with pytest.raises(ValueError):
        cell_quantity(make_cell("D1", 4, value))


def test_invalid_column_rejected():

    with pytest.raises(ValueError):
        validate_columns({"description": "XFE"})


def test_duplicate_column_mapping_rejected():

    with pytest.raises(ValueError):
        validate_columns({
            "description": "A",
            "quantity": "A",
        })


def test_invalid_range_rejected():

    with pytest.raises(ValueError):
        extract(FakeIndex([]), start=4, end=1)


def test_cross_solicitation_source_rejected():

    index = FakeIndex([
        make_row(1, "0001", "ABC", "Router", 4),
    ])

    with pytest.raises(ValueError):

        extract_bulk_items(
            index,
            "different-solicitation",
            SOURCE,
            "BoM",
            1,
            1,
            COLUMNS,
        )


def test_bulk_recording_over_twenty_sources():

    index = FakeIndex([
        make_row(
            row,
            f"{row:04d}",
            f"PART-{row}",
            "Equipment",
            row,
        )
        for row in range(1, 31)
    ])

    result = extract(index, end=30)

    recorder = FieldRecorder(index, "synthetic")

    entry = record_bulk_items(recorder, result)

    assert len(entry.value) == 30
    assert len(entry.sources) == 30
    assert entry.status == "unverified"


def test_unknown_worksheet_rejected():

    index = FakeIndex([
        make_row(1, "0001", "ABC", "Router", 4),
    ])

    with pytest.raises(ValueError):

        extract_bulk_items(
            index,
            "synthetic",
            SOURCE,
            "Unknown",
            1,
            1,
            COLUMNS,
        )


def test_empty_extraction_rejected():

    index = FakeIndex([
        make_row(1, None, None, "Grand Total", 4),
    ])

    with pytest.raises(ValueError):
        extract(index, end=1)

from qr.bulk_items import inspect_worksheet
from qr.intake_agent_tools import IntakeInvestigationTools


def test_inspect_actual_worksheet_boundaries():

    index = FakeIndex([
        make_row(1, "Line Number", "Part", "Description", "Qty"),
        make_row(2, "0001", "ABC", "Router", 4),
        make_row(93, "0002", "DEF", "License", 2),
    ])

    result = inspect_worksheet(
        index,
        "synthetic",
        SOURCE,
        "BoM",
    )

    assert result["first_row"] == 1
    assert result["last_row"] == 93
    assert result["indexed_row_count"] == 3

    assert result["available_columns"] == [
        "A", "B", "C", "D",
    ]


def test_inspect_worksheet_sample_limit():

    index = FakeIndex([
        make_row(row, str(row), "ABC", "Equipment", 1)
        for row in range(1, 11)
    ])

    result = inspect_worksheet(
        index,
        "synthetic",
        SOURCE,
        "BoM",
        sample_limit=3,
    )

    assert len(result["sample_rows"]) == 3
    assert result["last_row"] == 10
    assert result["sample_only"] is True


def test_inspect_worksheet_cross_scope_rejected():

    index = FakeIndex([
        make_row(1, "0001", "ABC", "Router", 4),
    ])

    with pytest.raises(ValueError):

        inspect_worksheet(
            index,
            "different-solicitation",
            SOURCE,
            "BoM",
        )


def setup_bulk_tools(allowed_fields=None):

    index = FakeIndex([
        make_row(
            row,
            f"{row:04d}",
            f"PART-{row}",
            "Equipment",
            row,
        )
        for row in range(1, 31)
    ])

    recorder = FieldRecorder(index, "synthetic")

    tools = IntakeInvestigationTools(
        index,
        recorder,
        allowed_fields=allowed_fields,
    )

    return recorder, tools


def inspect_bulk(tools):

    return tools.execute(
        "inspect_worksheet",
        {
            "source": SOURCE,
            "sheet_name": "BoM",
        },
    )


def bulk_args():

    return {
        "source": SOURCE,
        "sheet_name": "BoM",
        "start_row": 1,
        "end_row": 30,
        "columns": COLUMNS,
        "reason": "Synthetic equipment worksheet",
    }


def test_agent_bulk_extraction_over_twenty_items():

    recorder, tools = setup_bulk_tools(
        allowed_fields=["line_items"],
    )

    inspect_bulk(tools)

    result = tools.execute(
        "extract_line_items",
        bulk_args(),
    )

    assert result["recorded"] is True
    assert result["item_count"] == 30
    assert result["preview_only"] is True
    assert len(result["items_preview"]) == 3

    entry = recorder.sheet.fields["line_items"]

    assert len(entry.value) == 30
    assert len(entry.sources) == 30
    assert entry.status == "unverified"

    assert len(tools.bulk_extractions) == 1


def test_bulk_requires_prior_inspection():

    recorder, tools = setup_bulk_tools()

    with pytest.raises(ValueError, match="Inspect"):

        tools.execute(
            "extract_line_items",
            bulk_args(),
        )

    assert recorder.sheet.fields["line_items"].value is None


def test_bulk_outside_group_rejected():

    recorder, tools = setup_bulk_tools(
        allowed_fields=["title"],
    )

    inspect_bulk(tools)

    with pytest.raises(ValueError, match="outside"):

        tools.execute(
            "extract_line_items",
            bulk_args(),
        )

    assert recorder.sheet.fields["line_items"].value is None


def test_bulk_outside_worksheet_range_rejected():

    recorder, tools = setup_bulk_tools()

    inspect_bulk(tools)

    args = bulk_args()
    args["end_row"] = 31

    with pytest.raises(ValueError, match="boundaries"):

        tools.execute(
            "extract_line_items",
            args,
        )

    assert recorder.sheet.fields["line_items"].value is None
