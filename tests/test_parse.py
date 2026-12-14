"""Regression tests for multi-format evidence extraction."""

import json

import pymupdf as fitz

from docx import Document
from openpyxl import Workbook

from qr.schemas import EvidenceBlock
from qr.parse import (
    parse_json,
    parse_pdf,
    parse_docx,
    parse_xlsx,
    split_text,
    discover_documents,
)


def create_source(tmp_path, filename):

    data_dir = tmp_path / "data"

    directory = (
        data_dir
        / "TEST-001"
        / "attachments"
    )

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    return data_dir, directory / filename


def create_notice(tmp_path, content):

    data_dir = tmp_path / "data"

    directory = data_dir / "TEST-001"

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    path = directory / "notice.json"

    path.write_text(
        json.dumps(content),
        encoding="utf-8",
    )

    return data_dir, path


def test_json_scalar_fields(tmp_path):

    data_dir, path = create_notice(
        tmp_path,
        {
            "title": "Synthetic notice",
            "quantity": 37,
        },
    )

    result = parse_json(path, data_dir)

    assert result.status == "success"

    fields = {
        block.location: block.metadata["value"]
        for block in result.blocks
    }

    assert fields["/title"] == "Synthetic notice"
    assert fields["/quantity"] == 37


def test_json_nested_fields(tmp_path):

    data_dir, path = create_notice(
        tmp_path,
        {
            "contacts": [
                {"name": "Test contact"}
            ]
        },
    )

    result = parse_json(path, data_dir)

    assert result.blocks[0].location == (
        "/contacts/0/name"
    )


def test_json_null_preserved(tmp_path):

    data_dir, path = create_notice(
        tmp_path,
        {"responseDeadline": None},
    )

    result = parse_json(path, data_dir)

    assert result.blocks[0].metadata["value"] is None
    assert result.blocks[0].text == "null"


def test_json_pointer_escaping(tmp_path):

    data_dir, path = create_notice(
        tmp_path,
        {"a/b": {"x~y": 10}},
    )

    result = parse_json(path, data_dir)

    assert result.blocks[0].location == "/a~1b/x~0y"


def test_malformed_json(tmp_path):

    data_dir, path = create_notice(
        tmp_path,
        {"title": "Synthetic"},
    )

    path.write_text(
        "{invalid JSON",
        encoding="utf-8",
    )

    result = parse_json(path, data_dir)

    assert result.status == "failed"
    assert len(result.issues) == 1


def test_stable_evidence_identifier():

    arguments = {
        "solicitation_id": "TEST-001",
        "source_file": "TEST-001/notice.json",
        "source_type": "json",
        "location": "/quantity",
        "text": "37",
        "extraction_method": "json_field",
    }

    first = EvidenceBlock.create(**arguments)
    second = EvidenceBlock.create(**arguments)

    assert first.evidence_id == second.evidence_id


def test_identifier_changes_with_text():

    arguments = {
        "solicitation_id": "TEST-001",
        "source_file": "TEST-001/notice.json",
        "source_type": "json",
        "location": "/quantity",
        "text": "37",
        "extraction_method": "json_field",
    }

    first = EvidenceBlock.create(**arguments)

    arguments["text"] = "50"

    second = EvidenceBlock.create(**arguments)

    assert first.evidence_id != second.evidence_id


def test_chunking_preserves_source_text():

    text = "Procurement requirements.\n" * 500

    chunks = list(split_text(text))

    assert len(chunks) > 1

    for start, end, chunk in chunks:

        assert chunk == text[start:end]
        assert len(chunk) <= 3500

    assert chunks[0][0] == 0
    assert chunks[-1][1] == len(text)


def test_pdf_native_text(tmp_path):

    data_dir, path = create_source(
        tmp_path,
        "requirements.pdf",
    )

    with fitz.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "The requested procurement quantity is "
            "37 business laptops for the test office.",
        )

        document.save(path)

    result = parse_pdf(path, data_dir)

    assert result.status == "success"

    assert result.metadata["total_pages"] == 1

    assert result.blocks[0].location == "Page 1"

    assert result.blocks[0].extraction_method == (
        "native_text"
    )

    assert "37 business laptops" in result.blocks[0].text


