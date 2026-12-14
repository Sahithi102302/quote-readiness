# Engineering Decisions

## D001 - Local Model Selection

Selected Qwen3.5 4B served locally through Ollama.

Hardware:
- AMD Ryzen 7 8840HS, 8 cores, 16 threads
- 15.3 GB RAM
- Integrated Radeon 780M graphics
- Windows 11, Python 3.11.9

Initial benchmark:
- Generation throughput: 13.42 tokens/s
- Total inference latency: 13.53 seconds
- Loaded model size: 3.4 GB
- Available RAM after inference: 0.97 GB
- Processor allocation: 100% CPU

Rationale:
The model provides workable local inference within
the available hardware constraints.

The initial response contained misleading procurement
definitions, reinforcing the need for evidence-grounded
reasoning and deterministic verification.

## D002 - Configurable Model Interface

Use an OpenAI-compatible API client with a locally
hosted Ollama endpoint.

Server address, API key, model identifier, inference
parameters and execution limits are configurable
through environment variables.

This avoids hardcoding model-specific dependencies.
Compatibility with a second model remains untested.

## D003 - Model-Directed Tool Execution

Allow the model to select tools based on the question
and observed results rather than predefined routing.

Python validates tool arguments and executes only
registered functions within bounded execution steps.

Synthetic smoke tests:
- 4096-token context: 2/2 passed
- 8192-token context: 2/2 passed
- Final mean latency: 20.94 seconds

Multi-step reasoning and real-document accuracy
remain to be evaluated.

## D004 - Context Window and Resource Management

The initial API smoke test used a 4096-token context
despite the intended 8192-token configuration.

Restarted Ollama with:
- OLLAMA_CONTEXT_LENGTH=8192
- OLLAMA_NUM_PARALLEL=1
- OLLAMA_MAX_LOADED_MODELS=1

Verified the effective context using ollama ps.
Both tool-calling tests passed after correction.

Bulk document parsing will run separately from
model inference to reduce memory pressure.

Peak memory consumption remains unmeasured.

## D005 - Dataset Integrity

Verify original attachments against the supplied
SHA-256 manifest before ingestion.

The initial implementation incorrectly classified
eight notice.json files as unexpected because the
manifest covers attachments only.

Corrected the implementation to discover solicitation
directories dynamically and validate notices separately.

Final results:
- Checksum-verified attachments: 33/33
- Structurally validated notices: 8/8
- Missing or modified attachments: 0
- Unexpected files: 0
- Integrity regression tests: 11/11 passed
- Dataset validation time: 0.057 seconds

Notice hashes are recorded for traceability but
cannot establish original authenticity without
supplied reference hashes.

Original assessment files remain unchanged.

## D006 - Lightweight Processing Architecture

Prioritize:
- Deterministic multi-format document parsing
- Local OCR for scanned documents
- Source-aware evidence records
- SQLite-based lexical retrieval
- Bounded model-directed investigation
- Deterministic citation verification
- Explicit handling of missing and conflicting evidence

Defer separate embedding models, dense retrieval,
larger language models and complex orchestration
frameworks unless evaluation demonstrates a need.

Rationale:
Reduce memory consumption, inference latency and
implementation complexity within the 14-hour
assessment budget.

Document parsing, retrieval and full agent execution
remain to be implemented.