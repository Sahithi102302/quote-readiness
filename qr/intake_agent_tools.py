"""Stateful tools for structured procurement investigation."""
import json
from typing import Any
from pydantic import Field
from qr.tools import Args, Citation, InvestigationTools, REGISTRY
from qr.intake_schema import INTAKE_FIELDS, FieldStatus
from qr.verify import verify_citations
from qr.intake_tools import source_from_block

from qr.bulk_items import (
    inspect_worksheet,
    extract_bulk_items,
    record_bulk_items,
)

class RecordField(Args):
    name: str
    value: Any = None
    status: FieldStatus = "confirmed"
    citations: list[Citation] = Field(default_factory=list, max_length=20)
    reason: str | None = None

class InspectIntake(Args):
    fields: list[str] = Field(default_factory=list, max_length=24)

class FinishIntake(Args):
    reason: str = Field(min_length=1, max_length=1000)

class InspectWorksheet(Args):

    source: str

    sheet_name: str

    sample_limit: int = Field(
        default=5,
        ge=1,
        le=10,
    )


class ExtractLineItems(Args):

    source: str

    sheet_name: str

    start_row: int = Field(
        ge=1,
        le=1048576,
    )

    end_row: int = Field(
        ge=1,
        le=1048576,
    )

    columns: dict[str, str]

    reason: str = Field(
        min_length=1,
        max_length=1000,
    )

INTAKE_REGISTRY = {name: definition for name, definition in REGISTRY.items() if name != "finish"}
INTAKE_REGISTRY.update({
    "record_field": (RecordField, "Record one field with observed evidence IDs and exact quotes. Deadlines require an object with datetime and timezone. Brand requires requirement, brand and model; suitability requires suitability and reasoning. Contacts, line_items, amendments and document requirements require arrays. Each line item or amendment requires its own citations; nested citations are automatically aggregated. Other non-null fields require explicit citations. Ordinary text fields require strings. Use null for missing or unresolved conflicting values."),
    "inspect_intake": (InspectIntake, "Inspect current field values and statuses. Use an empty list for assigned fields."),
    "finish_intake": (FinishIntake, "End investigation when sufficient work is done or further evidence cannot be established."),
})


INTAKE_REGISTRY.update({

    "inspect_worksheet": (
        InspectWorksheet,
        (
            "Inspect an indexed spreadsheet worksheet. "
            "Returns actual first and last indexed row numbers, "
            "available columns and sample rows. "
            "Use before selecting a bulk line-item mapping."
        ),
    ),

    "extract_line_items": (
        ExtractLineItems,
        (
            "Extract line items directly from indexed spreadsheet "
            "cells using selected row boundaries and column mappings. "
            "Supported fields: line_number, description, manufacturer, "
            "part_number, quantity and unit. "
            "Description is required. "
            "Omit mappings for unavailable columns. "
            "Select the relevant current worksheet after reviewing "
            "amendments. Records evidence-backed candidates without "
            "asserting final amendment precedence."
        ),
    ),

})

def intake_definitions():
    return [{"type": "function", "function": {"name": name, "description": description, "parameters": schema.model_json_schema()}} for name, (schema, description) in INTAKE_REGISTRY.items()]

OBJECT_VALUE_FIELDS = {"response_deadline", "questions_deadline", "brand_requirement", "suitable_for_it_reseller"}
LIST_VALUE_FIELDS = {"contacts", "line_items", "amendments", "required_submission_documents", "other_requirements"}

def normalize_field_value(name, value):
    """Decode JSON-encoded containers without inferring missing values."""
    if value is None:
        return None
    if name in OBJECT_VALUE_FIELDS:
        expected = dict
    elif name in LIST_VALUE_FIELDS:
        expected = list
    else:
        return value
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{name} requires a JSON {expected.__name__}, not a plain string.") from exc
    if not isinstance(value, expected):
        raise ValueError(f"{name} requires {expected.__name__}; received {type(value).__name__}.")
    return value

def collect_field_citations(name, value, citations):
    """Aggregate explicit nested citations without inventing evidence."""
    collected = {}

    def add(raw_citation):
        citation = Citation.model_validate(raw_citation).model_dump()
        key = (citation["evidence_id"], citation["quote"])
        collected[key] = citation

    for citation in citations:
        add(citation)

    if name in ("line_items", "amendments") and isinstance(value, list):
        for item in value:
            if not isinstance(item, dict):
                raise ValueError("Expected a structured record")
            row_citations = item.get("citations", [])
            if not isinstance(row_citations, list):
                raise ValueError("Row citations must be a list")
            for citation in row_citations:
                add(citation)

    if len(collected) > 20:
        raise ValueError("Too many unique field citations")
    return list(collected.values())