def test_pdf_ocr_fallback(tmp_path, monkeypatch):

    data_dir, path = create_source(
        tmp_path,
        "scanned.pdf",
    )

    with fitz.open() as document:

        document.new_page()

        document.save(path)

    monkeypatch.setattr(
        "qr.parse.ocr_pdf_page",
        lambda page, language, dpi: (
            "Scanned quantity: 37 EA"
        ),
    )

    result = parse_pdf(path, data_dir)

    assert result.status == "success"

    assert result.blocks[0].extraction_method == "ocr"

    assert result.blocks[0].metadata["requires_review"]

    assert "37 EA" in result.blocks[0].text


def test_pdf_ocr_failure(tmp_path, monkeypatch):

    data_dir, path = create_source(
        tmp_path,
        "scanned.pdf",
    )

    with fitz.open() as document:

        document.new_page()

        document.save(path)

    def fail_ocr(*args, **kwargs):

        raise RuntimeError("Synthetic OCR failure")

    monkeypatch.setattr(
        "qr.parse.ocr_pdf_page",
        fail_ocr,
    )

    result = parse_pdf(path, data_dir)

    assert result.status == "failed"

    assert result.metadata["failed_pages"] == 1

    assert result.issues[0].severity == "error"


def test_docx_paragraph_and_table_order(tmp_path):

    data_dir, path = create_source(
        tmp_path,
        "requirements.docx",
    )

    document = Document()

    document.add_heading("Technical Requirements", level=1)

    document.add_paragraph("Before table")

    table = document.add_table(rows=1, cols=2)

    table.cell(0, 0).text = "Quantity"
    table.cell(0, 1).text = "37"

    document.add_paragraph("After table")

    document.save(path)

    result = parse_docx(path, data_dir)

    assert result.status == "success"

    texts = [block.text for block in result.blocks]

    assert texts.index("Before table") < texts.index(
        "Quantity | 37"
    )

    assert texts.index("Quantity | 37") < texts.index(
        "After table"
    )


def test_docx_table_provenance(tmp_path):

    data_dir, path = create_source(
        tmp_path,
        "table.docx",
    )

    document = Document()

    table = document.add_table(rows=1, cols=2)

    table.cell(0, 0).text = "ABC-123"
    table.cell(0, 1).text = "37"

    document.save(path)

    result = parse_docx(path, data_dir)

    block = result.blocks[0]

    assert block.location == "Table 1, Row 1"

    assert block.metadata["cells"][0]["text"] == "ABC-123"

    assert block.metadata["cells"][1]["text"] == "37"


def test_xlsx_cell_coordinates(tmp_path):

    data_dir, path = create_source(
        tmp_path,
        "pricing.xlsx",
    )

    workbook = Workbook()

    sheet = workbook.active
    sheet.title = "Pricing"

    sheet["A1"] = "ABC-123"
    sheet["B1"] = "Business laptop"
    sheet["C1"] = 37

    workbook.save(path)
    workbook.close()

    result = parse_xlsx(path, data_dir)

    assert result.status == "success"

    block = result.blocks[0]

    assert block.location == "'Pricing'!A1:C1"

    assert block.metadata["cells"][2]["value"] == 37

    assert block.metadata["cells"][2]["coordinate"] == "C1"


def test_xlsx_hidden_sheet(tmp_path):

    data_dir, path = create_source(
        tmp_path,
        "pricing.xlsx",
    )

    workbook = Workbook()

    workbook.active["A1"] = "Visible"

    hidden = workbook.create_sheet("Hidden Data")

    hidden.sheet_state = "hidden"

    hidden["A1"] = "Hidden requirement"

    workbook.save(path)
    workbook.close()

    result = parse_xlsx(path, data_dir)

    assert any(
        block.metadata["sheet_state"] == "hidden"
        and "Hidden requirement" in block.text
        for block in result.blocks
    )


