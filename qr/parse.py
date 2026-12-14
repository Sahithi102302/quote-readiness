"""Multi-format, source-aware procurement ingestion."""

import argparse
import json
import re
import time

from collections import Counter
from datetime import date, datetime, time as datetime_time
from pathlib import Path
from typing import Any

import pymupdf as fitz
import psutil
import pytesseract

from PIL import Image
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from qr.config import load_settings
from qr.schemas import DocumentResult, EvidenceBlock, ParseIssue
from qr.verify_data import verify_dataset


PROJECT_ROOT = Path(__file__).resolve().parent.parent

SUPPORTED_EXTENSIONS = {
    ".json",
    ".pdf",
    ".docx",
    ".xlsx",
}

MAX_BLOCK_CHARS = 3500
MIN_NATIVE_PDF_CHARS = 40


# ============================================================
# Shared helpers
# ============================================================


def new_result(path: Path, data_dir: Path) -> DocumentResult:

    relative_path = path.resolve().relative_to(
        data_dir.resolve()
    ).as_posix()

    return DocumentResult(
        solicitation_id=relative_path.split("/")[0],
        source_file=relative_path,
        source_type=path.suffix.lower().lstrip("."),
    )


def add_issue(
    result: DocumentResult,
    message: str,
    location: str | None = None,
    severity: str = "warning",
):

    result.issues.append(
        ParseIssue(
            source_file=result.source_file,
            location=location,
            severity=severity,
            message=message,
        )
    )


def add_block(
    result: DocumentResult,
    location: str,
    text: str,
    method: str,
    metadata: dict | None = None,
):

    if not text or not text.strip():
        return

    result.blocks.append(
        EvidenceBlock.create(
            solicitation_id=result.solicitation_id,
            source_file=result.source_file,
            source_type=result.source_type,
            location=location,
            text=text,
            extraction_method=method,
            metadata=metadata or {},
        )
    )


def split_text(
    text: str,
    max_chars: int = MAX_BLOCK_CHARS,
    overlap: int = 200,
):
    """Split long text while preserving source substrings."""

    if max_chars <= overlap:
        raise ValueError("Invalid chunk size or overlap.")

    start = 0

    while start < len(text):

        end = min(start + max_chars, len(text))

        if end < len(text):

            boundary = text.rfind(
                "\n",
                start + max_chars // 2,
                end,
            )

            if boundary > start:
                end = boundary + 1

        chunk = text[start:end]

        if chunk.strip():
            yield start, end, chunk

        if end == len(text):
            break

        start = max(start + 1, end - overlap)


def add_text_blocks(
    result: DocumentResult,
    location: str,
    text: str,
    method: str,
    metadata: dict | None = None,
):

    chunks = list(split_text(text))

    for index, (start, end, chunk) in enumerate(
        chunks,
        start=1,
    ):

        block_location = location

        if len(chunks) > 1:
            block_location += f", segment {index}"

        add_block(
            result,
            block_location,
            chunk,
            method,
            {
                **(metadata or {}),
                "segment": index,
                "start_char": start,
                "end_char": end,
            },
        )


# ============================================================
# JSON parser
# ============================================================


def json_pointer_part(value: str) -> str:

    return value.replace("~", "~0").replace("/", "~1")


def walk_json(value: Any, pointer: str = ""):

    if isinstance(value, dict):

        if not value:
            yield pointer, value

        for key, child in value.items():

            child_pointer = (
                f"{pointer}/{json_pointer_part(str(key))}"
            )

            yield from walk_json(child, child_pointer)

    elif isinstance(value, list):

        if not value:
            yield pointer, value

        for index, child in enumerate(value):

            yield from walk_json(
                child,
                f"{pointer}/{index}",
            )

    else:

        yield pointer, value


