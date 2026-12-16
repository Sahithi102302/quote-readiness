
"""Tests for structured procurement intake schemas."""

import pytest

from pydantic import ValidationError

from qr.intake_schema import (
    INTAKE_FIELDS,
    IntakeSource,
    IntakeSheet,
    FieldEntry,
    Deadline,
    LineItem,
    validate_field_value,
)


def source():

    return IntakeSource(
        file="notice.json",
        location="/example",
        quote="Example supporting evidence",
        evidence_id="ev_test",
    )


def test_exact_field_count():

    assert len(INTAKE_FIELDS) == 24
    assert len(set(INTAKE_FIELDS)) == 24


def test_empty_intake():

    sheet = IntakeSheet.empty("synthetic")

    assert len(sheet.fields) == 24

    assert all(
        entry.value is None
        for entry in sheet.fields.values()
    )

    assert sheet.summary()["status_counts"]["unverified"] == 24


def test_missing_required_field():

    sheet = IntakeSheet.empty("synthetic")

    data = sheet.model_dump()
    del data["fields"]["title"]

    with pytest.raises(ValidationError):
        IntakeSheet.model_validate(data)


def test_unexpected_field():

    sheet = IntakeSheet.empty("synthetic")

    data = sheet.model_dump()

    data["fields"]["unknown"] = {
        "status": "unverified",
        "reason": "Not investigated",
    }

    with pytest.raises(ValidationError):
        IntakeSheet.model_validate(data)


def test_confirmed_requires_source():

    with pytest.raises(ValidationError):

        FieldEntry(
            value="Example",
            status="confirmed",
        )


def test_confirmed_cannot_be_null():

    with pytest.raises(ValidationError):

        FieldEntry(
            value=None,
            status="confirmed",
            sources=[source()],
        )


def test_record_confirmed_field():

    sheet = IntakeSheet.empty("synthetic")

    sheet.record(
        "title",
        FieldEntry(
            value="Example solicitation",
            status="confirmed",
            sources=[source()],
        ),
    )

    assert sheet.fields["title"].value == (
        "Example solicitation"
    )

    assert sheet.summary()["non_null_fields"] == 1


def test_missing_requires_inspected_sources():

    with pytest.raises(ValidationError):

        FieldEntry(
            status="not_found",
            reason="No value located",
        )


def test_missing_field():

    entry = FieldEntry(
        value=None,
        status="not_found",
        reason="Not found in inspected evidence",
        inspected_sources=["notice.json"],
    )

    assert entry.value is None


def test_valid_deadline():

    deadline = Deadline(
        datetime="2026-08-18T11:00:00-05:00",
        timezone="CDT",
    )

    assert deadline.timezone == "CDT"


def test_deadline_without_offset():

    with pytest.raises(ValidationError):

        Deadline(
            datetime="2026-08-18T11:00:00",
            timezone="CDT",
        )


def test_invalid_naics():

    with pytest.raises(ValueError):

        validate_field_value(
            "naics_code",
            "33451",
        )


def test_valid_naics():

    assert validate_field_value(
        "naics_code",
        "334511",
    ) == "334511"


def test_line_number_preserved():

    item = LineItem(
        line_number="0001",
        description="Synthetic test item",
        quantity=1,
        unit="EA",
        sources=[source()],
    )

    assert item.line_number == "0001"


def test_negative_quantity_rejected():

    with pytest.raises(ValidationError):

        LineItem(
            line_number="0001",
            description="Synthetic test item",
            quantity=-1,
            sources=[source()],
        )


def test_invalid_brand_requirement():

    with pytest.raises(ValidationError):

        validate_field_value(
            "brand_requirement",
            {
                "requirement": "unknown_category"
            },
        )


def test_unresolved_conflict_requires_null():

    with pytest.raises(ValidationError):

        FieldEntry(
            value="Unsupported selection",
            status="conflicting",
            sources=[source(), source()],
            reason="Competing values",
        )


def test_amendments_sorted():

    result = validate_field_value(
        "amendments",
        [
            {
                "identifier": "0002",
                "date": "2026-08-12",
                "what_changed": "Second amendment",
                "sources": [source().model_dump()],
            },
            {
                "identifier": "0001",
                "date": "2026-08-10",
                "what_changed": "First amendment",
                "sources": [source().model_dump()],
            },
        ],
    )

    assert result[0]["identifier"] == "0001"
    assert result[1]["identifier"] == "0002"


def test_source_path_traversal_rejected():

    with pytest.raises(ValidationError):

        IntakeSource(
            file="../secret.txt",
            location="line 1",
            quote="Example",
        )


def test_unknown_field_rejected():

    sheet = IntakeSheet.empty("synthetic")

    with pytest.raises(ValueError):

        sheet.record(
            "unknown",
            FieldEntry(
                status="unverified",
                reason="Not investigated",
            ),
        )


def test_json_roundtrip():

    sheet = IntakeSheet.empty("synthetic")

    restored = IntakeSheet.model_validate_json(
        sheet.model_dump_json()
    )

    assert restored.model_dump() == sheet.model_dump()
