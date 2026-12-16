
"""Evidence-backed recording and deterministic intake extraction."""

import json

from qr.intake_schema import (
    FieldEntry,
    IntakeSheet,
    IntakeSource,
    validate_field_value,
)

from qr.verify import normalize, verify_citations


def source_from_block(block, quote=None):
    """Construct a citation directly from indexed evidence."""

    quote = block.text if quote is None else quote

    if not quote.strip():
        raise ValueError("Empty evidence quote")

    if normalize(quote) not in normalize(block.text):
        raise ValueError("Quote not found in evidence")

    return IntakeSource(
        file=block.source_file,
        location=block.location,
        quote=quote,
        evidence_id=block.evidence_id,
        extraction_method=block.extraction_method,
        requires_review=block.metadata.get(
            "requires_review",
            False,
        ),
    )


def read_all_blocks(index, source):
    """Read an indexed document using bounded pagination."""

    offset = 0
    limit = 20

    while True:

        blocks = index.read_document(
            source,
            offset=offset,
            limit=limit,
        )

        if not blocks:
            break

        yield from blocks

        offset += len(blocks)

        if len(blocks) < limit:
            break


class FieldRecorder:
    """Validate field values and supporting source evidence."""

    def __init__(self, index, solicitation_id):

        self.index = index
        self.solicitation_id = solicitation_id
        self.sheet = IntakeSheet.empty(solicitation_id)

        self.history = []

    def validate_source(self, source):

        source = IntakeSource.model_validate(source)

        if not source.evidence_id:
            raise ValueError("Evidence ID is required")

        block = self.index.get(source.evidence_id)

        if block is None:
            raise ValueError("Unknown evidence ID")

        if block.solicitation_id != self.solicitation_id:
            raise ValueError(
                "Evidence outside solicitation scope"
            )

        if source.file != block.source_file:
            raise ValueError("Source filename mismatch")

        if source.location != block.location:
            raise ValueError("Source location mismatch")

        if normalize(source.quote) not in normalize(
            block.text
        ):
            raise ValueError("Quote not found in evidence")

        return source_from_block(
            block,
            source.quote,
        )

    def record(
        self,
        name,
        value,
        sources=None,
        status="confirmed",
        reason=None,
        inspected_sources=None,
    ):
        """Record a validated field and retain revision history."""

        if status == "resolved_by_amendment":
            raise ValueError("Use the reviewed amendment resolution function")

        value = validate_field_value(name, value)

        verified_sources = [
            self.validate_source(source)
            for source in (sources or [])
        ]

        # Validate nested row-level citations as well.
        if name in ("line_items", "amendments"):

            for item in value or []:

                item["sources"] = [
                    self.validate_source(source).model_dump(
                        mode="json"
                    )
                    for source in item["sources"]
                ]

        inspected_sources = inspected_sources or []

        known_sources = {
            document["source_file"]
            for document in self.index.list_documents(
                self.solicitation_id
            )
        }

        if not set(inspected_sources).issubset(
            known_sources
        ):
            raise ValueError(
                "Inspected source outside indexed scope"
            )

        entry = FieldEntry(
            value=value,
            status=status,
            sources=verified_sources,
            reason=reason,
            inspected_sources=inspected_sources,
        )

        previous = self.sheet.fields[name]

        # Preserve unresolved conflicts and established values across later attempts.
        from qr.resolution import merge_sources
        if previous.status == "conflicting":
            entry = FieldEntry(
                value=None, status="conflicting",
                sources=merge_sources(previous.sources, verified_sources),
                reason=previous.reason,
                inspected_sources=sorted(set(previous.inspected_sources + inspected_sources)),
            )
        elif previous.value is not None and value is None and status != "conflicting":
            entry = previous.model_copy(deep=True)
        elif previous.value is not None and previous.value == value:
            entry.sources = merge_sources(previous.sources, verified_sources)
            entry.inspected_sources = sorted(set(previous.inspected_sources + inspected_sources))
            if previous.status in ("confirmed", "resolved_by_amendment"):
                entry.status = previous.status
                entry.reason = previous.reason

        # Do not silently replace an existing different value.
        if (
            previous.status != "conflicting"
            and previous.value is not None
            and value is not None
            and previous.value != value
            and status != "resolved_by_amendment"
        ):

            competing = {}

            for source in (
                previous.sources + verified_sources
            ):

                key = (
                    source.evidence_id,
                    source.quote,
                )

                competing[key] = source

            if len(competing) < 2:
                raise ValueError(
                    "Changed value requires competing evidence"
                )

            entry = FieldEntry(
                value=None,
                status="conflicting",
                sources=list(competing.values()),
                reason=(
                    "Different values were recorded. "
                    "Controlling evidence requires review."
                ),
                inspected_sources=inspected_sources,
            )

        self.sheet.record(name, entry)

        self.history.append({
            "field": name,
            "previous": previous.model_dump(mode="json"),
            "recorded": entry.model_dump(mode="json"),
        })

        return entry

    def record_observed(
        self,
        name,
        value,
        citations,
        observed,
        status="confirmed",
        reason=None,
        inspected_sources=None,
    ):
        """Record model findings using delivered observations."""

        verified = []

        if citations:

            verified = verify_citations(
                self.index,
                citations,
                observed,
            )

        sources = [
            IntakeSource(
                file=item["source_file"],
                location=item["location"],
                quote=item["quote"],
                evidence_id=item["evidence_id"],
                extraction_method=item["extraction_method"],
                requires_review=item["requires_review"],
            )
            for item in verified
        ]

        return self.record(
            name=name,
            value=value,
            sources=sources,
            status=status,
            reason=reason,
            inspected_sources=inspected_sources,
        )


