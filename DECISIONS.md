# Engineering Decisions

## D001 - Initial local model selection

Hardware:
- Windows 11 Home, 64-bit
- AMD Ryzen 7 8840HS
- 8 physical cores and 16 logical processors
- 15.3 GB RAM
- Integrated Radeon 780M graphics

Inference server:
- Ollama 0.40.22

Initial model:
- Qwen3.5 4B
- Download size: 3.3 GB
- Loaded model size: 3.4 GB
- Context window: 8192 tokens
- Processor allocation: 100% CPU

Initial inference benchmark:
- Input tokens: 33
- Generated tokens: 109
- Total latency: 13.53 seconds
- Model loading time: 4.94 seconds
- Generation time: 8.13 seconds
- Generation throughput: 13.42 tokens/second
- Available system RAM after inference: 0.97 GB

Observed limitations:
- The model generated misleading generalizations
  about RFQs and Sources Sought notices.
- Available system memory was low.
- Peak memory consumption has not yet been measured.

Decision:
Retain the 4B model as the initial candidate.
Prioritize deterministic parsing, lexical retrieval,
bounded tool calls and evidence verification.
Defer larger models and embedding models.

Further validation:
- Tool-calling reliability
- Evidence-grounded extraction accuracy
- Peak memory consumption
- End-to-end report latency

## Dataset integrity and regression testing

Decision:
Verify the original procurement dataset using the
supplied SHA-256 checksum manifest before ingestion.

Rationale:
Procurement decisions must rely on intact and
traceable source documents.

Implementation:
- Streaming SHA-256 hashing.
- Missing and modified file detection.
- Unexpected file detection.
- Invalid checksum detection.
- Dataset path boundary validation.
- Machine-readable integrity reports.
- Six synthetic regression tests.

Resource considerations:
Hashing reads files in 1 MB chunks.
No language model is required for integrity checks.

Validation results:
Pending local execution.

## Dataset manifest coverage correction

### Initial observation

The original integrity checker successfully verified
all 33 manifest-listed attachments but incorrectly
classified eight original notice.json files as
unexpected.

All six initial regression tests passed, revealing
a gap in test coverage for the real dataset layout.

### Root cause

The supplied SHA-256 manifest covers attachments
rather than all procurement evidence files.

### Resolution

- Discover solicitation directories dynamically.
- Verify attachments against supplied checksums.
- Validate expected notice files separately.
- Record observed SHA-256 hashes for notice files.
- Reject missing, malformed or unexpected notices.
- Preserve all original assessment files.
- Add five notice-specific regression tests.

### Limitation

Notice files have no supplied reference checksum.
Structural validation and observed hashes do not
independently prove their original authenticity.

### Validation

Initial attachment verification: 33/33 passed.
Initial regression tests: 6/6 passed.
Updated verification and regression tests:
Pending execution.