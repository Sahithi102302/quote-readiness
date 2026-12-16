
"""Tests for deterministic intake and evidence validation."""

import pytest

from qr.schemas import EvidenceBlock

from qr.intake_tools import (
    FieldRecorder,
    NoticeMetadata,
    read_all_blocks,
    source_from_block,
    seed_intake,
)


def make_block(
    pointer,
    value,
    solicitation="synthetic",
):

    return EvidenceBlock.create(
        solicitation_id=solicitation,
        source_file=f"{solicitation}/notice.json",
        source_type="json",
        location=pointer,
        text=str(value),
        extraction_method="json_field",
        metadata={
            "json_pointer": pointer,
            "value": value,
        },
    )


class FakeIndex:

    def __init__(self, blocks):

        self.blocks = blocks

    def get(self, evidence_id):

        return next(
            (
                block
                for block in self.blocks
                if block.evidence_id == evidence_id
            ),
            None,
        )

    def read_document(
        self,
        source,
        offset=0,
        limit=20,
    ):

        blocks = [
            block
            for block in self.blocks
            if block.source_file == source
        ]

        return blocks[offset:offset + limit]

    def list_documents(self, solicitation=None):

        documents = {}

        for block in self.blocks:

            if (
                solicitation is not None
                and block.solicitation_id != solicitation
            ):
                continue

            if block.source_file not in documents:

                documents[block.source_file] = {
                    "source_file": block.source_file,
                    "solicitation_id": block.solicitation_id,
                    "blocks": 0,
                }

            documents[block.source_file]["blocks"] += 1

        return list(documents.values())


def sample_index():

    values = {
        "/solicitation_number": "SYNTHETIC-001",
        "/title": "Test Equipment",
        "/notice_type": "Solicitation",
        "/posted": "2026-08-12T15:49:32+00:00",
        "/naics/0": "334511",
        "/product_service_code": "6625",
        "/set_aside": "SBA",
        "/response_deadline": (
            "2026-08-18T11:00:00-05:00"
        ),
        "/response_deadline_time_zone": (
            "America/Chicago"
        ),
        "/contacts/0/fullName": "Example Contact",
        "/contacts/0/type": "primary",
        "/contacts/0/email": "example@example.com",
        "/contacts/0/phone": "0000000000",
        "/place_of_performance/city": "Example City",
    }

    return FakeIndex([
        make_block(pointer, value)
        for pointer, value in values.items()
    ])


def test_source_creation():

    block = make_block("/title", "Test Equipment")

    source = source_from_block(block)

    assert source.file == block.source_file
    assert source.location == "/title"
    assert source.quote == "Test Equipment"


def test_invalid_quote_rejected():

    block = make_block("/title", "Test Equipment")

    with pytest.raises(ValueError):

        source_from_block(
            block,
            "Invented quotation",
        )


def test_cross_solicitation_rejected():

    block = make_block(
        "/title",
        "Other solicitation",
        solicitation="other",
    )

    recorder = FieldRecorder(
        FakeIndex([block]),
        "synthetic",
    )

    with pytest.raises(
        ValueError,
        match="outside solicitation scope",
    ):

        recorder.record(
            "title",
            "Other solicitation",
            [source_from_block(block)],
        )


def test_unknown_evidence_rejected():

    block = make_block("/title", "Test Equipment")

    source = source_from_block(block)
    source.evidence_id = "unknown"

    recorder = FieldRecorder(
        FakeIndex([block]),
        "synthetic",
    )

    with pytest.raises(
        ValueError,
        match="Unknown evidence ID",
    ):

        recorder.record(
            "title",
            "Test Equipment",
            [source],
        )


def test_source_location_mismatch():

    block = make_block("/title", "Test Equipment")

    source = source_from_block(block)
    source.location = "/wrong"

    recorder = FieldRecorder(
        FakeIndex([block]),
        "synthetic",
    )

    with pytest.raises(
        ValueError,
        match="Source location mismatch",
    ):

        recorder.record(
            "title",
            "Test Equipment",
            [source],
        )


def test_notice_metadata_extraction():

    recorder = seed_intake(
        sample_index(),
        "synthetic",
    )

    fields = recorder.sheet.fields

    assert len(fields) == 24

    assert fields["title"].value == "Test Equipment"
    assert fields["naics_code"].value == "334511"
    assert fields["title"].status == "unverified"


