"""Shared schemas for source-aware procurement evidence."""

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field


SourceType = Literal["pdf", "docx", "xlsx", "json"]

ExtractionMethod = Literal[
    "native_text",
    "ocr",
    "paragraph",
    "table",
    "spreadsheet",
    "json_field",
]


class EvidenceBlock(BaseModel):
    """A traceable unit of evidence."""

    evidence_id: str
    solicitation_id: str = Field(min_length=1)
    source_file: str = Field(min_length=1)
    source_type: SourceType
    location: str = Field(min_length=1)
    text: str = Field(min_length=1)
    extraction_method: ExtractionMethod
    metadata: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        solicitation_id: str,
        source_file: str,
        source_type: SourceType,
        location: str,
        text: str,
        extraction_method: ExtractionMethod,
        metadata: dict[str, Any] | None = None,
    ) -> "EvidenceBlock":

        identity = json.dumps(
            [
                solicitation_id,
                source_file,
                source_type,
                location,
                extraction_method,
                text,
                metadata or {},
            ],
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )

        digest = hashlib.sha256(
            identity.encode("utf-8")
        ).hexdigest()

        return cls(
            evidence_id=f"ev_{digest[:32]}",
            solicitation_id=solicitation_id,
            source_file=source_file,
            source_type=source_type,
            location=location,
            text=text,
            extraction_method=extraction_method,
            metadata=metadata or {},
        )


class ParseIssue(BaseModel):
    """An extraction warning or error."""

    source_file: str
    location: str | None = None
    severity: Literal["warning", "error"]
    message: str


class DocumentResult(BaseModel):
    """Extraction results for one document."""

    solicitation_id: str
    source_file: str
    source_type: SourceType

    blocks: list[EvidenceBlock] = Field(
        default_factory=list
    )

    issues: list[ParseIssue] = Field(
        default_factory=list
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )

    elapsed_seconds: float = 0.0

    @property
    def status(self) -> str:

        if not self.blocks:
            return "failed"

        if self.issues:
            return "partial"

        return "success"


class SourceCitation(BaseModel):
    """A reference to supporting evidence."""

    evidence_id: str
    source_file: str
    location: str
    quote: str = Field(min_length=1)