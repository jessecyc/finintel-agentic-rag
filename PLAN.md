# FinIntel — Implementation Plan

This plan is the working contract for the build. `PROGRESS.md` records what is
actually implemented and verified; this file records intent and design.

## 0. Environment findings (2026-12-14)

| Item | Finding | Consequence |
|---|---|---|
| OS | Windows 11, PowerShell + Git Bash | `make` is not installed: every Make target is a thin wrapper over `python -m finintel …`, so Windows users run the CLI directly. |
| Python | 3.13, 3.14, 3.15 installed | Use **3.13** (best wheel coverage: onnxruntime, psycopg, numpy). Docker and CI pin 3.13 too. |
| Docker | Not installed | Dockerfile/compose are written and linted but **cannot be run here**; this is stated in docs. CI uses a real pgvector service container. |
| PostgreSQL | Not installed | Local tests use **PGlite (Postgres 17 compiled to WASM, with pgvector)** through `py-pglite` + Node 26, so the real Postgres SQL path (pgvector `<=>`, read-only role, `statement_timeout`) is exercised locally. SQLite is the zero-dependency fallback backend. |
| Redis | Not installed | Redis cache/rate-limit backends are tested with `fakeredis`; in-memory backends are the default. |
| LLM keys | None configured at planning time (a key was added later; results in `docs/evaluation-report.md`) | Entire system runs in **deterministic mock mode**. The Claude provider is implemented and unit-tested against a fake client, but paid calls are opt-in (`FININTEL_ALLOW_PAID_APIS=true`) with spending limits. No paid benchmark numbers will be claimed. |
| SEC EDGAR | `data.sec.gov` and `www.sec.gov` reachable | `www.sec.gov` requires an email-shaped contact in the User-Agent. `SEC_USER_AGENT` is required configuration; development runs used a generic placeholder identifier at low volume. |
| pip | Global `pip.ini` adds an unreachable extra index | Project installs use `pip --isolated`. |

## 1. Scope decisions

* **Companies (default demo):** AAPL, MSFT, NVDA, AMD, INTC, QCOM, AVGO, TXN — 8 companies,
  5 of them semiconductors (for the "compare five semiconductor companies" query), and
  deliberately different fiscal-year ends (Sept, June, late Jan, Dec 52/53-week, early Nov).
* **Filings:** 10-K for the latest 3 fiscal years (configurable), plus optional latest 10-Q.
* **Structured data:** SEC Company Facts (XBRL) for all fiscal years, normalized and
  stored with original units, periods, accession numbers and filing dates.
* **No technology for keyword coverage only.** Each component must have a measurable or
  testable role (see `docs/design-decisions.md`).

## 2. Architecture (target)

```
SEC EDGAR (submissions, companyfacts, Archives)
  -> sec_client (rate limit <=5 req/s, retries w/ backoff, disk cache, UA from env)
  -> ingestion pipeline (incremental, content-hash dedup, ingestion_runs ledger)
      -> HTML/PDF parser -> section detector (10-K/10-Q Items) -> table linearizer
      -> section-aware chunker (token size/overlap configurable)
      -> XBRL normalizer (fiscal-year mapping, annual/quarterly/instant, units,
         duplicates, amendments, restatements, point-in-time "as of" support)
  -> PostgreSQL + pgvector  (SQLite fallback)
      companies, filings, sections, chunks, chunk_embeddings, financial_facts,
      ingestion_runs, read-only role + views for the SQL tool
  -> retrieval: BM25 | dense (pgvector / numpy) | hybrid RRF | + cross-encoder rerank
      metadata filters, query rewriting, context dedup, top-k, full trace
  -> LangGraph agent: guard -> classify -> plan -> execute tools (bounded loop)
      -> reflect/replan -> compose -> verify citations -> finalize/abstain
      tools: search_documents, get_financial_metric, run_sql (read-only, validated),
             calculate (safe AST, Decimal), compute_ratio, compare_companies,
             diff_sections (risk-factor changes), detect_fact_conflicts
  -> FastAPI (request/trace IDs, rate limiting, caching, error classification)
  -> Streamlit UI (filters, comparison tables, trend charts, citations, trace, cost)
  -> evaluation harness (configs A-F, ablations, bootstrap CIs, CSV/JSON, plots)
  -> observability: JSON logs + OpenTelemetry spans (OTLP -> Jaeger or Langfuse)
```

## 3. Phases and exit criteria

| Phase | Deliverables | Exit criteria |
|---|---|---|
| 1 | pyproject, config, logging, schema, SEC client, ingestion | Unit tests for SEC client (cache, retry, rate limit) and XBRL normalization pass; real ingest of 1 company succeeds. |
| 2 | Parsing, sectioning, chunking, embeddings, BM25 + dense, baseline RAG | Section detection works on real 10-Ks; retrieval returns relevant chunks. |
| 3 | Hybrid RRF, reranking, calculator, ratios, facts service | Deterministic numbers match XBRL; ratio unit tests pass. |
| 4 | LangGraph agent, citations, verification, SQL guard, injection defenses | Agent answers the six example query types in mock mode with citations; security tests pass. |
| 5 | FastAPI, Streamlit, observability, caching, rate limiting | API integration tests pass; UI renders against the API. |
| 6 | Eval datasets, harness, ablations, plots, docs, interview guide | Results files are generated by code from real runs; docs cite only those numbers. |

## 4. Evaluation design

* **FinIntel-QA (custom, verified):** questions generated from XBRL ground truth
  (independent of the text pipeline), plus narrative, comparison, and unanswerable
  questions. Retrieval relevance labels are produced by explicit, documented rules
  (target filing + value string / section + keyword). Spot-checked against filing text.
* **FinanceBench (open-source 150-question sample):** downloaded by script (not
  committed); evaluated only on questions whose filings are ingested.
* **Configurations:** A direct LLM, B dense RAG, C BM25 RAG, D hybrid RAG,
  E hybrid + rerank, F agentic RAG with structured tools.
  In mock mode, B–E use a deterministic extractive reader and A is reported as
  "not run (requires an LLM)". With an LLM configured, the same harness runs LLM readers.
* **Ablations:** hybrid vs single retrievers, rerank on/off, SQL tools on/off,
  calculator on/off, citation verification on/off.
* **Statistics:** bootstrap 95% CIs (question-level resampling); latency P50/P95.

## 5. Non-goals / honesty rules

* No fabricated benchmark numbers. Every number in docs comes from `results/`.
* Production-oriented features that were not deployed (AWS, Langfuse cloud, Docker runs
  on this machine) are labelled as such.