def parse_json(
    path: Path,
    data_dir: Path,
) -> DocumentResult:

    start = time.perf_counter()
    result = new_result(path, data_dir)

    try:

        with path.open(
            "r",
            encoding="utf-8-sig",
        ) as file:

            document = json.load(file)

        if not isinstance(document, dict) or not document:

            raise ValueError(
                "Expected a non-empty JSON object."
            )

        field_count = 0

        for pointer, value in walk_json(document):

            field_count += 1
            location = pointer or "/"

            if isinstance(value, str):

                text = value

            else:

                text = json.dumps(
                    value,
                    ensure_ascii=False,
                )

            if not text.strip():
                text = json.dumps(value, ensure_ascii=False)

            add_text_blocks(
                result,
                location,
                text,
                "json_field",
                {
                    "json_pointer": pointer,
                    "value_type": type(value).__name__,
                    "value": value if len(text) <= MAX_BLOCK_CHARS
                    else None,
                    "value_chunked": len(text) > MAX_BLOCK_CHARS,
                },
            )

        result.metadata["top_level_keys"] = list(
            document.keys()
        )

        result.metadata["field_count"] = field_count

    except Exception as exc:

        add_issue(
            result,
            str(exc),
            severity="error",
        )

    result.elapsed_seconds = round(
        time.perf_counter() - start,
        6,
    )

    return result


# ============================================================
# PDF parser
# ============================================================


def ocr_pdf_page(
    page,
    language: str,
    dpi: int,
    psm: int = 3,
) -> str:

    pixmap = page.get_pixmap(
        dpi=dpi,
        colorspace=fitz.csGRAY,
        alpha=False,
    )

    with Image.frombytes(
        "L",
        (pixmap.width, pixmap.height),
        pixmap.samples,
    ) as image:

        text = pytesseract.image_to_string(
            image,
            lang=language,
            config=f"--psm {psm}",
            timeout=120,
        )

    return text


def looks_like_procurement_table(text: str) -> bool:
    """Detect likely procurement tables from primary OCR text."""
    normalized = " ".join(text.lower().split())
    indicators = [
        r"\bquantity\b", r"\bunit price\b", r"\bunit\b",
        r"\bamount\b", r"\bline item\b", r"\bitem number\b",
        r"\bpart number\b", r"\bextended price\b",
        r"\bsupplies\s*/?\s*services\b",
    ]
    return sum(bool(re.search(p, normalized)) for p in indicators) >= 3


def parse_pdf(
    path: Path,
    data_dir: Path,
    ocr_language: str = "eng",
    ocr_dpi: int = 250,
) -> DocumentResult:

    start = time.perf_counter()
    result = new_result(path, data_dir)

    native_pages = 0
    ocr_pages = 0
    supplementary_ocr_pages = 0
    supplementary_ocr_failures = 0
    failed_pages = 0
    empty_pages = 0

    try:

        with fitz.open(path) as document:

            result.metadata["total_pages"] = len(document)

            if document.needs_pass:

                raise ValueError(
                    "Password-protected PDF."
                )

            for page_index in range(len(document)):

                page_number = page_index + 1
                location = f"Page {page_number}"

                try:

                    page = document[page_index]

                    native_text = page.get_text(
                        "text",
                        sort=True,
                    )

                    native_chars = len(
                        re.sub(r"\s+", "", native_text)
                    )

                    # Preserve native text whenever present.

                    if native_text.strip():

                        add_text_blocks(
                            result,
                            location,
                            native_text,
                            "native_text",
                            {
                                "page_number": page_number,
                            },
                        )

                        native_pages += 1

                    # OCR short-text pages or pages containing
                    # a substantial raster image.

                    page_area = max(
                        1.0,
                        page.rect.get_area(),
                    )

                    image_coverage = 0.0

                    for info in page.get_image_info():

                        rectangle = (
                            fitz.Rect(info["bbox"])
                            & page.rect
                        )

                        image_coverage += (
                            rectangle.get_area() / page_area
                        )

                    needs_ocr = (
                        native_chars < MIN_NATIVE_PDF_CHARS
                        or image_coverage >= 0.5
                    )

                    if needs_ocr:

                        try:

                            ocr_text = ocr_pdf_page(
                                page,
                                ocr_language,
                                ocr_dpi,
                            )

                            ocr_pages += 1

                            if ocr_text.strip():

                                add_text_blocks(
                                    result,
                                    location,
                                    ocr_text,
                                    "ocr",
                                    {
                                        "page_number": page_number,
                                        "ocr_dpi": ocr_dpi,
                                        "ocr_language": ocr_language,
                                        "ocr_psm": 3,
                                        "ocr_pass": "primary",
                                        "requires_review": True,
                                    },
                                )

                                if looks_like_procurement_table(ocr_text):
                                    try:
                                        table_dpi = max(300, ocr_dpi)
                                        table_text = ocr_pdf_page(
                                            page, ocr_language, table_dpi, psm=6
                                        )
                                        supplementary_ocr_pages += 1
                                        if not table_text.strip():
                                            raise ValueError("No readable supplementary text.")
                                        if " ".join(table_text.split()) != " ".join(ocr_text.split()):
                                            add_text_blocks(
                                                result,
                                                f"{location}, supplementary table OCR",
                                                table_text,
                                                "ocr",
                                                {
                                                    "page_number": page_number,
                                                    "ocr_dpi": table_dpi,
                                                    "ocr_language": ocr_language,
                                                    "ocr_psm": 6,
                                                    "ocr_pass": "table_supplement",
                                                    "requires_review": True,
                                                },
                                            )
                                    except Exception as exc:
                                        supplementary_ocr_failures += 1
                                        add_issue(
                                            result,
                                            f"Supplementary table OCR failed: {exc}",
                                            location,
                                        )

                            elif not native_text.strip():

                                empty_pages += 1

                                add_issue(
                                    result,
                                    "No readable text extracted; "
                                    "page may be blank or unreadable.",
                                    location,
                                )

                        except Exception as exc:

                            failed_pages += 1

                            add_issue(
                                result,
                                f"OCR failed: {exc}",
                                location,
                                severity="error",
                            )

                except Exception as exc:

                    failed_pages += 1

                    add_issue(
                        result,
                        f"Page extraction failed: {exc}",
                        location,
                        severity="error",
                    )

    except Exception as exc:

        add_issue(
            result,
            str(exc),
            severity="error",
        )

    result.metadata.update(
        {
            "native_text_pages": native_pages,
            "ocr_processed_pages": ocr_pages,
            "supplementary_ocr_pages": supplementary_ocr_pages,
            "supplementary_ocr_failures": supplementary_ocr_failures,
            "failed_pages": failed_pages,
            "empty_or_unreadable_pages": empty_pages,
        }
    )

    result.elapsed_seconds = round(
        time.perf_counter() - start,
        6,
    )

    return result


