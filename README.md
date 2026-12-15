# FinIntel — Agentic Financial Intelligence over SEC Filings

[![CI](https://github.com/jessecyc/finintel-agentic-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/jessecyc/finintel-agentic-rag/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

FinIntel answers financial questions about public companies with **exact numbers and
verifiable citations**. It ingests SEC EDGAR filings and XBRL financial data, retrieves
evidence with hybrid search, and runs a **LangGraph agent** that fetches structured facts
with read-only SQL, computes ratios with a **deterministic calculator**, verifies every cited
number, and abstains when evidence is insufficient.

> "Compare NVIDIA and AMD's revenue growth and gross margins over the past three fiscal years."
> → per-company, per-year values from XBRL facts (with accession numbers), calculations with
> formula and inputs, a comparison table and trend chart, rule-based interpretation, and a
> list of anything that could not be answered.

![FinIntel UI: multi-company comparison with cited, verified figures](docs/images/ui-answer.jpg)

<sub>Streamlit UI on the offline demo corpus (fictional companies). Live agent steps, latency, cost, context tokens and verification status above the answer.</sub>

Answers keep four kinds of content apart: **retrieved facts** (cited XBRL values or filing
text), **calculated results** (formula, inputs, steps), **interpretations** (labelled), and
**unavailable information** (what is missing and why).

## Status: what is implemented, tested, and measured

| Area | Status |
|---|---|
| SEC client (User-Agent, ≤5 req/s, retries honouring `Retry-After`, disk cache, offline mode) | Implemented, unit-tested with mocked HTTP |
| Parsing (inline-XBRL HTML, PDF), 10-K/10-Q section detection, table linearization, section-aware chunking | Implemented, run on 40 real filings (0 failures); PDF path unit-tested only |
| XBRL normalization (fiscal calendars, 52/53-week years, units, duplicates, amendments, restatements, point-in-time "as of") | Implemented, tested |
| PostgreSQL + pgvector (HNSW, NUMERIC, read-only role and views) and a SQLite fallback | Tested locally on PGlite (Postgres 17 + pgvector in WASM); CI uses a `pgvector/pgvector:pg17` service |
| BM25, dense (bge-small, CPU), RRF hybrid, cross-encoder reranking, metadata filters, query rewriting, dedup, traces | Implemented and benchmarked |
| LangGraph agent: classify → plan → tools → reflect → compose → verify, with budgets and timeouts | Implemented, tested (deterministic mode, plus LLM paths with a scripted model) |
| Read-only SQL tool (sqlglot AST allow-list + bound params + read-only transaction/role) | Implemented, tested against SQLite and Postgres |
| Prompt-injection defenses (detection, neutralization, plan isolation, output verification) | Implemented, tested with an injected filing |
| FastAPI (request IDs, rate limiting, caching, error contract), Streamlit UI | Implemented, tested (API) and driven in a browser (UI) |
| OpenTelemetry tracing (console / OTLP / Langfuse OTLP endpoint) | Implemented, unit-tested; **no Langfuse or Jaeger instance was run** |
| Claude provider (structured outputs, spending limits, refusal fallback) | Implemented, tested against a fake client and used for the evaluation with Claude Opus 5.5 under a hard spending cap |
| Evaluation harness: configs A–F, 6 ablations, retrieval and verifier benchmarks, bootstrap CIs, plots | Implemented, run on real filings (development and held-out questions) and on the synthetic corpus |
| Docker, docker-compose, GitHub Actions | CI green (lint, tests on 3.12/3.13 with real Postgres+pgvector, **Docker image build**, evaluation smoke). The compose stack itself was not run (no Docker locally) |
| AWS deployment | Reference architecture in [docs/deployment.md](docs/deployment.md); **not deployed** |
| 10-Q / quarterly questions (incl. Q4 derived as FY − 9-month YTD), follow-up questions, SSE streaming, API-key auth, persistent spend cap | Implemented, tested |
| Real SEC corpus | 8 companies, 40 filings, 9,705 chunks, 32,229 XBRL facts ingested and evaluated; see [Evaluation](#evaluation) |

The test suite (208 tests, including PostgreSQL/pgvector integration tests) runs without
credentials or network access. **CI is green** on GitHub Actions: lint, mypy, tests on Python 3.12 and 3.13 against a real
`pgvector/pgvector:pg17` service, the Docker image build, and an evaluation smoke run.

## Architecture

```mermaid
flowchart LR
  subgraph Ingestion
    SEC[SEC EDGAR<br/>submissions · companyfacts · Archives] --> CL[SEC client<br/>rate limit · retry · cache]
    CL --> P[HTML/PDF parser<br/>sections · tables]
    P --> CH[Section-aware chunker]
    CL --> X[XBRL normalizer<br/>fiscal years · units · restatements]
  end
  CH --> DB[(PostgreSQL + pgvector<br/>chunks · embeddings · facts)]
  X --> DB
  DB --> R[Hybrid retrieval<br/>BM25 + dense → RRF → optional rerank]
  DB --> F[Facts service<br/>point-in-time values]
  subgraph Agent[LangGraph agent]
    U[understand] --> PL[plan] --> EX[execute tools] --> RF[reflect] --> EX
    RF --> CO[compose] --> VE[verify] --> FI[finalize]
  end
  R --> EX
  F --> EX
  EX --> SQL[read-only SQL] & CALC[calculator] & DIFF[risk diff]
  FI --> API[FastAPI] --> UI[Streamlit]
  API -. OTel spans .-> OBS[Jaeger / Langfuse]
```

![Deterministic calculation breakdown with input citations](docs/images/ui-calculations.jpg)

More diagrams (sequence, data model, retrieval pipeline) are in
[docs/architecture.md](docs/architecture.md).

## Quickstart

### 1. Offline demo: no network, no API keys (about 1 minute)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev,ml,llm]"
python -m finintel demo            # ingests a synthetic 3-company corpus and answers 4 questions
pytest                             # 208 tests (integration tests need FININTEL_TEST_PG_URL or PGlite)
```

The synthetic corpus contains **fictional companies** (Acme, Globex, Initech) in the exact
JSON/HTML shapes SEC serves. It is served at the real SEC URLs through an HTTP mock, so the
production ingestion code runs end to end.

### 2. Real SEC data (8 companies, latest three 10-Ks and two 10-Qs each)

```bash
cp .env.example .env               # set SEC_USER_AGENT="Your Name your.email@domain.com"
# Windows: powershell -ExecutionPolicy Bypass -File scripts\configure_env.ps1   (prompts for email + API key)
python -m finintel ingest          # make ingest-demo  (~60 SEC requests, cached under data/cache)
python -m finintel ask "Compare NVIDIA and AMD's revenue growth and gross margins over the past three fiscal years."
python -m finintel serve           # API on :8000  (make run)
python -m finintel ui              # Streamlit on :8501  (make ui)
```

SEC asks automated clients to identify themselves with a contact email. FinIntel refuses to
run without `SEC_USER_AGENT` and logs a warning for placeholder addresses.

### 3. Docker Compose (PostgreSQL + pgvector, Redis, API, UI)

```bash
docker compose up -d --build db redis api ui
docker compose run --rm ingest
open http://localhost:8501
```

### API

| Endpoint | Purpose |
|---|---|
| `POST /v1/query` | answer with any system (`agent`, `rag_*`, `direct_llm`); `conversation_id` enables follow-ups |
| `POST /v1/query/stream` | server-sent events: one event per agent step, then the answer |
| `POST /v1/search` | retrieval only, with per-stage scores and trace |
| `GET /v1/metrics/{ticker}` | metric series (`metric`, `years`, `policy`), incl. derived metrics |
| `GET /v1/companies`, `/v1/filings`, `/v1/config`, `/health`, `/ready` | metadata and probes |

Set `FININTEL_API_KEYS=key1,key2` to require an `X-API-Key` header on `/v1/*`.

### Commands

| Make target | Equivalent (Windows-friendly) | What it does |
|---|---|---|
| `make setup` | `pip install -e ".[dev,ml,llm]"` | install |
| `make ingest-demo` | `python -m finintel ingest` | download + parse + embed real filings |
| `make demo` | `python -m finintel demo` | offline end-to-end demo |
| `make run` / `make ui` | `python -m finintel serve` / `ui` | API / UI |
| `make test` | `pytest` | all tests |
| `make dataset` | `python -m finintel build-dataset --variant dev` (and `holdout`) | FinIntel-QA from XBRL ground truth |
| `make evaluate` | `python -m finintel evaluate` | configs A–F + ablations → `results/latest/` |
| `make benchmark` | `python benchmarks/run_benchmarks.py` | latency / throughput |
| `make setup-pglite` | `python scripts/setup_pglite.py` | local Postgres+pgvector for tests without Docker |
| `make doctor` | `python -m finintel doctor` | check `.env`, database, models (prints yes/no only) |
| `make real-run` | `python -m finintel real-run --variant dev` (or `holdout`) | ingest → dataset → evaluation → capped Claude run → benchmarks |
| — | `python -m finintel llm-check` | one tiny structured-output call to Claude (opt-in) |

## Evaluation

Every configuration answers the **same questions**: A Claude alone, B dense RAG, C BM25 RAG, D hybrid RAG,
E hybrid + rerank RAG, F the agent, plus agent ablations. Full method, caveats and all tables:
[docs/evaluation-report.md](docs/evaluation-report.md).

**Held-out questions on real SEC filings** (8 companies, 40 filings, 32,229 XBRL facts), Claude Opus 5.5, n=36:

| System | Accuracy [95% CI] | All figures right | Cost per correct answer |
|---|---|---|---|
| A. Claude alone | 18/36 = 0.500 [0.361, 0.667] | 17/22 | $0.031 |
| D. Claude + hybrid RAG | 23/36 = 0.639 [0.500, 0.806] | 17/22 | $0.059 |
| **F. Agent + Claude** | **33/36 = 0.917 [0.833, 1.000]** | **22/22** | $0.051 |

Without any LLM (n=94), the rule-based agent scores 0.894 [0.830, 0.957]. Removing its SQL/XBRL tools
lowers that to 0.383, and removing the calculator to 0.564.

What to keep in mind:

* The clearest advantage is **exact figures**: +0.227 [+0.045, +0.409] against Claude + RAG (paired 95% CI). Much of the overall gap
  comes from risk-factor changes and restatements, whose expected answers are computed with the agent's own tools.
  Without those and the narrative questions, the lead is 22/25 to 20/25, which could be chance.
* Claude alone already knows many FY2024–FY2025 figures. It fails on recent quarters and cites no sources.
* Cross-encoder reranking added about two seconds per query with no measured gain, so it is off by default.
* Citation verification caught nearly all *injected* errors, but in the held-out run it removed 6 sentences from
  Claude's drafts and all 6 were correct. The causes are fixed since.
* One scoring rule was corrected after the held-out run. The correction lowered the rule-based agent from
  0.979 to 0.894; both versions are in the report.

## Repository layout

```
src/finintel/
  ingestion/   sec_client.py, filings.py, xbrl.py, pipeline.py
  processing/  html_parser.py, sections.py, chunking.py, text.py
  storage/     db.py (schema, pgvector/SQLite types, read-only role), repository.py
  embeddings/  providers.py (hashing, fastembed bge-small)
  retrieval/   retrievers.py (BM25, dense, RRF, rerankers), pipeline.py
  financial/   metrics.py (XBRL concept catalog), facts_service.py, calculator.py
  agent/       graph.py (LangGraph), planner.py, tools.py, sql_guard.py, composer.py, verifier.py, schemas.py
  llm/         providers.py (Claude, scripted test LLM, pricing, spend ledger)
  evaluation/  dataset.py, systems.py (A–F), metrics.py, runner.py
  api/app.py   ui/streamlit_app.py   cli.py   nlu.py   analysis.py   security.py   observability.py   cache.py
tests/unit, tests/integration   scripts/   benchmarks/   evaluations/   results/   docs/   docker/
```

## Documentation

* [PLAN.md](PLAN.md) · [PROGRESS.md](PROGRESS.md)
* [Architecture](docs/architecture.md) · [Design decisions](docs/design-decisions.md)
* [Evaluation report](docs/evaluation-report.md) · [Datasets](evaluations/README.md)
* [Deployment](docs/deployment.md) · [Interview guide](docs/interview-guide.md) · [Resume bullets](docs/resume-bullets.md)

## Data and licensing

SEC EDGAR data is public. Downloads are cached locally and **not committed**. FinanceBench
is fetched on demand by `scripts/download_financebench.py`; its Hugging Face card lists
CC BY-NC 4.0 (non-commercial). Code: MIT.
