
"""Regression tests for structured intake orchestration."""

import json

from types import SimpleNamespace as S

from qr.schemas import EvidenceBlock
from qr.intake_schema import INTAKE_FIELDS

from qr.intake_tools import FieldRecorder

from qr.intake import (
    FIELD_GROUPS,
    investigate_group,
    run_intake,
    relative_sources,
    observation_payload,
    bound_observation,
    save_result,
)


class FakeIndex:

    def __init__(self):

        self.block = EvidenceBlock.create(
            solicitation_id="synthetic",
            source_file="synthetic/notice.json",
            source_type="json",
            location="/title",
            text="Synthetic equipment",
            extraction_method="json_field",
            metadata={
                "json_pointer": "/title",
                "value": "Synthetic equipment",
            },
        )

    def get(self, eid):

        if eid == self.block.evidence_id:
            return self.block

        return None

    def search(self, *args, **kwargs):

        return [self.block]

    def read_document(
        self,
        source,
        offset=0,
        limit=20,
    ):

        if source != self.block.source_file:
            return []

        return [self.block][offset:offset + limit]

    def list_documents(self, solicitation=None):

        return [{
            "solicitation_id": "synthetic",
            "source_file": self.block.source_file,
            "blocks": 1,
        }]


class MockModel:

    def __init__(self, calls):

        self.calls = iter(calls)
        self.count = 0

    def chat(self, messages, tools):

        self.count += 1

        name, args = next(self.calls)

        return S(
            choices=[
                S(
                    message=S(
                        content=None,
                        tool_calls=[
                            S(
                                id=f"call_{self.count}",
                                function=S(
                                    name=name,
                                    arguments=json.dumps(args),
                                ),
                            )
                        ],
                    )
                )
            ]
        )


def settings(context=8192):

    return S(
        llm_context=context,
        llm_max_output_tokens=1024,
        max_agent_steps=5,
        llm_model="mock",
    )


def record_title(index):

    return (
        "record_field",
        {
            "name": "title",
            "value": "Synthetic equipment",
            "status": "confirmed",
            "citations": [{
                "evidence_id": (
                    index.block.evidence_id
                ),
                "quote": "Synthetic equipment",
            }],
        },
    )


def test_groups_cover_exact_fields():

    fields = [
        field
        for group in FIELD_GROUPS.values()
        for field in group
    ]

    assert len(fields) == 24
    assert len(set(fields)) == 24
    assert set(fields) == set(INTAKE_FIELDS)


def test_group_records_field():

    index = FakeIndex()

    recorder = FieldRecorder(
        index,
        "synthetic",
    )

    model = MockModel([
        ("search_evidence", {"query": "equipment"}),
        record_title(index),
        (
            "finish_intake",
            {"reason": "Completed available work"},
        ),
    ])

    result = investigate_group(
        index,
        model,
        settings(),
        recorder,
        "identification",
    )

    assert result["reason"] == "model_finished"

    assert recorder.sheet.fields["title"].status == (
        "confirmed"
    )

    assert result["status"] == "partial"


def test_step_limit_preserves_recorded_field():

    index = FakeIndex()

    recorder = FieldRecorder(
        index,
        "synthetic",
    )

    model = MockModel([
        ("search_evidence", {"query": "equipment"}),
        record_title(index),
    ])

    result = investigate_group(
        index,
        model,
        settings(),
        recorder,
        "identification",
        max_steps=2,
    )

    assert result["reason"] == "step_limit"

    assert recorder.sheet.fields["title"].value == (
        "Synthetic equipment"
    )


def test_context_guard():

    index = FakeIndex()

    recorder = FieldRecorder(
        index,
        "synthetic",
    )

    model = MockModel([])

    result = investigate_group(
        index,
        model,
        settings(context=100),
        recorder,
        "identification",
    )

    assert result["reason"] == "context_budget"
    assert model.count == 0


def test_model_error_preserves_state():

    index = FakeIndex()

    recorder = FieldRecorder(
        index,
        "synthetic",
    )

    model = MockModel([
        ("search_evidence", {"query": "equipment"}),
        record_title(index),
    ])

    result = investigate_group(
        index,
        model,
        settings(),
        recorder,
        "identification",
        max_steps=3,
    )

    assert result["reason"] == "model_error"

    assert recorder.sheet.fields["title"].status == (
        "confirmed"
    )


def test_seed_only_requires_no_model(tmp_path):

    index = FakeIndex()

    output = tmp_path / "intake.json"

    result = run_intake(
        index,
        None,
        settings(),
        "synthetic",
        groups=[],
        output=output,
    )

    assert output.exists()
    assert len(result["fields"]) == 24
    assert result["status"] == "partial"

    assert result["fields"]["title"]["value"] == (
        "Synthetic equipment"
    )

    assert result["fields"]["title"]["sources"][0][
        "file"
    ] == "notice.json"


