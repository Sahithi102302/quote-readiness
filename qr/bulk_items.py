
"""Deterministic line-item extraction from indexed spreadsheets."""

import math
import re
from collections import defaultdict

from openpyxl.utils.cell import column_index_from_string

from qr.intake_tools import read_all_blocks, source_from_block
from qr.intake_schema import validate_field_value


ALLOWED_COLUMNS = {
    "line_number",
    "description",
    "manufacturer",
    "part_number",
    "quantity",
    "unit",
}

NON_ITEM_LABELS = {
    "description",
    "line number",
    "clin",
    "item",
    "item number",
    "subtotal",
    "sub total",
    "total",
    "grand total",
}

MAX_ROWS = 5000


def validate_columns(columns):
    """Validate model-selected spreadsheet columns."""

    if not isinstance(columns, dict):
        raise ValueError("Columns must be a dictionary")

    if "description" not in columns:
        raise ValueError("Description column is required")

    if not set(columns).issubset(ALLOWED_COLUMNS):
        raise ValueError("Unknown line-item column")

    result = {}

    for field, column in columns.items():

        if not isinstance(column, str):
            raise ValueError("Column must be a letter")

        column = column.strip().upper()

        if not re.fullmatch(r"[A-Z]{1,3}", column):
            raise ValueError("Invalid spreadsheet column")

        number = column_index_from_string(column)

        if number > 16384:
            raise ValueError("Column exceeds Excel limits")

        result[field] = number

    if len(set(result.values())) != len(result):
        raise ValueError("Duplicate column mappings")

    return result


def cell_text(cell):
    """Preserve formatted identifiers and original text."""

    if cell is None:
        return None

    if cell.get("data_type") == "e":
        return None

    if cell.get("formula") is not None:
        if cell.get("cached_value") is None:
            return None

    value = cell.get("display_value")

    if value is None:
        value = cell.get("value")

    if value is None:
        return None

    text = str(value).strip()

    return text or None


def cell_quantity(cell):
    """Read numeric quantities without evaluating formulas."""

    if cell is None:
        return None

    if cell.get("data_type") == "e":
        raise ValueError("Quantity contains an Excel error")

    if cell.get("formula") is not None:
        value = cell.get("cached_value")
    else:
        value = cell.get("value")

    if value is None:
        return None

    if isinstance(value, bool):
        raise ValueError("Boolean is not a quantity")

    if isinstance(value, str):

        value = value.strip()

        if value in ("", "-", "---"):
            return None

        if not re.fullmatch(
            r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?",
            value,
        ):
            raise ValueError("Non-numeric quantity")

        value = float(value.replace(",", ""))

    if not isinstance(value, (int, float)):
        raise ValueError("Invalid quantity type")

    if not math.isfinite(value) or value < 0:
        raise ValueError("Invalid quantity")

    return int(value) if value == int(value) else value