def test_deadline_preserved():

    recorder = seed_intake(
        sample_index(),
        "synthetic",
    )

    value = recorder.sheet.fields[
        "response_deadline"
    ].value

    assert value["datetime"] == (
        "2026-08-18T11:00:00-05:00"
    )

    assert value["timezone"] == "America/Chicago"


def test_contacts_reconstructed():

    recorder = seed_intake(
        sample_index(),
        "synthetic",
    )

    contacts = recorder.sheet.fields["contacts"].value

    assert len(contacts) == 1
    assert contacts[0]["name"] == "Example Contact"
    assert contacts[0]["role"] == "primary"
    assert contacts[0]["phone"] == "0000000000"


def test_posted_not_issue_date():

    recorder = seed_intake(
        sample_index(),
        "synthetic",
    )

    assert recorder.sheet.fields[
        "issue_date"
    ].value is None


def test_performance_not_delivery():

    recorder = seed_intake(
        sample_index(),
        "synthetic",
    )

    assert recorder.sheet.fields[
        "place_of_delivery"
    ].value is None


def test_conflicting_values_preserved():

    first = make_block("/original", "334515")
    second = make_block("/amended", "334511")

    recorder = FieldRecorder(
        FakeIndex([first, second]),
        "synthetic",
    )

    recorder.record(
        "naics_code",
        "334515",
        [source_from_block(first)],
    )

    result = recorder.record(
        "naics_code",
        "334511",
        [source_from_block(second)],
    )

    assert result.status == "conflicting"
    assert result.value is None
    assert len(result.sources) == 2


def test_amendment_resolution_recorded():

    from qr.resolution import resolve_reviewed_amendment

    first = make_block(
        "/original",
        "334515",
    )

    second = make_block(
        "/amended",
        "Amendment 0001 changes the NAICS code to 334511",
    )

    recorder = FieldRecorder(
        FakeIndex([first, second]),
        "synthetic",
    )

    recorder.record(
        "naics_code",
        "334515",
        [source_from_block(first)],
    )

    result = resolve_reviewed_amendment(
        recorder=recorder,
        name="naics_code",
        value="334511",
        sources=[
            source_from_block(second, "334511"),
        ],
        amendment_source=source_from_block(second),
        reason="Reviewed amendment explicitly changes the NAICS code.",
    )

    assert result.value == "334511"
    assert result.status == "resolved_by_amendment"
    assert len(result.sources) == 3

    assert recorder.history[-1]["resolution_method"] == (
        "explicit_review"
    )

    assert recorder.history[-1]["previous"]["value"] == (
        "334515"
    )


def test_complete_document_pagination():

    blocks = [
        make_block(f"/field/{i}", str(i))
        for i in range(45)
    ]

    result = list(
        read_all_blocks(
            FakeIndex(blocks),
            "synthetic/notice.json",
        )
    )

    assert len(result) == 45

    assert [
        block.evidence_id for block in result
    ] == [
        block.evidence_id for block in blocks
    ]


def test_unobserved_model_citation_rejected():

    block = make_block("/title", "Test Equipment")

    recorder = FieldRecorder(
        FakeIndex([block]),
        "synthetic",
    )

    with pytest.raises(ValueError):

        recorder.record_observed(
            name="title",
            value="Test Equipment",
            citations=[
                {
                    "evidence_id": block.evidence_id,
                    "quote": "Test Equipment",
                }
            ],
            observed={},
        )


def test_multiple_naics_not_silently_selected():

    blocks = [
        make_block("/naics/0", "334511"),
        make_block("/naics/1", "334515"),
    ]

    recorder = seed_intake(
        FakeIndex(blocks),
        "synthetic",
    )

    field = recorder.sheet.fields["naics_code"]

    assert field.value is None
    assert field.status == "conflicting"
    assert len(field.sources) == 2


def test_unknown_inspected_source_rejected():

    recorder = FieldRecorder(
        sample_index(),
        "synthetic",
    )

    with pytest.raises(ValueError):

        recorder.record(
            name="size_standard",
            value=None,
            status="not_found",
            reason="No size standard located",
            inspected_sources=["other/notice.json"],
        )