def test_xlsx_formatted_line_number(tmp_path):

    data_dir, path = create_source(
        tmp_path,
        "pricing.xlsx",
    )

    workbook = Workbook()

    sheet = workbook.active

    sheet["A1"] = 1.1

    sheet["A1"].number_format = "0.00"

    workbook.save(path)
    workbook.close()

    result = parse_xlsx(path, data_dir)

    cell = result.blocks[0].metadata["cells"][0]

    assert cell["value"] == 1.1

    assert cell["display_value"] == "1.10"


def test_xlsx_formula_without_cache(tmp_path):

    data_dir, path = create_source(
        tmp_path,
        "pricing.xlsx",
    )

    workbook = Workbook()

    sheet = workbook.active

    sheet["A1"] = 10
    sheet["A2"] = 20
    sheet["A3"] = "=SUM(A1:A2)"

    workbook.save(path)
    workbook.close()

    result = parse_xlsx(path, data_dir)

    formula_block = next(
        block
        for block in result.blocks
        if block.metadata["row_number"] == 3
    )

    cell = formula_block.metadata["cells"][0]

    assert cell["formula"] == "=SUM(A1:A2)"

    assert cell["cached_value"] is None

    assert result.status == "partial"

    assert len(result.issues) >= 1


def test_discovery_excludes_examples(tmp_path):

    data_dir, notice = create_notice(
        tmp_path,
        {"title": "Synthetic notice"},
    )

    _, attachment = create_source(
        tmp_path,
        "requirements.pdf",
    )

    attachment.touch()

    examples = data_dir / "examples"

    examples.mkdir()

    example = examples / "answers.json"

    example.write_text(
        '{"answer": 37}',
        encoding="utf-8",
    )

    documents = discover_documents(data_dir)

    assert notice in documents

    assert attachment in documents

    assert example not in documents

def test_procurement_table_detection():

    from qr.parse import looks_like_procurement_table

    text = (
        "Item Supplies / Services "
        "Quantity Unit Unit Price Amount"
    )

    assert looks_like_procurement_table(text)


def test_non_table_text_detection():

    from qr.parse import looks_like_procurement_table

    text = (
        "All questions must be submitted "
        "to the contracting officer."
    )

    assert not looks_like_procurement_table(text)


def test_supplementary_table_ocr(tmp_path, monkeypatch):

    data_dir, path = create_source(
        tmp_path,
        "scanned_table.pdf",
    )

    with fitz.open() as document:

        document.new_page()

        document.save(path)

    calls = []

    def mock_ocr(page, language, dpi, psm=3):

        calls.append((dpi, psm))

        if psm == 6:

            return "0001 Spectrum Analyzer 1 Lot"

        return (
            "Item Supplies / Services "
            "Quantity Unit Unit Price Amount "
            "Spectrum Analyzer"
        )

    monkeypatch.setattr(
        "qr.parse.ocr_pdf_page",
        mock_ocr,
    )

    result = parse_pdf(path, data_dir)

    assert result.status == "success"

    assert calls == [(250, 3), (300, 6)]

    supplementary = [
        block
        for block in result.blocks
        if block.metadata.get("ocr_pass")
        == "table_supplement"
    ]

    assert len(supplementary) == 1

    assert "1 Lot" in supplementary[0].text

    assert supplementary[0].metadata["ocr_psm"] == 6

    assert supplementary[0].metadata["requires_review"]


def test_supplementary_ocr_failure(tmp_path, monkeypatch):

    data_dir, path = create_source(
        tmp_path,
        "scanned_table.pdf",
    )

    with fitz.open() as document:

        document.new_page()

        document.save(path)

    def mock_ocr(page, language, dpi, psm=3):

        if psm == 6:

            raise RuntimeError(
                "Synthetic supplementary OCR failure"
            )

        return (
            "Item Supplies / Services "
            "Quantity Unit Unit Price Amount"
        )

    monkeypatch.setattr(
        "qr.parse.ocr_pdf_page",
        mock_ocr,
    )

    result = parse_pdf(path, data_dir)

    assert result.status == "partial"

    assert len(result.blocks) >= 1

    assert any(
        "Supplementary table OCR failed" in issue.message
        for issue in result.issues
    )