class IntakeInvestigationTools:
    def __init__(self, index, recorder, allowed_fields=None):
        self.index = index
        self.recorder = recorder
        self.retrieval = InvestigationTools(index, recorder.solicitation_id)
        self.allowed_fields = set(INTAKE_FIELDS if allowed_fields is None else allowed_fields)
        if not self.allowed_fields.issubset(INTAKE_FIELDS):
            raise ValueError("Unknown allowed intake fields")
        self.observed = self.retrieval.observed
        self.inspected_sources = set()
        self.finished = False
        self.inspected_worksheets = {}
        self.bulk_extractions = []

    def observe(self, items):
        """Register evidence actually delivered to the model."""
        for item in items:
            if not isinstance(item, dict):
                continue
            eid, text = item.get("evidence_id"), item.get("text")
            if not eid or not isinstance(text, str):
                continue
            block = self.index.get(eid)
            if block is None:
                raise ValueError("Unknown delivered evidence")
            if block.solicitation_id != self.recorder.solicitation_id:
                raise ValueError("Delivered evidence outside scope")
            if text not in block.text:
                raise ValueError("Delivered text differs from source")
            if len(text) > len(self.observed.get(eid, "")):
                self.observed[eid] = text
            self.inspected_sources.add(block.source_file)

    def inspect(self, names=None):
        names = names or [name for name in INTAKE_FIELDS if name in self.allowed_fields]
        result = {}
        for name in names:
            if name not in INTAKE_FIELDS:
                raise ValueError(f"Unknown field: {name}")
            entry = self.recorder.sheet.fields[name]
            result[name] = {"value": entry.value, "status": entry.status, "reason": entry.reason}
        return result

    def _nested_sources(self, name, value, citations):
        if name not in ("line_items", "amendments") or value is None:
            return value
        if not isinstance(value, list):
            raise ValueError("Expected a list of structured records")
        allowed_ids = {citation["evidence_id"] for citation in citations}
        result = []
        for item in value:
            if not isinstance(item, dict):
                raise ValueError("Expected a structured record")
            item = dict(item)
            row_citations = item.pop("citations", None)
            if not row_citations:
                raise ValueError("Each row requires its own citations")
            verified = verify_citations(self.index, row_citations, self.observed)
            sources = []
            for citation in verified:
                eid = citation["evidence_id"]
                if eid not in allowed_ids:
                    raise ValueError("Row citation missing from field-level citations")
                sources.append(source_from_block(self.index.get(eid), citation["quote"]).model_dump(mode="json"))
            item["sources"] = sources
            result.append(item)
        return result

    def execute(self, name, args):
        if name not in INTAKE_REGISTRY:
            raise ValueError("Unknown intake tool")
        if self.finished:
            raise ValueError("Investigation already finished")
        validated = INTAKE_REGISTRY[name][0].model_validate(args)
        if name == "inspect_worksheet":
            result = inspect_worksheet(
                self.index, self.recorder.solicitation_id,
                validated.source, validated.sheet_name,
                sample_limit=validated.sample_limit,
            )
            self.inspected_worksheets[(validated.source, validated.sheet_name)] = result
            self.inspected_sources.add(validated.source)
            return result

        if name == "extract_line_items":
            if "line_items" not in self.allowed_fields:
                raise ValueError("Line items outside investigation group")
            key = (validated.source, validated.sheet_name)
            if key not in self.inspected_worksheets:
                raise ValueError("Inspect the worksheet before bulk extraction")
            worksheet = self.inspected_worksheets[key]
            if (validated.start_row < worksheet["first_row"]
                    or validated.end_row > worksheet["last_row"]):
                raise ValueError("Selected range outside indexed worksheet boundaries")
            if self.recorder.sheet.fields["line_items"].status == "conflicting":
                raise ValueError("Existing line-item conflict requires resolution")
            result = extract_bulk_items(
                index=self.index,
                solicitation_id=self.recorder.solicitation_id,
                source=validated.source,
                sheet_name=validated.sheet_name,
                start_row=validated.start_row,
                end_row=validated.end_row,
                columns=validated.columns,
            )
            entry = record_bulk_items(self.recorder, result)
            self.bulk_extractions.append({
                "selection_reason": validated.reason,
                "result": result,
                "recorded_status": entry.status,
            })
            self.inspected_sources.add(validated.source)
            return {
                "recorded": True,
                "field": "line_items",
                "status": entry.status,
                "non_null": entry.value is not None,
                "item_count": result["item_count"],
                "skipped_row_count": len(result["skipped_rows"]),
                "warning_count": len(result["warnings"]),
                "warnings_preview": result["warnings"][:5],
                "items_preview": [
                    {k: v for k, v in item.items() if k != "sources"}
                    for item in result["items"][:3]
                ],
                "preview_only": True,
                "message": "Full extracted records and citations are retained in the intake audit. Do not retype the collection.",
            }

        if name == "inspect_intake":
            return self.inspect(validated.fields)
        if name == "finish_intake":
            self.finished = True
            return {"finished": True, "reason": validated.reason, "summary": self.recorder.sheet.summary()}
        if name == "record_field":
            if validated.name not in self.allowed_fields:
                raise ValueError("Field outside investigation group")
            citations = [item.model_dump() for item in validated.citations]
            if validated.status == "resolved_by_amendment":
                raise ValueError("Amendment resolution requires the dedicated resolution stage")
            normalized = normalize_field_value(validated.name, validated.value)
            citations = collect_field_citations(validated.name, normalized, citations)
            value = self._nested_sources(validated.name, normalized, citations)
            entry = self.recorder.record_observed(name=validated.name, value=value, citations=citations, observed=self.observed, status=validated.status, reason=validated.reason, inspected_sources=sorted(self.inspected_sources))
            return {"recorded": True, "field": validated.name, "status": entry.status, "non_null": entry.value is not None}
        return self.retrieval.execute(name, validated.model_dump())