def extract_bulk_items(
    index,
    solicitation_id,
    source,
    sheet_name,
    start_row,
    end_row,
    columns,
):
    """Extract selected spreadsheet rows with source provenance."""

    if (
        type(start_row) is not int
        or type(end_row) is not int
        or start_row < 1
        or end_row < start_row
        or end_row > 1048576
        or end_row - start_row + 1 > MAX_ROWS
    ):
        raise ValueError("Invalid spreadsheet row range")

    mapping = validate_columns(columns)

    known_sources = {
        document["source_file"]
        for document in index.list_documents(solicitation_id)
    }

    if source not in known_sources:
        raise ValueError("Source outside solicitation scope")

    if not source.lower().endswith(".xlsx"):
        raise ValueError("Expected an XLSX source")

    rows = defaultdict(list)

    sheet_found = False
    sheet_state = None
    available_columns = set()

    for block in read_all_blocks(index, source):

        if block.solicitation_id != solicitation_id:
            raise ValueError("Evidence outside solicitation scope")

        if block.source_file != source:
            raise ValueError("Evidence source mismatch")

        if block.extraction_method != "spreadsheet":
            continue

        metadata = block.metadata

        if metadata.get("sheet_name") != sheet_name:
            continue

        sheet_found = True
        sheet_state = metadata.get("sheet_state")

        for cell in metadata.get("cells", []):
            available_columns.add(cell["column_number"])

        row = metadata.get("row_number")

        if type(row) is not int:
            raise ValueError("Invalid indexed row number")

        if start_row <= row <= end_row:
            rows[row].append(block)

    if not sheet_found:
        raise ValueError("Worksheet not found")

    if not set(mapping.values()).issubset(available_columns):
        raise ValueError("Mapped column not found in worksheet")

    items = []
    sources = []
    warnings = []
    skipped_rows = []
    row_audit = []
    seen_lines = set()

    for row_number in range(start_row, end_row + 1):

        blocks = rows.get(row_number, [])

        if not blocks:
            skipped_rows.append({
                "row": row_number,
                "reason": "No indexed row evidence",
            })
            continue

        cells = {}

        for block in blocks:

            for cell in block.metadata.get("cells", []):

                column = cell["column_number"]

                if column in cells and cells[column] != cell:
                    raise ValueError(
                        f"Conflicting cell metadata in row {row_number}"
                    )

                cells[column] = cell

        def selected(field):
            return cells.get(mapping.get(field))

        description = cell_text(selected("description"))

        if (
            description is None
            or description.casefold().rstrip(":")
            in NON_ITEM_LABELS
        ):
            skipped_rows.append({
                "row": row_number,
                "reason": "Blank description or non-item label",
            })
            continue

        line_number = cell_text(selected("line_number"))

        if line_number is None:

            if "line_number" in mapping:
                warnings.append(
                    f"Row {row_number}: missing explicit line number"
                )

            # Source locator, not an official CLIN.
            line_number = f"ROW-{row_number}"

            warnings.append(
                f"Row {row_number}: source-row identifier used; "
                "official line number not established"
            )

        if line_number.casefold().rstrip(":") in NON_ITEM_LABELS:
            skipped_rows.append({
                "row": row_number,
                "reason": "Header or summary line identifier",
            })
            continue

        if line_number in seen_lines:
            warnings.append(
                f"Duplicate line identifier retained: {line_number}"
            )

        seen_lines.add(line_number)

        quantity_cell = selected("quantity")

        try:
            quantity = cell_quantity(quantity_cell)
        except ValueError as exc:
            quantity = None
            warnings.append(f"Row {row_number}: {exc}")

        if quantity is None:
            warnings.append(
                f"Row {row_number}: quantity not established"
            )

        if quantity_cell and quantity_cell.get("formula"):
            warnings.append(
                f"Row {row_number}: quantity uses a formula; "
                "cached value only, not independently recalculated"
            )

        row_sources = [
            source_from_block(block).model_dump(mode="json")
            for block in blocks
        ]

        item = {
            "line_number": line_number,
            "description": description,
            "manufacturer": cell_text(selected("manufacturer")),
            "part_number": cell_text(selected("part_number")),
            "quantity": quantity,
            "unit": cell_text(selected("unit")),
            "sources": row_sources,
        }

        items.append(item)
        sources.extend(row_sources)

        row_audit.append({
            "row": row_number,
            "line_number": line_number,
            "official_line_number_present": (
                cell_text(selected("line_number")) is not None
            ),
            "selected_cells": {
                field: selected(field)
                for field in mapping
            },
            "formula_cells": [
                cell for cell in cells.values()
                if cell.get("formula") is not None
            ],
        })

    if not items:
        raise ValueError("No line items extracted")

    items = validate_field_value("line_items", items)

    unique_sources = {
        (source["evidence_id"], source["quote"]): source
        for source in sources
    }

    return {
        "source": source,
        "sheet_name": sheet_name,
        "sheet_state": sheet_state,
        "start_row": start_row,
        "end_row": end_row,
        "columns": columns,
        "items": items,
        "sources": list(unique_sources.values()),
        "item_count": len(items),
        "skipped_rows": skipped_rows,
        "warnings": warnings,
        "row_audit": row_audit,
    }


def record_bulk_items(recorder, result):
    """Record extracted candidates without asserting amendment precedence."""

    return recorder.record(
        name="line_items",
        value=result["items"],
        sources=result["sources"],
        status="unverified",
        reason=(
            "Deterministically extracted from selected spreadsheet rows. "
            "Completeness, column mapping and amendment precedence "
            "require review. ROW-prefixed identifiers are source locators, "
            "not official CLINs."
        ),
        inspected_sources=[result["source"]],
    )


def inspect_worksheet(
    index,
    solicitation_id,
    source,
    sheet_name,
    sample_limit=5,
):
    """Expose actual indexed worksheet boundaries and sample rows."""

    if type(sample_limit) is not int or not 1 <= sample_limit <= 10:
        raise ValueError("Invalid sample limit")

    known_sources = {
        document["source_file"]
        for document in index.list_documents(solicitation_id)
    }

    if source not in known_sources:
        raise ValueError("Source outside solicitation scope")

    if not source.lower().endswith(".xlsx"):
        raise ValueError("Expected an XLSX source")

    rows = defaultdict(list)
    columns = set()
    sheet_state = None

    for block in read_all_blocks(index, source):

        if block.solicitation_id != solicitation_id:
            raise ValueError("Evidence outside solicitation scope")

        if block.source_file != source:
            raise ValueError("Evidence source mismatch")

        if block.extraction_method != "spreadsheet":
            continue

        metadata = block.metadata

        if metadata.get("sheet_name") != sheet_name:
            continue

        row = metadata.get("row_number")

        if type(row) is not int:
            raise ValueError("Invalid indexed row number")

        rows[row].append(block)

        sheet_state = metadata.get("sheet_state")

        for cell in metadata.get("cells", []):
            columns.add(cell["column_number"])

    if not rows:
        raise ValueError("Worksheet not found or empty")

    from openpyxl.utils.cell import get_column_letter

    row_numbers = sorted(rows)

    sample_rows = []

    for row in row_numbers[:sample_limit]:

        sample_rows.append({
            "row": row,
            "evidence": [
                {
                    "evidence_id": block.evidence_id,
                    "location": block.location,
                    "text": block.text[:800],
                }
                for block in rows[row][:2]
            ],
        })

    return {
        "source": source,
        "sheet_name": sheet_name,
        "sheet_state": sheet_state,
        "first_row": row_numbers[0],
        "last_row": row_numbers[-1],
        "indexed_row_count": len(row_numbers),
        "available_columns": [
            get_column_letter(column)
            for column in sorted(columns)
        ],
        "sample_rows": sample_rows,
        "sample_only": True,
    }
