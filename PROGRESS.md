# Progress

Last updated: 2026-12-15. "Verified" means executed on the development machine (Windows 11,
Python 3.13, CPU only), with the evidence named.

## Phase status

| Phase | Scope | Status | Evidence |
|---|---|---|---|
| 1 | Repo, config, schema, SEC client, ingestion | **Done** | `tests/unit/test_xbrl_and_sec.py`; ingestion of the synthetic corpus through the real HTTP path (`FixtureTransport`) |
| 2 | Parsing, sectioning, chunking, embeddings, BM25/dense, baseline RAG | **Done** | `tests/unit/test_text_and_parsing.py`; `results/fixtures_*` retrieval tables |
| 3 | Hybrid RRF, reranking, calculator, ratios, facts service | **Done** | `tests/unit/test_retrieval_nlu_facts.py`, `test_tools_security.py`; local cross-encoder + bge-small run |
| 4 | LangGraph agent, citations, verification, SQL guard, injection defenses | **Done** | `tests/unit/test_agent.py`, `test_llm_and_verifier.py` |
| 5 | FastAPI, Streamlit, observability, cache, rate limiting | **Done** | `tests/unit/test_api_eval_ingest.py`; API + UI driven in a browser (comparison table, trend charts, citations, trace tabs) |
| 6 | Evaluation, ablations, benchmarks, docs | **Done** on real filings (dev + held-out) and the synthetic corpus | `results/real_*`, `results/fixtures_*`, `results/benchmarks/real_final`, `docs/evaluation-report.md` |

## Verified results

* 208 tests pass (`pytest`), including PostgreSQL 17 + pgvector integration tests on PGlite; ruff and mypy clean.
* **Held-out questions on real filings, Claude Opus 5.5 (n=36):** agent 0.917 [0.833, 1.000], Claude + hybrid RAG
  0.639 [0.500, 0.806], Claude alone 0.500 [0.361, 0.667]. All figures right: 22/22 vs 17/22 vs 17/22.
* **Held-out, no LLM (n=94):** agent 0.894 [0.830, 0.957] (first scored as 0.979, before a scoring rule was corrected);
  without SQL tools 0.383; without calculator 0.564.
* Verifier: 771/772 injected errors flagged in rule-based answers; on Claude's drafts it removed 6 correct sentences (fixed).
* Caveats and all tables: `docs/evaluation-report.md`.

## Not yet done / not verified

| Item | Why | How to complete |
|---|---|---|
| Known open bug: a count the filing does not give ("How many retail stores did Apple operate?") is answered with loosely related sentences | Narrative abstention is based on word coverage | Check that a "how many" answer contains a number for the asked item |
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

## Evaluation repair and held-out run (fourth session)

* First real run (`results/real_v1*`) was distorted by parser, planner and scoring bugs; fixed with regression tests.
* Separate dev and held-out question sets; recorded LLM responses; scoring that does not depend on wording.
* Held-out run on frozen code, then one scoring correction applied to all systems; both scorings published.
* Bugs exposed by the held-out set fixed afterwards: margin-direction questions, years outside the data,
  growth phrasing with long company names, two verifier false positives, "(dollars in millions)" units.
* Hybrid retrieval without reranking is the default.
* Claude spend for all runs: $9.24 of the $10 cap.
