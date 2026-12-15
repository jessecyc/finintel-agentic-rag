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

* 138 tests pass (`pytest`), including 4 PostgreSQL 17 + pgvector integration tests on PGlite; ruff lint + format clean.
* GitHub Actions CI green: lint; tests on Python 3.12 and 3.13 against a real `pgvector/pgvector:pg17` service; Docker image build; evaluation smoke.
* Agent 1.000 vs hybrid+rerank RAG 0.537 answer accuracy (41 questions); calculator
  ablation −0.293 [−0.439, −0.146]; SQL-tools ablation −0.146 [−0.268, −0.049].
* Verifier: 122/122 injected errors flagged, 0/56 false positives.
* Retrieval (bge-small): dense Recall@5 0.898, BM25 0.775, hybrid 0.837, hybrid + cross-encoder 0.855.
* Latency: hybrid retrieval ~20 ms P50; the cross-encoder adds ~0.8–1.3 s on CPU; cached API
  responses ~4 ms.

## Not yet done / not verified

| Item | Why | How to complete |
|---|---|---|
| Real SEC ingestion and evaluation | `SEC_USER_AGENT` must be written to `.env` by the owner (the privacy plugin blocks the assistant from writing the email) | Set it, then `python -m finintel real-run` |
| LLM configurations (A, LLM reader, LLM planner/composer, verification ablation with an LLM) | Owner approved Opus 5.5 with a $10 cap; `ANTHROPIC_API_KEY` not yet in `.env` | Add the key; `real-run` sizes the sample from a 3-question pilot and stops within the persistent cap |
| FinanceBench evaluation | Needs FinanceBench's fiscal years ingested (FY2015–2023) | `make financebench`, ingest those years, `evaluate --financebench ...` |
| Docker compose stack (run) | Docker not installed on the development machine (the image itself builds in CI) | `docker compose up -d --build` |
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

## Added in the second session

* Quarterly (10-Q) questions: `fiscal_period` throughout facts → tools → agent → scoring; Q4 derived as
  FY − nine-month YTD when not tagged; latest-10-Q selection (`FININTEL_TENQ_QUARTERS_BACK`).
* Follow-up questions (`conversation_id`): short follow-ups inherit companies/metrics/period from the
  previous turn; risk/conflict follow-ups keep their task type; unknown companies never inherit.
* `POST /v1/query/stream` (SSE per agent step), UI live progress, optional API-key auth.
* Persistent spending cap (`data/llm_spend.json`), explicit Anthropic base URL, refusal-fallback retry.
* `finintel doctor`, `finintel llm-check`, `finintel real-run`; evaluation `--configs/--limit`.
* Published to https://github.com/jessecyc/finintel-agentic-rag (CI green).

## Real-data run (third session)

* Ingested 8 companies / 40 filings / 8,905 chunks / 32,229 XBRL observations; spot checks exact.
* Real-filing parser fixes: inline-span text joining (Microsoft), running page headers (Microsoft),
  Intel heading variants; injection-scanner false positives fixed (11 → see `finintel rescan-security`).
* Claude path verified against the live API (`finintel llm-check`: structured output OK, $0.0014).
* `real-run --skip-ingest --run-name real_v1` executes the evaluation and the capped Claude run.
