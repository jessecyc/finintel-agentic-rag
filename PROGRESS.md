# Progress

Last updated: 2026-12-14. "Verified" means executed on the development machine (Windows 11,
Python 3.13, CPU only), with the evidence named.

## Phase status

| Phase | Scope | Status | Evidence |
|---|---|---|---|
| 1 | Repo, config, schema, SEC client, ingestion | **Done** | `tests/unit/test_xbrl_and_sec.py`; ingestion of the synthetic corpus through the real HTTP path (`FixtureTransport`) |
| 2 | Parsing, sectioning, chunking, embeddings, BM25/dense, baseline RAG | **Done** | `tests/unit/test_text_and_parsing.py`; `results/fixtures_*` retrieval tables |
| 3 | Hybrid RRF, reranking, calculator, ratios, facts service | **Done** | `tests/unit/test_retrieval_nlu_facts.py`, `test_tools_security.py`; local cross-encoder + bge-small run |
| 4 | LangGraph agent, citations, verification, SQL guard, injection defenses | **Done** | `tests/unit/test_agent.py`, `test_llm_and_verifier.py` |
| 5 | FastAPI, Streamlit, observability, cache, rate limiting | **Done** | `tests/unit/test_api_eval_ingest.py`; API + UI driven in a browser (comparison table, trend charts, citations, trace tabs) |
| 6 | Evaluation, ablations, benchmarks, docs | **Done on the synthetic corpus**; real-filing run pending | `results/fixtures_smoke`, `results/fixtures_local_models`, `results/benchmarks/fixtures_local_models`, `docs/` |

## Verified results (synthetic corpus — harness validation only)

* 127 tests pass (`pytest`), including 4 PostgreSQL 17 + pgvector integration tests on PGlite; line coverage 86% (UI excluded); ruff lint + format clean.
* Agent 1.000 vs hybrid+rerank RAG 0.579 answer accuracy (38 questions); calculator
  ablation −0.316 [−0.474, −0.184].
* Verifier: 116/116 injected errors flagged, 0/53 false positives.
* Retrieval (bge-small): dense Recall@5 0.898, BM25 0.775, hybrid 0.837, hybrid + cross-encoder 0.855.
* Latency: hybrid retrieval ~20 ms P50; the cross-encoder adds ~0.8–1.3 s on CPU; cached API
  responses ~4 ms.

## Not yet done / not verified

| Item | Why | How to complete |
|---|---|---|
| Real SEC ingestion and evaluation | Development-time SEC download needed the owner's approval of the SEC contact identity (User-Agent) | Set `SEC_USER_AGENT`, then `make ingest-demo && make dataset && make evaluate` |
| LLM configurations (A, LLM readers, LLM planner/composer, verification ablation with an LLM) | No paid API enabled (by design: opt-in) | `FININTEL_LLM_PROVIDER=anthropic`, `FININTEL_ALLOW_PAID_APIS=true`, set budgets |
| FinanceBench evaluation | Needs FinanceBench's fiscal years ingested (FY2015–2023) | `make financebench`, ingest those years, `evaluate --financebench ...` |
| Docker image and compose stack | Docker not installed on the development machine | `docker compose up -d --build`; CI builds the image |
| GitHub Actions | Repository not pushed | Push to GitHub |
| Langfuse / Jaeger export | No instance running | Set Langfuse keys or `docker compose --profile observability up` |
| AWS | Reference architecture only | `docs/deployment.md` §6 |

## Bugs found by tests and evaluation (fixed, with regression tests)

1. Comparison questions exhausted the tool-call budget → default raised to 48 and derived
   metrics computed only for the years needed.
2. Verifier treated "10" in "10-K" as a numeric claim → form names and FY labels excluded.
3. Growth phrased as "grow" was not recognized → growth vocabulary extended.
4. Narrative answers quoted loosely related sentences → IDF-weighted coverage threshold;
   section-naming words excluded; the same rule applied to RAG baselines for fairness.
5. Retrieval year filter excluded the next year's 10-K, where the value is re-reported →
   t+1 included for metric questions.
6. Citation labels named the fact's fiscal year instead of the filing it came from → the
   label now states the form, filing date, and accession.
7. Verbatim quotes containing numbers were only number-checked → explicit `quote` field,
   exact-match check.
8. PGlite and PgBouncer incompatibilities (prepared statements, large pipelined batches,
   pooled connections) → three database settings.
