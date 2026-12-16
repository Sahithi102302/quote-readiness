
"""Tests for conservative procurement resolution and discovery."""

from types import SimpleNamespace

import pytest

from qr.intake_schema import (
    IntakeSheet,
    FieldEntry,
    IntakeSource,
)

from qr.intake_tools import FieldRecorder

from qr.resolution import (
    readiness_status,
    resolve_reviewed_amendment,
    discover_resolution_evidence,
)

from qr.schemas import EvidenceBlock


def source(eid, text):
    """Construct synthetic source evidence."""

    return IntakeSource(
        file="test/notice.json",
        location=eid,
        quote=text,
        evidence_id=eid,
    )


class Index:
    """Minimal synthetic evidence index."""

    def __init__(self):

        self.blocks = {
            item.evidence_id: SimpleNamespace(
                evidence_id=item.evidence_id,
                solicitation_id="test",
                source_file=item.file,
                location=item.location,
                text=item.quote,
                extraction_method="json_field",
                metadata={},
            )
            for item in (
                source(
                    "a",
                    "123456",
                ),
                source(
                    "b",
                    "Amendment changes NAICS to 654321",
                ),
            )
        }

    def get(self, eid):

        return self.blocks.get(eid)

    def list_documents(self, solicitation):

        return [{
            "source_file": "test/notice.json"
        }]


def test_conflict_survives_later_record():

    recorder = FieldRecorder(
        Index(),
        "test",
    )

    recorder.record(
        "naics_code",
        "123456",
        [source("a", "123456")],
    )

    recorder.record(
        "naics_code",
        "654321",
        [source("b", "654321")],
    )

    result = recorder.record(
        "naics_code",
        "123456",
        [source("a", "123456")],
    )

    assert result.status == "conflicting"


def test_null_does_not_erase_value():

    recorder = FieldRecorder(
        Index(),
        "test",
    )

    recorder.record(
        "naics_code",
        "123456",
        [source("a", "123456")],
    )

    result = recorder.record(
        "naics_code",
        None,
        status="unverified",
        reason="Incomplete",
    )

    assert result.value == "123456"


def test_reviewed_resolution():

    recorder = FieldRecorder(
        Index(),
        "test",
    )

    recorder.record(
        "naics_code",
        "123456",
        [source("a", "123456")],
    )

    entry = resolve_reviewed_amendment(
        recorder=recorder,
        name="naics_code",
        value="654321",
        sources=[
            source(
                "b",
                "654321",
            )
        ],
        amendment_source=source(
            "b",
            "Amendment changes NAICS to 654321",
        ),
        reason=(
            "Reviewer verified explicit change"
        ),
    )

    assert entry.status == (
        "resolved_by_amendment"
    )

    assert entry.value == "654321"

    assert len(entry.sources) == 3


def test_direct_resolution_rejected():

    recorder = FieldRecorder(
        Index(),
        "test",
    )

    with pytest.raises(ValueError):

        recorder.record(
            "naics_code",
            "654321",
            [source("b", "654321")],
            status="resolved_by_amendment",
            reason="Claim",
        )


@pytest.mark.parametrize(
    "kind,expected",
    [
        (
            "Cancellation",
            "cancelled",
        ),
        (
            "Sources Sought",
            "market_research",
        ),
        (
            "RFQ",
            "review_required",
        ),
    ],
)
def test_notice_status(kind, expected):

    sheet = IntakeSheet.empty(
        "test"
    )

    sheet.record(
        "notice_type",
        FieldEntry(
            value=kind,
            status="confirmed",
            sources=[
                source("a", kind)
            ],
        ),
    )

    result = readiness_status(
        sheet,
        "2026-08-10",
    )

    assert result["status"] == expected


def test_candidate_deadline_not_confirmed():

    sheet = IntakeSheet.empty(
        "test"
    )

    sheet.record(
        "response_deadline",
        FieldEntry(
            value={
                "datetime": (
                    "2026-08-09T12:00:00-04:00"
                ),
                "timezone": "Eastern",
            },
            status="unverified",
            reason="Candidate",
            sources=[
                source("a", "deadline")
            ],
        ),
    )

    result = readiness_status(
        sheet,
        "2026-08-10",
    )

    assert result["deadline_status"] == (
        "candidate_past"
    )

    assert result["status"] == (
        "review_required"
    )


# --------------------------------------------------
# Phase 6.3: Amendment evidence discovery tests
# --------------------------------------------------


class DiscoveryIndex:
    """Synthetic paginated index for discovery tests."""

    def __init__(self, blocks):

        self.blocks = blocks

    def list_documents(
        self,
        solicitation=None,
    ):

        documents = {}

        for block in self.blocks:

            if (
                solicitation is not None
                and block.solicitation_id
                != solicitation
            ):
                continue

            if block.source_file not in documents:

                documents[block.source_file] = {
                    "solicitation_id": (
                        block.solicitation_id
                    ),
                    "source_file": (
                        block.source_file
                    ),
                    "blocks": 0,
                }

            documents[
                block.source_file
            ]["blocks"] += 1

        return list(
            documents.values()
        )

    def read_document(
        self,
        source,
        *,
        offset=0,
        limit=20,
    ):

        matching = [
            block
            for block in self.blocks
            if block.source_file == source
        ]

        return matching[
            offset:offset + limit
        ]


@pytest.mark.parametrize(
    "text,category",
    [
        (
            "This amendment serves to cancel "
            "the solicitation in its entirety.",
            "explicit_cancellation",
        ),

        (
            "The amendment added a new Response "
            "date of October 15, 2027.",
            "deadline_change",
        ),

        (
            "This amendment changes the "
            "Attachment 1. price Sheet.",
            "replacement_document",
        ),

        (
            "Amendment 0002 updates the "
            "NAICS to 123456.",
            "naics_change",
        ),

        (
            "Clarify the controlling RFQ number "
            "for quotation submissions.",
            "controlling_identifier",
        ),

        (
            "Offerors may correct formulas "
            "in the pricing schedule.",
            "formula_correction",
        ),
    ],
)
def test_resolution_discovery_patterns(
    text,
    category,
):

    block = EvidenceBlock.create(
        solicitation_id="synthetic",
        source_file="synthetic/notice.json",
        source_type="json",
        location="/description",
        text=text,
        extraction_method="json_field",
    )

    index = DiscoveryIndex(
        [block]
    )

    result = discover_resolution_evidence(
        index,
        "synthetic",
    )

    assert result["solicitation_id"] == (
        "synthetic"
    )

    assert result["scanned_blocks"] == 1

    assert result["inspected_sources"] == [
        block.source_file
    ]

    assert result["candidate_counts"][
        category
    ] == 1

    finding = result["findings"][
        category
    ][0]

    assert finding["category"] == category

    assert finding["status"] == "candidate"

    assert finding["source"]["evidence_id"] == (
        block.evidence_id
    )

    assert finding["source"]["file"] == (
        block.source_file
    )

    assert finding["source"]["location"] == (
        block.location
    )

    assert finding["source"]["quote"] in (
        block.text
    )

    assert finding["matched_text"] in (
        block.text
    )

    assert finding["source"]["requires_review"] is False