# ============================================================
# DOCX parser
# ============================================================


def iter_word_blocks(parent):
    """Preserve paragraph and table order."""

    if hasattr(parent, "element") and hasattr(
        parent.element,
        "body",
    ):

        element = parent.element.body

    else:

        element = parent._element

    for child in element.iterchildren():

        if child.tag == qn("w:p"):

            yield Paragraph(child, parent)

        elif child.tag == qn("w:tbl"):

            yield Table(child, parent)


def extract_word_table(
    table,
    result: DocumentResult,
    table_location: str,
    heading: str = "",
):

    for row_number, row in enumerate(
        table.rows,
        start=1,
    ):

        cells = []

        for column_number, cell in enumerate(
            row.cells,
            start=1,
        ):

            cells.append(
                {
                    "column": column_number,
                    "text": cell.text,
                }
            )

        text = " | ".join(
            cell["text"] for cell in cells
        )

        if not any(
            cell["text"].strip() for cell in cells
        ):

            continue

        location = (
            f"{table_location}, Row {row_number}"
        )

        add_text_blocks(
            result,
            location,
            text,
            "table",
            {
                "row_number": row_number,
                "table_location": table_location,
                "heading": heading,
                "cells": cells,
            },
        )

        # Preserve nested tables separately.

        seen_cells = set()

        for column_number, cell in enumerate(
            row.cells,
            start=1,
        ):

            if cell._tc in seen_cells:
                continue

            seen_cells.add(cell._tc)

            for nested_number, nested in enumerate(
                cell.tables,
                start=1,
            ):

                extract_word_table(
                    nested,
                    result,
                    (
                        f"{location}, Cell {column_number}, "
                        f"Nested Table {nested_number}"
                    ),
                    heading,
                )


