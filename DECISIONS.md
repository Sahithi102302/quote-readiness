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
The model provides workable local inference within the available hardware constraints.

The initial response contained misleading procurement definitions, reinforcing the need for evidence-grounded reasoning and deterministic verification.

## D002 - Configurable Model Interface

Use an OpenAI-compatible API client with a locally hosted Ollama endpoint.

Server address, API key, model identifier, inference parameters and execution limits are configurable through environment variables.

This avoids hardcoding model-specific dependencies. Compatibility with a second model remains untested.

## D003 - Model-Directed Tool Execution

Allow the model to select tools based on the question and observed results rather than predefined routing.

Python validates tool arguments and executes only registered functions within bounded execution steps.

Synthetic smoke tests:
- 4096-token context: 2/2 passed
- 8192-token context: 2/2 passed
- Final mean latency: 20.94 seconds

Multi-step reasoning and real-document accuracy remain to be evaluated.

## D004 - Context Window and Resource Management

The initial API smoke test used a 4096-token context despite the intended 8192-token configuration.

Restarted Ollama with:
- OLLAMA_CONTEXT_LENGTH=8192
- OLLAMA_NUM_PARALLEL=1
- OLLAMA_MAX_LOADED_MODELS=1

Verified the effective context using `ollama ps`. Both tool-calling tests passed after correction.

Bulk document parsing runs separately from model inference to reduce memory pressure.

Peak system memory consumption remains unmeasured.

## D005 - Dataset Integrity

Verify original attachments against the supplied SHA-256 manifest before ingestion.

The initial implementation incorrectly classified eight notice.json files as unexpected because the manifest covers attachments only.

Corrected the implementation to discover solicitation directories dynamically and validate notices separately.

Final results:
- Checksum-verified attachments: 33/33
- Structurally validated notices: 8/8
- Missing or modified attachments: 0
- Unexpected files: 0
- Integrity regression tests: 11/11 passed
- Dataset validation time: 0.057 seconds

Notice hashes are recorded for traceability but cannot establish original authenticity without supplied reference hashes.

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

Defer separate embedding models, dense retrieval, larger language models and complex orchestration frameworks unless evaluation demonstrates a need.

Rationale:
Reduce memory consumption, inference latency and implementation complexity within the 14-hour assessment budget.

Document ingestion and source-aware evidence generation are implemented and tested. Retrieval, full agent execution and citation verification remain pending.

## D007 - Source-Aware Document Ingestion

Use deterministic parsers for JSON, PDF, DOCX and XLSX, with local Tesseract OCR for scanned PDF pages.

Preserve page numbers, JSON paths, Word table rows, Excel cell coordinates, formulas, cached values and hidden worksheets.

Generate stable evidence identifiers and record extraction issues through a document coverage audit.

Final results:
- Documents processed: 41/41
- Solicitations covered: 8/8
- Unique evidence blocks: 1,432
- Native PDF evidence blocks: 384
- JSON evidence blocks: 302
- Word paragraph evidence blocks: 164
- Word table evidence blocks: 188
- Spreadsheet evidence blocks: 337
- OCR evidence blocks: 57
- Duplicate evidence identifiers: 0
- Failed or partial documents: 0
- Cumulative regression tests: 33/33 passed
- Regression test runtime: 2.23 seconds
- Ingestion runtime: 70.222 seconds
- Sampled Python RSS: 101.98 MB

Representative evidence checks confirmed technical specifications, spreadsheet line identifiers, cached formula values, hidden worksheets and cancellation amendment text.

Limitations:
Successful document processing does not guarantee complete or accurate extraction. Complex layouts, OCR errors and spreadsheet formatting may affect evidence quality.

Cached formulas are preserved but not recalculated. Sampled Python RSS excludes OCR subprocess memory and is not a true peak measurement.

## D008 - Adaptive OCR for Procurement Tables

Baseline OCR using 250 DPI and PSM 3 missed isolated line-item values in a scanned procurement table.

Compared four OCR configurations:
- 250 DPI, PSM 3: 0.69 seconds
- 300 DPI, PSM 6: 0.58 seconds
- 300 DPI, PSM 11: 0.67 seconds
- 350 DPI, PSM 11: 0.73 seconds

The 300 DPI, PSM 6 configuration recovered the missing line number, quantity and unit.

Retain primary OCR and trigger supplementary OCR when generic procurement table headings are detected. Preserve both outputs with distinct source locations and OCR configuration metadata.

Final results:
- Evidence blocks increased from 1,426 to 1,432
- Six supplementary OCR evidence blocks generated
- Offutt line number 0001 and quantity 1 Lot recovered
- Four additional regression tests passed
- Observed ingestion runtime increased from 65.976 to 70.222 seconds
- Observed runtime increase: 6.44%

Prefer reliable native text over overlapping OCR evidence. Preserve primary evidence if supplementary OCR fails.

Rationale:
Improve scanned-table extraction without applying expensive additional OCR to every document or introducing solicitation-specific extraction rules.