def test_group_results_saved(tmp_path):

    index = FakeIndex()

    model = MockModel([
        ("search_evidence", {"query": "equipment"}),
        record_title(index),
        ("finish_intake", {"reason": "Finished"}),
    ])

    output = tmp_path / "intake.json"

    result = run_intake(
        index,
        model,
        settings(),
        "synthetic",
        groups=["identification"],
        output=output,
    )

    saved = json.loads(
        output.read_text(encoding="utf-8")
    )

    assert saved["fields"]["title"]["status"] == (
        "confirmed"
    )

    assert len(saved["groups"]) == 1

    assert saved["status"] == result["status"]


def test_relative_nested_sources():

    data = {
        "sources": [{
            "file": "synthetic/attachments/test.pdf",
            "quote": "Example",
        }],
        "inspected_sources": [
            "synthetic/notice.json",
        ],
    }

    result = relative_sources(
        data,
        "synthetic",
    )

    assert result["sources"][0]["file"] == (
        "attachments/test.pdf"
    )

    assert result["inspected_sources"] == [
        "notice.json"
    ]


def test_pagination_uses_delivered_count():

    original = [
        {"text": "First"},
        {"text": "Second"},
        {"text": "Third"},
    ]

    result = observation_payload(
        "read_document",
        {"offset": 5, "limit": 5},
        original,
        original[:2],
    )

    assert result["next_offset"] == 7
    assert result["blocks_omitted"] is True
    assert result["end_of_document"] is False


def test_bounded_observation():

    result = bound_observation(
        "search_evidence",
        {"query": "test"},
        [{
            "evidence_id": "example",
            "text": "A" * 10000,
        }],
        "call_1",
        [],
        [],
        2000,
    )

    assert result["text_truncated"] is True

    assert len(
        result["items"][0]["text"]
    ) <= 1800


def test_atomic_output(tmp_path):

    output = tmp_path / "nested" / "intake.json"

    save_result({"status": "partial"}, output)

    assert output.exists()

    assert not output.with_suffix(
        ".json.tmp"
    ).exists()


def test_missing_sources_prevent_complete_status():

    result = run_intake(
        FakeIndex(),
        None,
        settings(),
        "synthetic",
        groups=[],
    )

    assert "size_standard" in (
        result["fields_without_sources"]
    )

    assert result["status"] == "partial"

# --------------------------------------------------
# Phase 6.4: Resolution and readiness integration
# --------------------------------------------------

def test_resolution_discovery_in_output():

    result = run_intake(
        FakeIndex(),
        None,
        settings(),
        "synthetic",
        groups=[],
        as_of="2026-08-10",
    )

    discovery = result["resolution_discovery"]

    assert discovery["solicitation_id"] == "synthetic"

    assert discovery["scanned_blocks"] == 1

    assert discovery["inspected_sources"] == [
        "notice.json"
    ]

    assert "explicit_cancellation" in (
        discovery["candidate_counts"]
    )

    assert discovery["candidate_counts"][
        "explicit_cancellation"
    ] == 0


def test_readiness_in_output():

    result = run_intake(
        FakeIndex(),
        None,
        settings(),
        "synthetic",
        groups=[],
        as_of="2026-08-10",
    )

    readiness = result["readiness"]

    assert readiness["as_of"] == "2026-08-10"

    assert readiness["status"] == (
        "review_required"
    )

    assert readiness["deadline_status"] == (
        "unknown"
    )

    assert "response_deadline" in (
        readiness["unresolved_fields"]
    )


def test_readiness_without_reference_date():

    result = run_intake(
        FakeIndex(),
        None,
        settings(),
        "synthetic",
        groups=[],
    )

    assert result["readiness"]["as_of"] is None

    assert result["readiness"]["status"] == (
        "review_required"
    )


def test_resolution_candidates_not_confirmed():

    index = FakeIndex()

    index.block = EvidenceBlock.create(
        solicitation_id="synthetic",
        source_file="synthetic/notice.json",
        source_type="json",
        location="/description",
        text=(
            "This amendment serves to cancel "
            "the solicitation in its entirety."
        ),
        extraction_method="json_field",
        metadata={
            "json_pointer": "/description",
            "value": (
                "This amendment serves to cancel "
                "the solicitation in its entirety."
            ),
        },
    )

    result = run_intake(
        index,
        None,
        settings(),
        "synthetic",
        groups=[],
        as_of="2026-08-10",
    )

    assert result["resolution_discovery"][
        "candidate_counts"
    ]["explicit_cancellation"] == 1

    assert result["fields"]["notice_type"][
        "status"
    ] == "unverified"

    assert result["readiness"]["status"] == (
        "review_required"
    )


def test_resolution_saved_with_partial_output(tmp_path):

    output = tmp_path / "intake.json"

    result = run_intake(
        FakeIndex(),
        None,
        settings(),
        "synthetic",
        groups=[],
        as_of="2026-08-10",
        output=output,
    )

    saved = json.loads(
        output.read_text(encoding="utf-8")
    )

    assert saved["resolution_discovery"] == (
        result["resolution_discovery"]
    )

    assert saved["readiness"] == (
        result["readiness"]
    )

    assert saved["status"] == "partial"


def test_invalid_reference_date_rejected():

    import pytest

    with pytest.raises(ValueError):

        run_intake(
            FakeIndex(),
            None,
            settings(),
            "synthetic",
            groups=[],
            as_of="invalid-date",
        )