def parse_docx(
    path: Path,
    data_dir: Path,
) -> DocumentResult:

    start = time.perf_counter()
    result = new_result(path, data_dir)

    paragraph_count = 0
    table_count = 0
    heading = ""

    try:

        document = Document(path)

        for block in iter_word_blocks(document):

            if isinstance(block, Paragraph):

                paragraph_count += 1

                text = block.text

                style = (
                    block.style.name
                    if block.style
                    else ""
                )

                if style.lower().startswith("heading"):

                    heading = text

                add_text_blocks(
                    result,
                    f"Paragraph {paragraph_count}",
                    text,
                    "paragraph",
                    {
                        "paragraph_number": paragraph_count,
                        "style": style,
                        "heading": heading,
                    },
                )

            elif isinstance(block, Table):

                table_count += 1

                extract_word_table(
                    block,
                    result,
                    f"Table {table_count}",
                    heading,
                )

        # Headers and footers may contain identifiers,
        # amendment information or other requirements.

        seen_parts = set()

        for section_number, section in enumerate(
            document.sections,
            start=1,
        ):

            containers = [
                ("Header", section.header),
                ("Footer", section.footer),
                ("First Page Header", section.first_page_header),
                ("First Page Footer", section.first_page_footer),
                ("Even Page Header", section.even_page_header),
                ("Even Page Footer", section.even_page_footer),
            ]

            for label, container in containers:

                part_name = str(container.part.partname)

                if part_name in seen_parts:
                    continue

                seen_parts.add(part_name)

                paragraph_number = 0
                local_table_number = 0

                for block in iter_word_blocks(container):

                    prefix = f"Section {section_number}, {label}"

                    if isinstance(block, Paragraph):

                        paragraph_number += 1

                        add_text_blocks(
                            result,
                            f"{prefix}, Paragraph {paragraph_number}",
                            block.text,
                            "paragraph",
                            {"document_part": part_name},
                        )

                    elif isinstance(block, Table):

                        local_table_number += 1

                        extract_word_table(
                            block,
                            result,
                            f"{prefix}, Table {local_table_number}",
                        )

        if document.inline_shapes:

            add_issue(
                result,
                "Document contains inline graphics. "
                "Image-only content was not OCR-processed.",
            )

        result.metadata.update(
            {
                "body_paragraphs": paragraph_count,
                "body_tables": table_count,
                "sections": len(document.sections),
                "inline_shapes": len(document.inline_shapes),
            }
        )

    except Exception as exc:

        add_issue(
            result,
            str(exc),
            severity="error",
        )

    result.elapsed_seconds = round(
        time.perf_counter() - start,
        6,
    )

    return result


# ============================================================
# XLSX parser
# ============================================================


def json_safe_value(value):

    if isinstance(
        value,
        (datetime, date, datetime_time),
    ):

        return value.isoformat()

    if value is None or isinstance(
        value,
        (str, int, float, bool),
    ):

        return value

    return str(value)


def display_cell_value(
    value,
    number_format: str,
) -> str:
    """Preserve simple numeric formats such as 1.10."""

    if value is None:
        return ""

    if isinstance(value, bool):
        return str(value)

    if isinstance(value, (int, float)):

        if re.fullmatch(r"0+", number_format):

            if float(value).is_integer():

                return str(int(value)).zfill(
                    len(number_format)
                )

        if re.fullmatch(r"0+\.0+", number_format):

            decimal_places = len(
                number_format.split(".")[1]
            )

            return f"{value:.{decimal_places}f}"

    return str(json_safe_value(value))