Limitations:
Table detection is heuristic. OCR may introduce recognition errors or overlapping content. Recovered values require source verification. Runtime measurements represent individual benchmark runs rather than averaged performance.

## D009 - Evidence Indexing and Retrieval

Use SQLite FTS5 with BM25 ranking and exact identifier matching for lightweight local evidence retrieval.

Index evidence text, source filenames, source locations and selected metadata. Support solicitation filtering, document filtering, evidence lookup, document discovery and worksheet discovery.

Preserve original evidence records and stable identifiers. Validate input records and reject duplicate evidence identifiers during index construction.

Results:
- Evidence blocks indexed: 1,432/1,432
- SQLite version: 3.45.1
- Database size: 6,828,032 bytes
- Index construction time: 0.121 seconds
- Cumulative regression tests: 52/52 passed
- Development retrieval checks: 8/8 passed
- Hit@5: 100%
- Hit@10: 100%
- MRR@10: 0.9167
- Mean retrieval latency: 3.071625 milliseconds

Manual validation confirmed technical specification retrieval, exact part-number matching, cancellation amendment retrieval, supplementary OCR retrieval and document discovery.

Rationale:
Lexical retrieval provides effective identifier-aware search without additional model memory or external services. Defer embeddings and semantic retrieval unless further evaluation demonstrates a need.

Limitations:
Development benchmarks use known evidence and do not establish held-out retrieval, question-answering or citation accuracy. Lexical vocabulary mismatch, overlapping OCR evidence and heuristic ranking remain potential limitations.

Retrieval result limits alone do not guarantee compliance with the model context window. Agent-level context budgeting remains necessary.

### D010 — Bounded Model-Directed Investigation and Context Recovery

- Implemented a custom investigation agent using locally served Qwen3.5 4B with six validated, read-only tools. The model selects tools, arguments, investigation paths, and termination based on observations.
- Enforced solicitation scope, tool allowlisting, argument validation, repetition limits, step limits, and context-budget guards.
- Added citation verification against indexed source text and evidence actually delivered to the model.
- Initial live benchmark passed 1/3 cases; cancellation and amended-deadline investigations terminated due to context-budget exhaustion.
- Introduced context compaction, bounded evidence excerpts, and persistent observation tracking. The recovery benchmark passed 3/3 cases, averaging 191.422 seconds per investigation.
- Added explicit block/text truncation metadata and pagination based on delivered block counts rather than requested limits.
- Hardened cancellation investigation succeeded in 201.265 seconds with four model-selected tool calls and two accepted citations.
- Final regression suite: 73/73 passed, including nine agent-specific tests.

**Trade-offs and limitations:** CPU inference remains the primary latency bottleneck. Context estimation is heuristic, compaction can discard useful context, and long evidence blocks may require additional retrieval. Citation validation establishes quotation grounding, not semantic entailment. Pagination metadata was validated, but live continuation using the returned offset was not observed. Mock security tests establish execution-layer restrictions, not comprehensive prompt-injection resistance. Benchmark results represent three known smoke-test cases rather than general accuracy.

### D011 — Structured intake and grouped investigation

Implemented a validated 24-field intake schema with evidence-backed
recording, explicit uncertainty states, notice metadata candidates,
and grouped model-directed investigation. Grouping reduces the need
for independent model calls for every field.

### D012 — Deterministic spreadsheet extraction

The model selects the worksheet, row boundaries, and column mappings;
Python extracts original indexed cell values and preserves citations.
Cisco extraction produced 84 items across rows 2–93. Coast Guard
extraction produced three items and preserved formula anomalies.
Extracted collections remain unverified pending completeness and
amendment review.

### D013 — Structured investigation limitations

All 174 regression tests passed. Live Cisco product investigation
failed to invoke bulk extraction in both baseline (400.641s) and
recovery (348.141s) experiments. Recovery improved worksheet discovery
but not tool progression. Repeated-call protection worked correctly.
Incomplete results are retained without inventing missing values.
Further model optimization was deferred to prioritize deliverables.

### D014 — Conservative amendment resolution

Preserve competing field evidence and prevent later null or repeated recordings from silently erasing existing findings. Amendment resolution requires explicit review, validated citations and a recorded rationale. Automatic semantic precedence and collection replacement remain limitations.

### D015 — Resolution evidence discovery

Use general procurement-language patterns to discover amendment, cancellation, deadline, NAICS, replacement document, controlling identifier, formula correction and Sources Sought candidates. The improved benchmark scanned all 1,432 indexed evidence blocks across eight solicitations in 0.985 seconds without model inference. Pattern matches are candidates, not verified controlling requirements.

### D016 — Intake and readiness integration

Integrate resolution discovery into structured intake, provide bounded candidate hints to the model, and retain discovery and readiness information in partial outputs. Readiness uses an explicit reference date and distinguishes candidate deadlines from confirmed deadlines. All 194 regression tests passed. Four real-data seed-only integration runs preserved expected discovery counts. Live model use of resolution hints and complete autonomous intake remain unvalidated.