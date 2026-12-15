# Resume bullets

Rules: only implemented features; only numbers that exist in `results/`; say which data
the numbers come from. **Replace the synthetic-corpus numbers with real-filing numbers**
after running `make ingest-demo && make dataset && make evaluate` (they will be in
`results/latest/report.md`).

## Bullets as of now (truthful today)

- **Built an agentic RAG platform over SEC filings** (Python, LangGraph, FastAPI, PostgreSQL +
  pgvector) that answers multi-company financial questions with cited XBRL facts and a
  deterministic Decimal calculator. The agent plans tool calls, runs read-only SQL, retries
  and abstains within step, time, and cost budgets, and verifies every number against its
  citation before answering.

- **Implemented hybrid retrieval** (BM25 + bge-small embeddings fused with Reciprocal Rank
  Fusion, cross-encoder reranking, metadata filters, query rewriting) with per-stage tracing,
  and an evaluation harness comparing 6 systems and 6 ablations on identical questions with
  bootstrap confidence intervals. The harness found and drove fixes for a fiscal-year
  filter recall bug and a narrative false-answer case.

- **Engineered correctness and safety controls:** fiscal-year normalization for 52/53-week
  calendars, restatement-aware point-in-time queries that prevent look-ahead bias, a
  sqlglot-validated read-only SQL tool, layered prompt-injection defenses, and a citation
  verifier that flagged 100% of 122 injected errors with 0 of 56 false positives
  (synthetic test corpus). Shipped with 138 credential-free tests, including
  PostgreSQL/pgvector integration tests, and green GitHub Actions CI (Python 3.12/3.13,
  real pgvector service, Docker build).

## Template after the real-filing run

- Built an agentic RAG system over **[N] SEC 10-K filings from 8 companies** that raised
  exact-numeric accuracy from **[E accuracy]** (hybrid + rerank RAG) to **[F accuracy]**
  ([95% CI]) on a **[n]-question** XBRL-grounded benchmark, by combining LangGraph tool
  planning, read-only SQL over XBRL facts, and a deterministic calculator.
- Improved Recall@5 from **[dense]** to **[hybrid+rerank]** with hybrid BM25/dense retrieval
  and RRF, and measured the reranking latency trade-off (**[x] ms → [y] ms P50**).
- Reduced unsupported claims from **[F-no_verification rate]** to **[F rate]** with citation
  verification (requires an LLM composer run; budgeted at **$[cost]** per successful query).