def parse_xlsx(
    path: Path,
    data_dir: Path,
) -> DocumentResult:

    start = time.perf_counter()
    result = new_result(path, data_dir)

    formula_book = None
    value_book = None

    sheet_summaries = []

    try:

        # Read twice to preserve formulas and stored results.

        formula_book = load_workbook(
            path,
            data_only=False,
            read_only=True,
            keep_links=False,
        )

        value_book = load_workbook(
            path,
            data_only=True,
            read_only=True,
            keep_links=False,
        )

        for sheet in formula_book.worksheets:

            value_sheet = value_book[sheet.title]

            # Avoid relying exclusively on potentially
            # incorrect worksheet dimension metadata.

            sheet.reset_dimensions()
            value_sheet.reset_dimensions()

            row_count = 0
            formula_count = 0
            missing_cache_count = 0

            formula_rows = sheet.iter_rows()
            value_rows = value_sheet.iter_rows()

            for row_number, (formula_row, value_row) in enumerate(
                zip(formula_rows, value_rows),
                start=1,
            ):

                cells = []

                for column_number, formula_cell in enumerate(
                    formula_row,
                    start=1,
                ):

                    original_value = formula_cell.value

                    if original_value is None:
                        continue

                    coordinate = (
                        f"{get_column_letter(column_number)}"
                        f"{row_number}"
                    )

                    is_formula = (
                        formula_cell.data_type == "f"
                    )

                    number_format = (
                        formula_cell.number_format
                        or "General"
                    )

                    cached_value = None

                    if column_number <= len(value_row):

                        cached_value = value_row[
                            column_number - 1
                        ].value

                    if is_formula:

                        formula_count += 1

                        if cached_value is None:

                            missing_cache_count += 1

                            display = (
                                f"{original_value} "
                                "[cached value unavailable]"
                            )

                        else:

                            display = display_cell_value(
                                cached_value,
                                number_format,
                            )

                    else:

                        display = display_cell_value(
                            original_value,
                            number_format,
                        )

                    cells.append(
                        {
                            "coordinate": coordinate,
                            "column_number": column_number,
                            "value": json_safe_value(
                                cached_value
                                if is_formula
                                else original_value
                            ),
                            "display_value": display,
                            "formula": (
                                json_safe_value(original_value)
                                if is_formula
                                else None
                            ),
                            "cached_value": (
                                json_safe_value(cached_value)
                                if is_formula
                                else None
                            ),
                            "number_format": number_format,
                            "data_type": formula_cell.data_type,
                        }
                    )

                if not cells:
                    continue

                row_count += 1

                first_cell = cells[0]["coordinate"]
                last_cell = cells[-1]["coordinate"]

                location = (
                    f"'{sheet.title}'!"
                    f"{first_cell}:{last_cell}"
                )

                text_parts = []

                for cell in cells:

                    part = (
                        f"{cell['coordinate']}: "
                        f"{cell['display_value']}"
                    )

                    if (
                        cell["formula"] is not None
                        and cell["cached_value"] is not None
                    ):

                        part += (
                            f" [formula: {cell['formula']}]"
                        )

                    text_parts.append(part)

                add_text_blocks(
                    result,
                    location,
                    " | ".join(text_parts),
                    "spreadsheet",
                    {
                        "sheet_name": sheet.title,
                        "sheet_state": sheet.sheet_state,
                        "row_number": row_number,
                        "cells": cells,
                    },
                )

            sheet_summaries.append(
                {
                    "sheet_name": sheet.title,
                    "sheet_state": sheet.sheet_state,
                    "nonempty_rows": row_count,
                    "formula_count": formula_count,
                    "missing_formula_caches": missing_cache_count,
                }
            )

            if missing_cache_count:

                add_issue(
                    result,
                    f"{missing_cache_count} formula cells "
                    "have no stored result. "
                    "Formulas were preserved but not evaluated.",
                    f"Sheet: {sheet.title}",
                )

        result.metadata["sheets"] = sheet_summaries

    except Exception as exc:

        add_issue(
            result,
            str(exc),
            severity="error",
        )

    finally:

        if formula_book is not None:
            formula_book.close()

        if value_book is not None:
            value_book.close()

    result.elapsed_seconds = round(
        time.perf_counter() - start,
        6,
    )

    return result


# ============================================================
# Unified ingestion pipeline
# ============================================================


def discover_documents(data_dir: Path):

    documents = []

    for directory in sorted(data_dir.iterdir()):

        if not directory.is_dir():
            continue

        notice = directory / "notice.json"

        if notice.is_file():
            documents.append(notice)

        attachments = directory / "attachments"

        if not attachments.is_dir():
            continue

        for path in sorted(attachments.rglob("*")):

            if path.is_file():

                documents.append(path)

    return documents


def parse_document(
    path: Path,
    data_dir: Path,
    ocr_language: str,
    ocr_dpi: int,
):

    extension = path.suffix.lower()

    if extension == ".json":
        return parse_json(path, data_dir)

    if extension == ".pdf":

        return parse_pdf(
            path,
            data_dir,
            ocr_language,
            ocr_dpi,
        )

    if extension == ".docx":
        return parse_docx(path, data_dir)

    if extension == ".xlsx":
        return parse_xlsx(path, data_dir)

    raise ValueError(
        f"Unsupported document type: {extension}"
    )


