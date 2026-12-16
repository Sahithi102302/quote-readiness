
"""Conservative readiness assessment and amendment evidence discovery."""

import re

from datetime import date, datetime

from qr.intake_schema import (
    FieldEntry,
    validate_field_value,
)


def merge_sources(*groups):
    """Merge citations without losing distinct supporting quotations."""

    return list({
        (source.evidence_id, source.quote): source
        for group in groups
        for source in group
    }.values())


def resolve_reviewed_amendment(
    recorder,
    name,
    value,
    sources,
    amendment_source,
    reason,
):
    """Apply an explicitly reviewed field-level amendment.

    The caller must establish semantic precedence. This function
    validates provenance, preserves competing evidence, and
    records the review rationale.
    """

    if name in ("line_items", "amendments"):
        raise ValueError(
            "Collection replacement requires separate "
            "completeness review"
        )

    previous = recorder.sheet.fields[name]

    if (
        not previous.sources
        or value is None
        or not reason.strip()
    ):
        raise ValueError(
            "Prior evidence, replacement value and "
            "review rationale required"
        )

    value = validate_field_value(name, value)

    current = [
        recorder.validate_source(source)
        for source in sources
    ]

    amendment = recorder.validate_source(
        amendment_source
    )

    if (
        not current
        or amendment.requires_review
        or any(
            source.requires_review
            for source in current
        )
    ):
        raise ValueError(
            "Reviewed native evidence required"
        )

    if "amend" not in amendment.quote.lower():
        raise ValueError(
            "Explicit amendment quotation required"
        )

    combined = merge_sources(
        previous.sources,
        current,
        [amendment],
    )

    if len({
        source.evidence_id
        for source in combined
    }) < 2:
        raise ValueError(
            "Distinct competing evidence required"
        )

    entry = FieldEntry(
        value=value,
        status="resolved_by_amendment",
        sources=combined,
        reason="Reviewed amendment: " + reason,
        inspected_sources=sorted(
            set(previous.inspected_sources)
            | {
                source.file
                for source in combined
            }
        ),
    )

    recorder.sheet.record(name, entry)

    recorder.history.append({
        "field": name,
        "previous": previous.model_dump(
            mode="json"
        ),
        "recorded": entry.model_dump(
            mode="json"
        ),
        "resolution_method": "explicit_review",
        "amendment_source": amendment.model_dump(
            mode="json"
        ),
    })

    return entry


def readiness_status(sheet, as_of):
    """Summarize recorded facts conservatively.

    Missing cancellation evidence does not establish
    that a solicitation is active.
    """

    reference = (
        date.fromisoformat(as_of)
        if isinstance(as_of, str)
        else as_of
    )

    if (
        not isinstance(reference, date)
        or isinstance(reference, datetime)
    ):
        raise ValueError(
            "as_of must be an ISO calendar date"
        )

    fields = sheet.fields

    trusted = {
        "confirmed",
        "resolved_by_amendment",
    }

    notice = fields["notice_type"]
    deadline = fields["response_deadline"]

    kind = str(
        notice.value or ""
    ).casefold()

    deadline_state = "unknown"

    if deadline.value is not None:

        due = datetime.fromisoformat(
            deadline.value["datetime"]
        ).date()

        if due < reference:
            deadline_state = "past"

        elif due == reference:
            deadline_state = "due_today"

        else:
            deadline_state = "future"

        if deadline.status not in trusted:
            deadline_state = (
                "candidate_" + deadline_state
            )

    conflicts = [
        name
        for name, entry in fields.items()
        if entry.status == "conflicting"
    ]

    unresolved = [
        name
        for name, entry in fields.items()
        if entry.status in (
            "unverified",
            "not_found",
        )
    ]

    if (
        notice.status in trusted
        and "cancel" in kind
    ):
        status = "cancelled"

    elif (
        notice.status in trusted
        and "sources sought" in kind
    ):
        status = "market_research"

    elif deadline_state == "past":
        status = "deadline_passed"

    else:
        status = "review_required"

    return {
        "status": status,
        "as_of": reference.isoformat(),
        "deadline_status": deadline_state,
        "conflicting_fields": conflicts,
        "unresolved_fields": unresolved,
        "notice_type_status": notice.status,
        "reason": (
            "Readiness is based on recorded fields; "
            "absence of cancellation evidence does "
            "not establish active status."
        ),
    }


