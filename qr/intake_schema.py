
"""Structured procurement intake schemas."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


FieldStatus = Literal[
    "confirmed",
    "resolved_by_amendment",
    "conflicting",
    "not_found",
    "unverified",
]


BrandType = Literal[
    "brand_name_only",
    "brand_name_or_equal",
    "no_brand_named",
    "unclear",
]


SuitabilityType = Literal[
    "yes",
    "partly",
    "no",
]


INTAKE_FIELDS = (
    "solicitation_number",
    "title",
    "notice_type",
    "agency",
    "office",
    "contacts",
    "issue_date",
    "response_deadline",
    "questions_deadline",
    "set_aside",
    "naics_code",
    "size_standard",
    "product_service_code",
    "place_of_delivery",
    "delivery_or_period_of_performance",
    "contract_type",
    "evaluation_basis",
    "brand_requirement",
    "submission_method",
    "required_submission_documents",
    "other_requirements",
    "line_items",
    "amendments",
    "suitable_for_it_reseller",
)


class StrictModel(BaseModel):

    model_config = ConfigDict(extra="forbid")


class IntakeSource(StrictModel):
    """Source reference using the assessment citation format."""

    file: str = Field(min_length=1)
    location: str = Field(min_length=1)
    quote: str = Field(min_length=1)

    evidence_id: str | None = None
    extraction_method: str | None = None
    requires_review: bool = False

    @field_validator("file")
    @classmethod
    def validate_file(cls, value):

        if (
            value.startswith("/")
            or "\\" in value
            or ":" in value
            or "\x00" in value
            or any(
                part in ("", ".", "..")
                for part in value.split("/")
            )
        ):
            raise ValueError("Invalid relative source path")

        return value

    @field_validator("quote", "location")
    @classmethod
    def validate_nonblank(cls, value):

        if not value.strip():
            raise ValueError("Source text cannot be blank")

        return value


class Contact(StrictModel):

    name: str | None = None
    role: str | None = None
    email: str | None = None
    phone: str | None = None


class Deadline(StrictModel):

    datetime: str
    timezone: str = Field(min_length=1)

    @field_validator("datetime")
    @classmethod
    def validate_datetime(cls, value):

        parsed = datetime.fromisoformat(value)

        if parsed.utcoffset() is None:
            raise ValueError(
                "Deadline must include a UTC offset"
            )

        if "T" not in value:
            raise ValueError(
                "Deadline must include a date and time"
            )

        return value


class BrandRequirement(StrictModel):

    requirement: BrandType
    brand: str | None = None
    model: str | None = None


class LineItem(StrictModel):

    line_number: str = Field(min_length=1)
    description: str = Field(min_length=1)

    manufacturer: str | None = None
    part_number: str | None = None

    quantity: int | float | None = Field(
        default=None,
        ge=0,
        allow_inf_nan=False,
    )

    unit: str | None = None

    # Additional row-level provenance.
    sources: list[IntakeSource] = Field(min_length=1)


class Amendment(StrictModel):

    identifier: str = Field(min_length=1)
    date: str | None = None
    what_changed: str = Field(min_length=1)

    sources: list[IntakeSource] = Field(min_length=1)

    @field_validator("date")
    @classmethod
    def validate_date(cls, value):

        if value is not None:
            date.fromisoformat(value)

        return value


class ResellerSuitability(StrictModel):

    suitability: SuitabilityType
    reasoning: str = Field(min_length=1)


class FieldEntry(StrictModel):
    """One intake value with evidence and extraction status."""

    value: Any = None

    status: FieldStatus = "unverified"

    sources: list[IntakeSource] = Field(
        default_factory=list
    )

    reason: str | None = None

    inspected_sources: list[str] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_entry(self):

        if self.value is not None and not self.sources:
            raise ValueError(
                "Non-null values require supporting sources"
            )

        if self.status in (
            "confirmed",
            "resolved_by_amendment",
        ):

            if self.value is None:
                raise ValueError(
                    "Confirmed fields cannot have null values"
                )

        if self.status == "not_found":

            if self.value is not None:
                raise ValueError(
                    "Missing fields must have null values"
                )

            if not self.inspected_sources:
                raise ValueError(
                    "Missing fields require inspected sources"
                )

        if self.status in (
            "not_found",
            "unverified",
            "conflicting",
            "resolved_by_amendment",
        ):

            if not self.reason or not self.reason.strip():
                raise ValueError(
                    "This field status requires an explanation"
                )

        if self.status == "conflicting":

            if self.value is not None:
                raise ValueError(
                    "Unresolved conflicts must have null values"
                )

            if len(self.sources) < 2:
                raise ValueError(
                    "Conflicts require competing source evidence"
                )

        return self


STRING_FIELDS = {
    "solicitation_number",
    "title",
    "notice_type",
    "agency",
    "office",
    "issue_date",
    "set_aside",
    "naics_code",
    "size_standard",
    "product_service_code",
    "place_of_delivery",
    "delivery_or_period_of_performance",
    "contract_type",
    "evaluation_basis",
    "submission_method",
}


LIST_STRING_FIELDS = {
    "required_submission_documents",
    "other_requirements",
}


def validate_field_value(name, value):
    """Validate a field according to its procurement meaning."""

    if name not in INTAKE_FIELDS:
        raise ValueError(f"Unknown intake field: {name}")

    if value is None:
        return None

    if name in STRING_FIELDS:

        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"{name} requires a non-empty string"
            )

        if name == "issue_date":
            date.fromisoformat(value)

        if name == "naics_code":

            if (
                len(value) != 6
                or not value.isascii()
                or not value.isdigit()
            ):
                raise ValueError(
                    "NAICS code must contain six digits"
                )

        return value

    if name in LIST_STRING_FIELDS:

        if not isinstance(value, list):
            raise ValueError(f"{name} requires a list")

        if any(
            not isinstance(item, str)
            or not item.strip()
            for item in value
        ):
            raise ValueError(
                f"{name} requires non-empty strings"
            )

        return value

    if name == "contacts":

        if not isinstance(value, list):
            raise ValueError("Contacts must be a list")

        return [
            Contact.model_validate(item).model_dump(
                mode="json"
            )
            for item in value
        ]

    if name in (
        "response_deadline",
        "questions_deadline",
    ):

        return Deadline.model_validate(value).model_dump(
            mode="json"
        )

    if name == "brand_requirement":

        return BrandRequirement.model_validate(
            value
        ).model_dump(mode="json")

    if name == "line_items":

        if not isinstance(value, list):
            raise ValueError("Line items must be a list")

        return [
            LineItem.model_validate(item).model_dump(
                mode="json"
            )
            for item in value
        ]

    if name == "amendments":

        if not isinstance(value, list):
            raise ValueError("Amendments must be a list")

        amendments = [
            Amendment.model_validate(item)
            for item in value
        ]

        # Sort known amendment dates chronologically.
        # Unknown dates remain at the end.
        amendments.sort(
            key=lambda item: (
                item.date is None,
                item.date or "",
            )
        )

        return [
            item.model_dump(mode="json")
            for item in amendments
        ]

    if name == "suitable_for_it_reseller":

        return ResellerSuitability.model_validate(
            value
        ).model_dump(mode="json")

    raise ValueError(
        f"No value validator configured for {name}"
    )


class IntakeSheet(StrictModel):
    """Complete structured intake for one solicitation."""

    solicitation_id: str = Field(min_length=1)

    fields: dict[str, FieldEntry]

    @model_validator(mode="after")
    def validate_fields(self):

        expected = set(INTAKE_FIELDS)
        actual = set(self.fields)

        missing = expected - actual
        unexpected = actual - expected

        if missing or unexpected:

            raise ValueError(
                f"Invalid intake fields. "
                f"Missing: {sorted(missing)}. "
                f"Unexpected: {sorted(unexpected)}."
            )

        for name in INTAKE_FIELDS:

            entry = self.fields[name]

            entry.value = validate_field_value(
                name,
                entry.value,
            )

        return self

    @classmethod
    def empty(cls, solicitation_id):
        """Initialize all required fields without inventing values."""

        return cls(
            solicitation_id=solicitation_id,
            fields={
                name: FieldEntry(
                    value=None,
                    status="unverified",
                    reason="Field has not yet been investigated.",
                )
                for name in INTAKE_FIELDS
            },
        )

    def record(self, name, entry):
        """Validate and record an individual field."""

        if name not in INTAKE_FIELDS:
            raise ValueError(
                f"Unknown intake field: {name}"
            )

        validated = FieldEntry.model_validate(entry)

        validated.value = validate_field_value(
            name,
            validated.value,
        )

        self.fields[name] = validated

    def summary(self):
        """Summarize extraction coverage without implying accuracy."""

        counts = {
            "confirmed": 0,
            "resolved_by_amendment": 0,
            "conflicting": 0,
            "not_found": 0,
            "unverified": 0,
        }

        for entry in self.fields.values():
            counts[entry.status] += 1

        return {
            "total_fields": len(INTAKE_FIELDS),
            "non_null_fields": sum(
                entry.value is not None
                for entry in self.fields.values()
            ),
            "status_counts": counts,
            "all_fields_investigated": (
                counts["unverified"] == 0
            ),
        }
