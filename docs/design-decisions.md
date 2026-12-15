# Design decisions

Each entry: the decision, why it was made, and the trade-off accepted. Every listed
technology has a concrete, testable job; none was added for keyword coverage.

## Data and correctness

**D1. Numbers come from XBRL facts, not from text.** SEC Company Facts gives tagged,
unit-annotated values with accession numbers. Reading numbers from HTML tables is
error-prone (wrong column, scale, sign). Text retrieval is kept for narrative questions, for
supporting context, and as a fallback when a fact is missing.
*Trade-off:* XBRL tags vary by company and over time, so the metric catalog
(`financial/metrics.py`) maps each business metric to ordered concept candidates and records
which concept was used.

**D2. The fiscal year is derived from the period end date, not from the filing's `fy`.**
In Company Facts, `fy`/`fp` describe the filing: the FY2024 10-K tags FY2022 and FY2023
values with `fy=2024`. `FiscalCalendar` uses the company's `fiscalYearEnd` with a ±10-day
tolerance for 52/53-week years (NVIDIA ends on the last Sunday of January, Apple on the last
Saturday of September), labelling years that end in the first week of January by the prior
year. A sanity check counts mismatches against current-period 10-K facts.

**D3. Every observation is stored, and a value is chosen with an explicit policy.**
`latest` (reflects restatements), `original` (as first reported), or `as_of=<date>` (only
values filed on or before the date). `as_of` is what prevents look-ahead bias in
historical analysis or backtests. Restatements are surfaced to users (`restated` flag,
`detect_fact_conflicts` tool) rather than silently resolved.

**D4. Units and scale are preserved.** Values are stored in their reported unit (`USD`,
`USD/shares`, `shares`) as `NUMERIC`, or as canonical strings on SQLite, so there is no
float rounding. Display formatting happens only at the edge.

**D5. Decimal calculator; the LLM never does arithmetic.** Expressions are parsed with
`ast` and evaluated over an allow-list of node types with `Decimal` at 34-digit precision,
so `0.1 + 0.2 == 0.3`, division by zero is a typed error, and code execution is impossible.
Every calculation records its expression, inputs with citations, and steps, and the verifier
re-runs it.

## Retrieval

