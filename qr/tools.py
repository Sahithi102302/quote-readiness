"""Read-only investigation tools with strict validation and scoped access."""

from pydantic import BaseModel, ConfigDict, Field


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Search(Args):
    query: str = Field(min_length=1, max_length=500)
    solicitation: str | None = None
    source: str | None = None
    limit: int = Field(default=3, ge=1, le=5)


class Documents(Args):
    solicitation: str | None = None


class Worksheets(Documents):
    source: str | None = None


class Read(Args):
    source: str
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=2, ge=1, le=5)


class Get(Args):
    evidence_id: str


class Citation(Args):
    evidence_id: str
    quote: str = Field(min_length=1, max_length=1200)


class Finish(Args):
    answer: str = Field(min_length=1, max_length=4000)
    status: str = Field(
        pattern="^(answered|partial|insufficient_evidence)$"
    )
    citations: list[Citation] = Field(
        default_factory=list,
        max_length=12
    )


REGISTRY = {
    "search_evidence": (
        Search,
        "Search procurement text and identifiers; "
        "use short targeted terms."
    ),
    "list_documents": (
        Documents,
        "Discover indexed source filenames and block counts."
    ),
    "list_worksheets": (
        Worksheets,
        "Discover spreadsheet sheets including hidden sheets "
        "with evidence."
    ),
    "read_document": (
        Read,
        "Read sequential evidence from an exact indexed "
        "source filename; paginate with offset."
    ),
    "get_evidence": (
        Get,
        "Read a previously observed evidence ID in full."
    ),
    "finish": (
        Finish,
        "Finish with answer, status and exact quotes from "
        "observed evidence. Use insufficient_evidence "
        "if unsupported."
    ),
}


def definitions():
    """Return registered tool definitions for the LLM."""

    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": schema.model_json_schema(),
            },
        }
        for name, (schema, description) in REGISTRY.items()
    ]


class InvestigationTools:
    """Execute validated, read-only investigation operations."""

    def __init__(self, index, solicitation=None):
        self.index = index
        self.scope = solicitation
        self.observed = {}

    def _scope(self, requested):
        """Validate the requested solicitation scope."""

        if (
            self.scope
            and requested
            and requested != self.scope
        ):
            raise ValueError(
                "Solicitation outside investigation scope"
            )

        return self.scope or requested

    def _source(self, source):
        """Validate a source identifier before database access."""

        if source is None:
            return None

        if not source.strip():
            raise ValueError("Source cannot be empty")

        # Indexed source identifiers use relative POSIX paths.
        # Reject absolute paths and traversal attempts.
        if (
            source.startswith("/")
            or "\\" in source
            or ":" in source
            or "\x00" in source
            or any(
                part in ("", ".", "..")
                for part in source.split("/")
            )
        ):
            raise ValueError("Invalid source path")

        if (
            self.scope
            and not source.startswith(self.scope + "/")
        ):
            raise ValueError(
                "Source outside investigation scope"
            )

        return source

    def execute(self, name, args):
        """Validate and execute an explicitly registered tool."""

        # Step 1: Reject unknown tools.
        if name not in REGISTRY:
            raise ValueError("Unknown tool")

        # Step 2: Validate model-generated arguments.
        a = REGISTRY[name][0].model_validate(args)

        # Step 3: Handle final findings.
        if name == "finish":
            return a.model_dump()

        # Step 4: Validate scope before database access.
        if name == "list_documents":
            solicitation = self._scope(a.solicitation)

            return self.index.list_documents(
                solicitation
            )

        if name == "list_worksheets":
            solicitation = self._scope(a.solicitation)
            source = self._source(a.source)

            return self.index.list_worksheets(
                solicitation,
                source
            )

        # Step 5: Execute evidence retrieval.
        if name == "search_evidence":
            solicitation = self._scope(a.solicitation)
            source = self._source(a.source)

            blocks = self.index.search(
                a.query,
                solicitation=solicitation,
                source=source,
                limit=a.limit
            )

        elif name == "read_document":
            source = self._source(a.source)

            blocks = self.index.read_document(
                source,
                offset=a.offset,
                limit=a.limit
            )

        elif name == "get_evidence":
            # Only previously observed evidence can be requested.
            if a.evidence_id not in self.observed:
                raise ValueError(
                    "Unknown observed evidence ID"
                )

            block = self.index.get(a.evidence_id)

            if block is not None:
                self._scope(block.solicitation_id)
                self._source(block.source_file)
                blocks = [block]
            else:
                blocks = []

        else:
            raise ValueError("Unsupported tool operation")

        # Step 6: Return evidence with original provenance.
        return [
            {
                "evidence_id": block.evidence_id,
                "source_file": block.source_file,
                "location": block.location,
                "text": block.text,
                "extraction_method": block.extraction_method,
                "requires_review": block.metadata.get(
                    "requires_review",
                    False
                ),
            }
            for block in blocks
        ]