# General procurement-language discovery patterns.
# These patterns contain no solicitation-specific
# identifiers, dates, or expected answers.

RESOLUTION_PATTERNS = {
    "cancellation": (
        r"\bcancel(?:led|ed|lation|s)?\b"
    ),

    "explicit_cancellation": (
        r"\bserves\s+to\s+cancel\s+the\s+solicitation\b"
        r"|\b(?:this|the)\s+solicitation\s+"
        r"(?:is|has\s+been)\s+(?:hereby\s+)?"
        r"cancel(?:led|ed)\b"
    ),

    "amendment": (
        r"\bamendment\b|\bamended\b"
    ),

    "deadline_change": (
        r"\b(?:extend|extended|extension|revise|revised|"
        r"change|changed|changes|added|new)\b"
        r".{0,180}\b(?:deadline|due date|closing date|"
        r"response\s+date|submission\s+date)\b"
    ),

    "naics_change": (
        r"\b(?:change|changed|changes|correct|corrected|"
        r"update|updated|updates)\b.{0,180}\bNAICS\b"
        r"|\bNAICS\b.{0,180}\b(?:change|changed|changes|"
        r"corrected|updated|updates)\b"
    ),

    "replacement_document": (
        r"\b(?:replace|replaced|replacement|"
        r"supersede|superseded|revised|"
        r"change|changed|changes)\b"
        r".{0,180}\b(?:pricing|worksheet|spreadsheet|"
        r"attachment|schedule|price\s+sheet)\b"
    ),

    "controlling_identifier": (
        r"\bcontrolling\s+(?:RFQ|solicitation)"
        r"\s+(?:number|identifier)\b"
        r"|\b(?:RFQ|solicitation)\s+number\b"
        r".{0,180}\b(?:email\s+subject|"
        r"quotation\s+submission)\b"
    ),

    "formula_correction": (
        r"\b(?:correct|corrected|correction|"
        r"modify|modified)\b"
        r".{0,100}\bformulas?\b"
    ),

    "sources_sought": (
        r"\bsources\s+sought\b"
    ),
}


def discover_resolution_evidence(
    index,
    solicitation_id,
):
    """Discover candidate amendment and cancellation evidence.

    Scan all indexed documents within one solicitation.

    Discovery does not establish semantic precedence.
    Every finding remains a candidate until reviewed.
    """

    from qr.intake_tools import (
        read_all_blocks,
        source_from_block,
    )

    compiled = {
        category: re.compile(
            pattern,
            re.IGNORECASE | re.DOTALL,
        )
        for category, pattern
        in RESOLUTION_PATTERNS.items()
    }

    findings = {
        category: []
        for category in compiled
    }

    seen = set()

    inspected_sources = []

    scanned_blocks = 0

    documents = index.list_documents(
        solicitation_id
    )

    for document in documents:

        source = document["source_file"]

        inspected_sources.append(source)

        for block in read_all_blocks(
            index,
            source,
        ):

            if (
                block.solicitation_id
                != solicitation_id
            ):
                raise ValueError(
                    "Resolution evidence outside scope"
                )

            if block.source_file != source:
                raise ValueError(
                    "Resolution source mismatch"
                )

            scanned_blocks += 1

            for category, pattern in compiled.items():

                match = pattern.search(
                    block.text
                )

                if match is None:
                    continue

                key = (
                    category,
                    block.evidence_id,
                )

                if key in seen:
                    continue

                seen.add(key)

                start = max(
                    0,
                    match.start() - 200,
                )

                end = min(
                    len(block.text),
                    match.end() + 400,
                )

                quote = block.text[start:end]

                citation = source_from_block(
                    block,
                    quote,
                )

                findings[category].append({
                    "category": category,
                    "status": "candidate",
                    "matched_text": match.group(),
                    "source": citation.model_dump(
                        mode="json"
                    ),
                })

    return {
        "solicitation_id": solicitation_id,

        "inspected_sources": inspected_sources,

        "scanned_blocks": scanned_blocks,

        "candidate_counts": {
            category: len(items)
            for category, items
            in findings.items()
        },

        "findings": findings,

        "limitations": (
            "Pattern-based discovery identifies "
            "candidate evidence only. It does not "
            "establish cancellation, amendment "
            "precedence or current requirements."
        ),
    }