**D6. Section-aware chunking with linearized tables and contextual headers.** Chunks never
cross 10-K Items. Tables are linearized as `Label | header: value | …`, so a value stays
attached to its fiscal-year column after chunking. A header ("Acme (ACME) 10-K FY2024 —
Risk Factors") is embedded and indexed with the chunk but stored separately, so quotes
contain only filing text. Default size is 350 tokens with 50 overlap: big enough for a
statement table, small enough for precise citations and a 512-token encoder.

**D7. BM25 plus dense, fused with RRF.** Financial questions mix exact tokens (tickers,
"10-K", line-item names, figures like "60,922") that BM25 handles well with paraphrase
("top line", "profitability") that embeddings handle well. RRF is rank-based, so BM25's
unbounded scores and cosine similarities need no calibration (k=60, Cormack et al. 2009).

**D8. Cross-encoder reranking is optional and its cost is measured (see D29 for the outcome).** On this CPU,
reranking 40 candidates with `ms-marco-MiniLM-L-6-v2` costs about 0.8–1.3 s P50, versus
about 15–20 ms for hybrid retrieval without it. The agent applies metadata filters first, so
far fewer candidates are reranked. The latency/quality trade-off is reported, not assumed.

**D9. Metadata filters are inferred from the question.** Ticker and fiscal-year filters
reduce cross-company contamination. For metric questions the year filter includes t+1,
because a FY-t figure is re-reported (possibly restated) as a comparative in the next 10-K.
That fix came out of the retrieval benchmark.

**D10. In-memory BM25, pgvector for dense.** A few thousand chunks per company fit easily in
memory. PostgreSQL full-text search (`ts_rank`) is not BM25. At larger scale the path is
OpenSearch, or a BM25 extension (ParadeDB `pg_search`), behind the same `Retriever` interface.

## Agent

**D11. LangGraph state machine with explicit budgets.** Nodes: understand → plan → execute ⇄
reflect → compose → verify → finalize. The loop is bounded by max steps, max tool calls,
wall-clock deadline, and per-query USD budget; skipped steps are reported as "unavailable".
LangGraph gives typed state, conditional edges, and a recursion limit. The graph is small
enough to read in one file.

**D12. A deterministic core, with the LLM optional.** The rule-based NLU, planner, and
composer answer the supported question types with no model at all, which is how the full
test suite and CI run with no keys. When Claude is configured, it proposes plans and writes
answers. Its plans are validated against the tool registry and its claims go through the
same verifier, and any LLM failure falls back to the deterministic path.

**D13. Plan isolation against prompt injection.** Tool calls are derived from the user's
question only. Retrieved text can never add a tool call. Documents are scanned at ingestion
(`injection_flags`), neutralized and wrapped in `<untrusted_document>` before any LLM sees
them, never quoted as answers when flagged, and every number in the answer must trace to a
fact, a calculation, or the cited text.

**D14. SQL is defended in three layers.** (1) sqlglot AST validation: one statement,
SELECT/CTE only, allow-listed `v_*` views, no dangerous functions, row cap. (2) Bound
parameters. (3) A read-only engine: on PostgreSQL every transaction is `READ ONLY` with a
`statement_timeout` and `SET LOCAL ROLE finintel_reader`, a role that can only SELECT the
views; on SQLite, `mode=ro` plus `query_only`.

**D15. Verify, then remove or abstain.** Unsupported claims are removed (or only reported
when verification is disabled for ablations). An answer with no surviving claim becomes an
abstention, so it's better to say "insufficient evidence" than to ship an uncited number.

## Platform

**D16. PostgreSQL + pgvector in production, SQLite as a fallback.** One SQLAlchemy Core
schema with dialect-specific `TypeDecorator`s (`vector(n)` vs float32 bytes, `NUMERIC` vs
string). SQLite makes `pip install && python -m finintel demo` work anywhere. PGlite
(Postgres 17 + pgvector compiled to WASM) runs the Postgres integration tests on machines
without Docker.

**D17. PgBouncer-compatible settings.** `db_prepared_statements=false`, `db_null_pool=true`
and `db_insert_batch_size` exist because transaction-pooling proxies (and PGlite, a single
shared session) break server-side prepared statements and long-lived pooled connections.

**D18. OpenTelemetry instead of a vendor SDK.** Spans wrap HTTP requests, agent nodes,
tools, and retrieval. The OTLP exporter targets Jaeger locally, or Langfuse's
`/api/public/otel` endpoint when its keys are set. Logs are JSON with `request_id` and
`trace_id` for correlation.

**D19. Paid models are opt-in, with hard limits.** `FININTEL_ALLOW_PAID_APIS` must be true.
Each call's worst-case cost (prompt estimate + `max_tokens`) is checked against the
per-query and process budgets before it is sent. Claude calls use JSON-schema structured
outputs, an explicit `effort`, and the server-side refusal fallback.

**D20. Redis only where shared state is needed.** The response cache and rate-limit counters
must be shared across API replicas. Single-process development uses in-memory backends.

## Added later

**D21. Q4 is derived, not assumed.** Companies seldom tag a standalone fourth quarter. The facts
service computes Q4 = FY − nine-month YTD with the Decimal calculator, flags the value as
derived, and cites both inputs. Mixing annual and quarterly periods in one question is not
supported (one period per company per question).

**D22. Deterministic follow-ups.** Conversation memory stores the previous turn's entities, not
free text. A short follow-up inherits only what it lacks, which keeps follow-ups explainable
(inherited fields appear in the trace) and works without an LLM. The store uses the cache
interface, so it is shared across API replicas when Redis is configured.

**D23. Spend cap enforced across processes.** The ledger is a small JSON file re-read before
every call. That is enough for a single-host evaluation budget; a multi-host deployment would
use Redis `INCRBYFLOAT` or the provider's organization-level spend limits.

**D24. SSE rather than WebSockets for progress.** Progress is one-way (server → client), and
SSE works through standard HTTP proxies with no extra protocol. LangGraph's
`stream_mode="updates"` yields once per node, so each SSE event is one agent step.

**D25. Parse like a browser, then remove page furniture.** Real 10-Ks split words across inline
elements and repeat "PART II / Item 7" on every page. Text is assembled the way a browser
renders it (inline elements join; block elements separate), and bare Part/Item lines that repeat
three or more times are dropped before sectioning. Both fixes came from inspecting section sizes
on the real corpus (Microsoft's MD&A was attributed to Item 6).

**D26. Tune security rules on real data, and measure false positives.** The injection scanner
flagged 11 legitimate chunks ("Securities Act as …"). Rules were tightened so that each requires
an attack-specific continuation, with tests for both the real false positives and real attacks.

**D27. Column headers are part of the data.** A linearized table row is only useful if each value
carries its full header. Real statements stack headers over several rows, let one header span
several columns ("For Years Ended December 31," over 2025 | 2024 | 2023), and put the unit label
in the same row as the years. The parser therefore spreads a header over its `colspan`, treats a
row of bare years as a header rather than data, starts a new header block when periods appear
mid-table, and applies a document-wide statement of units to tables that state none. It also
descends into inline-XBRL wrappers (`ix:nonNumeric`), which contain whole notes with their tables.

**D28. Required steps are code; extra steps are the model's.** With an LLM planner, the steps that
the question structurally needs (which facts, years and periods) are always added if the model's
plan lacks them. The model can add evidence but cannot lose a figure. Evidence is keyed by the
requested fiscal period, so a quarter fetched by mistake can never stand in for the annual value.
The retrieval mode is configuration and is not offered to the model as an argument.

**D29. Hybrid retrieval without reranking is the default.** The cross-encoder stays available
(`hybrid_rerank`), but on this project's questions it did not improve retrieval and costs about two
seconds per query on a laptop CPU. See the evaluation report for the measurements.

**D30. Report material restatements, count rounding.** Filers re-report old figures at a different
precision ($498.6M, later $499M). A change counts as a restatement only from 0.1% and $1M upwards;
smaller differences are counted but not listed. Restated values are printed with enough digits to
tell them apart.

**D31. Score the answer, not the wording.** Correctness checks use figures and content overlap, so
the deterministic composer, a RAG reader and an LLM are judged by the same rule. Model-written
metric names are mapped to the catalog ("Total revenue" → `revenue`); names that are not a
company-level metric ("Data Center revenue") stay unmapped and cannot match a company total.

**D32. Replay model responses in ablations.** Two runs of an LLM differ by chance. During an
evaluation run, an identical request returns the recorded response, so "with verification" and
"without verification" judge the same draft. Recorded cost and latency are reported as originally
measured. The API and UI never use the replay store.

**D33. Separate the questions used for fixing from the questions used for reporting.** The first
real-data run exposed bugs, and fixing them against the same questions would make any new score
optimistic. A second question set (other wording, periods, topics and company pairings) was
generated and run on committed code.