class NoticeMetadata:
    """Extract explicit values from indexed notice JSON fields."""

    def __init__(self, index, solicitation_id):

        self.index = index
        self.solicitation_id = solicitation_id

        self.source = (
            f"{solicitation_id}/notice.json"
        )

        self.blocks = {}

        for block in read_all_blocks(
            index,
            self.source,
        ):

            if block.solicitation_id != solicitation_id:
                raise ValueError(
                    "Notice evidence outside scope"
                )

            if block.extraction_method != "json_field":
                continue

            pointer = block.metadata.get(
                "json_pointer",
                block.location,
            )

            self.blocks.setdefault(
                pointer,
                [],
            ).append(block)

    def get(self, pointer):
        """Retrieve a scalar JSON value and its citation."""

        blocks = self.blocks.get(pointer, [])

        # Avoid treating partial/chunked fields as complete values.
        if len(blocks) != 1:
            return None, []

        block = blocks[0]

        if block.metadata.get("value_chunked"):
            return None, []

        value = block.metadata.get(
            "value",
            block.text,
        )

        if value is None:
            return None, []

        if isinstance(value, str) and not value.strip():
            return None, []

        return value, [source_from_block(block)]

    def extract(self, recorder):
        """Seed the intake with evidence-backed notice candidates."""

        direct_fields = {
            "solicitation_number": "/solicitation_number",
            "title": "/title",
            "notice_type": "/notice_type",
            "agency": "/agency",
            "office": "/office",
            "set_aside": "/set_aside",
            "product_service_code": "/product_service_code",
        }

        for name, pointer in direct_fields.items():

            value, sources = self.get(pointer)

            if not isinstance(value, str):
                continue

            recorder.record(
                name=name,
                value=value,
                sources=sources,
                status="unverified",
                reason=(
                    "Explicit notice metadata candidate; "
                    "attachment and amendment review pending."
                ),
                inspected_sources=[self.source],
            )

        # NAICS may contain multiple codes.
        naics_values = []
        naics_sources = []

        for pointer in self.blocks:

            if pointer == "/naics" or pointer.startswith(
                "/naics/"
            ):

                value, sources = self.get(pointer)

                if (
                    isinstance(value, str)
                    and len(value) == 6
                    and value.isascii()
                    and value.isdigit()
                ):

                    naics_values.append(value)
                    naics_sources.extend(sources)

        unique_naics = list(
            dict.fromkeys(naics_values)
        )

        if len(unique_naics) == 1:

            recorder.record(
                name="naics_code",
                value=unique_naics[0],
                sources=naics_sources,
                status="unverified",
                reason=(
                    "Notice NAICS candidate; "
                    "amendment review pending."
                ),
                inspected_sources=[self.source],
            )

        elif len(unique_naics) > 1:

            recorder.record(
                name="naics_code",
                value=None,
                sources=naics_sources,
                status="conflicting",
                reason=(
                    "Multiple NAICS codes appear in notice "
                    "metadata; controlling code not established."
                ),
                inspected_sources=[self.source],
            )

        # Preserve the original offset and timezone.
        deadline, deadline_sources = self.get(
            "/response_deadline"
        )

        timezone, timezone_sources = self.get(
            "/response_deadline_time_zone"
        )

        if isinstance(deadline, str) and isinstance(
            timezone,
            str,
        ):

            candidate = {
                "datetime": deadline,
                "timezone": timezone,
            }

            try:

                validate_field_value(
                    "response_deadline",
                    candidate,
                )

            except ValueError:

                recorder.record(
                    name="response_deadline",
                    value=None,
                    sources=(
                        deadline_sources + timezone_sources
                    ),
                    status="unverified",
                    reason=(
                        "Notice deadline could not be "
                        "validated as timezone-aware."
                    ),
                    inspected_sources=[self.source],
                )

            else:

                recorder.record(
                    name="response_deadline",
                    value=candidate,
                    sources=(
                        deadline_sources + timezone_sources
                    ),
                    status="unverified",
                    reason=(
                        "Notice deadline candidate; "
                        "amendment review pending."
                    ),
                    inspected_sources=[self.source],
                )

        # Reconstruct contacts from indexed JSON array fields.
        contact_indices = set()

        for pointer in self.blocks:

            parts = pointer.split("/")

            if (
                len(parts) == 4
                and parts[1] == "contacts"
                and parts[2].isdigit()
            ):
                contact_indices.add(int(parts[2]))

        contacts = []
        contact_sources = []

        mapping = {
            "name": "fullName",
            "role": "type",
            "email": "email",
            "phone": "phone",
        }

        for number in sorted(contact_indices):

            contact = {}

            for target, original in mapping.items():

                value, sources = self.get(
                    f"/contacts/{number}/{original}"
                )

                contact[target] = (
                    value if isinstance(value, str)
                    else None
                )

                contact_sources.extend(sources)

            if any(contact.values()):
                contacts.append(contact)

        if contacts:

            recorder.record(
                name="contacts",
                value=contacts,
                sources=contact_sources,
                status="unverified",
                reason=(
                    "Notice contact candidates; "
                    "submission instructions review pending."
                ),
                inspected_sources=[self.source],
            )

        # Do not map 'posted' to issue_date.
        # Do not map place_of_performance to place_of_delivery.
        # Both require further source investigation.

        return recorder.sheet


def seed_intake(index, solicitation_id):
    """Initialize all fields and populate explicit notice candidates."""

    recorder = FieldRecorder(
        index,
        solicitation_id,
    )

    metadata = NoticeMetadata(
        index,
        solicitation_id,
    )

    metadata.extract(recorder)

    return recorder