def ingest_dataset(
    data_dir: Path,
    output_path: Path,
    audit_path: Path,
    ocr_language: str = "eng",
    ocr_dpi: int = 250,
):

    start = time.perf_counter()

    data_dir = data_dir.resolve()

    process = psutil.Process()

    sampled_peak_rss = process.memory_info().rss

    # Integrity gate: do not ingest an invalid dataset.

    integrity = verify_dataset(data_dir)

    if not integrity["passed"]:

        raise RuntimeError(
            "Dataset integrity verification failed. "
            "Ingestion stopped."
        )

    documents = discover_documents(data_dir)

    if not documents:

        raise RuntimeError(
            "No procurement documents found."
        )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    audit_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    summaries = []
    status_counts = Counter()
    format_counts = Counter()
    method_counts = Counter()
    solicitation_counts = Counter()

    total_blocks = 0

    print("\n===== DOCUMENT INGESTION =====")

    with output_path.open(
        "w",
        encoding="utf-8",
    ) as output:

        for index, path in enumerate(
            documents,
            start=1,
        ):

            relative_path = path.relative_to(
                data_dir
            ).as_posix()

            print(
                f"\n[{index}/{len(documents)}] "
                f"Parsing {relative_path}",
                flush=True,
            )

            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:

                summaries.append(
                    {
                        "source_file": relative_path,
                        "status": "unsupported",
                    }
                )

                status_counts["unsupported"] += 1

                continue

            result = parse_document(
                path,
                data_dir,
                ocr_language,
                ocr_dpi,
            )

            for block in result.blocks:

                output.write(
                    block.model_dump_json() + "\n"
                )

                method_counts[
                    block.extraction_method
                ] += 1

                solicitation_counts[
                    block.solicitation_id
                ] += 1

            total_blocks += len(result.blocks)

            status_counts[result.status] += 1

            format_counts[result.source_type] += 1

            sampled_peak_rss = max(
                sampled_peak_rss,
                process.memory_info().rss,
            )

            summaries.append(
                {
                    "solicitation_id": result.solicitation_id,
                    "source_file": result.source_file,
                    "source_type": result.source_type,
                    "status": result.status,
                    "evidence_blocks": len(result.blocks),
                    "elapsed_seconds": result.elapsed_seconds,
                    "metadata": result.metadata,
                    "issues": [
                        issue.model_dump()
                        for issue in result.issues
                    ],
                }
            )

            print(
                f"  [{result.status.upper()}] "
                f"blocks={len(result.blocks)} | "
                f"time={result.elapsed_seconds:.2f}s"
            )

            for issue in result.issues:

                print(
                    f"  [{issue.severity.upper()}] "
                    f"{issue.location or 'Document'}: "
                    f"{issue.message}"
                )

    elapsed = time.perf_counter() - start

    audit = {
        "documents_discovered": len(documents),
        "document_status_counts": dict(status_counts),
        "document_format_counts": dict(format_counts),
        "total_evidence_blocks": total_blocks,
        "extraction_method_counts": dict(method_counts),
        "solicitation_evidence_counts": dict(
            solicitation_counts
        ),
        "elapsed_seconds": round(elapsed, 3),
        "sampled_python_rss_mb": round(
            sampled_peak_rss / (1024 ** 2),
            2,
        ),
        "memory_measurement_limitation": (
            "Python RSS sampled after each document. "
            "Not a true peak measurement and excludes "
            "Tesseract subprocess memory."
        ),
        "documents": summaries,
    }

    audit_path.write_text(
        json.dumps(
            audit,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n===== INGESTION SUMMARY =====")

    print("Documents discovered:", len(documents))

    print("Document statuses:", dict(status_counts))

    print("Document formats:", dict(format_counts))

    print("Evidence blocks:", total_blocks)

    print("Extraction methods:", dict(method_counts))

    print("Solicitations:", len(solicitation_counts))

    print("Elapsed seconds:", round(elapsed, 3))

    print(
        "Sampled Python RSS (MB):",
        audit["sampled_python_rss_mb"],
    )

    print("Evidence output:", output_path)

    print("Coverage audit:", audit_path)

    return audit


def main():

    settings = load_settings()

    parser = argparse.ArgumentParser(
        description="Parse procurement evidence files."
    )

    parser.add_argument(
        "--data-dir",
        type=Path,
        default=settings.data_dir,
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / ".cache" / "evidence.jsonl",
    )

    parser.add_argument(
        "--audit",
        type=Path,
        default=(
            PROJECT_ROOT
            / "benchmarks"
            / "ingestion_audit.json"
        ),
    )

    args = parser.parse_args()

    try:

        audit = ingest_dataset(
            data_dir=args.data_dir,
            output_path=args.output,
            audit_path=args.audit,
            ocr_language=settings.ocr_language,
            ocr_dpi=settings.ocr_dpi,
        )

    except Exception as exc:

        print(f"Ingestion failed: {exc}")

        return 1

    statuses = audit["document_status_counts"]

    if any(
        statuses.get(status, 0)
        for status in ("failed", "partial", "unsupported")
    ):

        print(
            "\nIngestion completed with extraction issues. "
            "Review the coverage audit."
        )

        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())