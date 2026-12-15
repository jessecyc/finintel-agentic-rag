# Evaluation report

> **Read this first.** All numbers below were produced by `python -m finintel evaluate` and
> are copied from `results/<run>/report.md`. So far they come from the **synthetic fixture
> corpus** (three fictional companies, 41 questions). That run validates the harness, the
> metrics, and the relative behaviour of components; it is **not** evidence of accuracy on
> real SEC filings. The real-filing evaluation (8 companies, `make ingest-demo && make
> dataset && make evaluate`, or `python -m finintel real-run`) has not been run yet: it needs the
> owner's SEC contact in `.env`. The Claude configurations (approved: Opus 5.5, $10 cap) need
> `ANTHROPIC_API_KEY` in `.env`; none have been run yet.

## 1. Methodology

### Datasets
* **FinIntel-QA** (`evaluations/datasets/*.jsonl`, generator in `evaluation/dataset.py`).
  Ground truth comes from XBRL facts, independent of the text pipeline being evaluated.
  Categories: metric lookup, calculation (margins, free cash flow), trend (YoY growth),
  comparison, profitability analysis, quarterly (10-Q, incl. derived Q4), narrative, risk-factor changes, conflicts/restatements,
  and unanswerable (company not in corpus, future year, forecast, out of domain, metric not
  disclosed). Provenance (concepts, accession numbers) is stored per item.
* **FinanceBench** open-source sample (150 questions; Hugging Face card: CC BY-NC 4.0),
  downloaded by `scripts/download_financebench.py` and filtered to companies in the corpus.
  It needs FinanceBench's fiscal years ingested (mostly FY2015–FY2023). Not run yet.

### Configurations (same questions for all)
| ID | System | Reader |
|---|---|---|
| A | Direct LLM, no retrieval | LLM only (skipped in deterministic mode) |
| B | Dense retrieval (bge-small or hashing) | Extractive reader / LLM |
| C | BM25 | Extractive reader / LLM |
| D | Hybrid BM25 + dense, RRF | Extractive reader / LLM |
| E | D + reranking | Extractive reader / LLM |
| F | LangGraph agent with structured tools | Deterministic composer / LLM |

The deterministic **extractive reader** reads linearized tables, then prose. It has *no
calculator*, so B–E answer a derived metric only if the filing states it. That makes the
B–E vs F comparison mostly about structured tools, the calculator, and decomposition.

### Metrics
* **Answer accuracy:** all expected values present within tolerance (0.5% relative for
  amounts; 0.06 percentage points for ratios). Narrative questions count as correct when
  the answer cites a relevant chunk (a proxy). Risk-change questions require the diff tool
  to run and report items; conflict questions require the restated concept; unanswerable
  questions require abstention.
* **Retrieval:** Recall@5/10, Hit@k, MRR, nDCG@10 against rule-based labels. A numeric item
  is relevant if a chunk from a FY t…t+2 filing of the company contains the value's surface
  form (grade 2 if it also contains the statement label). Narrative items use target section
  plus keyword.
* **Citations:** completeness = substantive claims with ≥1 citation; correctness = cited
  facts, calculations, and quotes that re-verify; unsupported-claim rate = claims whose
  numbers or quotes are not backed by their citations.
* **Abstention:** appropriate (abstained / unanswerable) and false (abstained / answerable).
* **Tool selection:** expected tools ⊆ tools that ran successfully (agent only).
* **Latency** P50/P95, **context tokens** (estimated tokens of evidence an LLM would read),
  **LLM tokens and cost** (0 in deterministic mode), **cost per successful query**.
* **95% CIs:** percentile bootstrap over questions (1,000 resamples); ablation deltas use a
  paired bootstrap on the same questions.

### Verifier benchmark
Known errors are injected into the agent's verified claims: numeric change (×0.5–×1.5),
citation swapped to another fact, fabricated citation id, and one word altered inside quoted
filing text. Unmodified claims are the false-positive control.

## 2. Results: synthetic corpus, deterministic mode (`results/fixtures_smoke/`)

Hashing embeddings and a lexical reranker (no model downloads); 41 questions.

| Config | Accuracy [95% CI] | Numeric acc. | Abstain (unans.) | False abstain | Unsupported | P50 ms | Context tokens |
|---|---|---|---|---|---|---|---|
| B dense RAG | 0.512 [0.366, 0.658] | 0.464 | 1.000 | 0.486 | 0.000 | 2.8 | 1302 |
| C BM25 RAG | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 0.000 | 3.0 | 1455 |
| D hybrid RAG | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 0.000 | 2.9 | 1421 |
| E hybrid + rerank RAG | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 0.000 | 4.3 | 1554 |
| **F agent** | **1.000 [1.000, 1.000]** | 1.000 | 1.000 | 0.000 | 0.000 | 6.1 | 470 |

Ablations (paired bootstrap vs. F):

| Ablation | Accuracy | Δ [95% CI] | Reading |
|---|---|---|---|
| no SQL/XBRL tools | 0.854 | −0.146 [−0.268, −0.049] | numbers read from tables mostly work on clean synthetic HTML; conflict detection and quarterly Q4 are lost |
| no calculator | 0.707 | −0.293 [−0.439, −0.146] | derived metrics answered only when stated in text |
| no verification | 1.000 | 0.000 | the deterministic composer produces no unsupported claims, so the effect needs an LLM composer (see §4) |
| dense-only / no rerank | 1.000 | 0.000 | structured tools make the agent insensitive to retrieval mode on this corpus |
| E (RAG) vs F | 0.537 | −0.463 [−0.610, −0.317] | decomposition + structured tools + calculator (and no quarter-column reading in the extractive reader) |

Retrieval (k = 10, n = 31 labelled questions):

| Mode | Recall@5 [95% CI] | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|
| dense (hashing) | 0.533 [0.422, 0.644] | 0.760 | 0.663 | 0.614 |
| BM25 | 0.775 [0.668, 0.877] | 0.882 | 0.851 | 0.796 |
| hybrid RRF | 0.685 [0.562, 0.798] | 0.823 | 0.802 | 0.724 |
| hybrid + lexical rerank | **0.863 [0.795, 0.931]** | 0.914 | 0.906 | 0.845 |
| … without inferred filters | 0.528 [0.452, 0.612] | 0.793 | 0.890 | 0.708 |
| … without query rewriting | 0.766 [0.683, 0.852] | 0.882 | 0.895 | 0.794 |

Verifier benchmark: numeric change 45/45 flagged, wrong citation 10/10, fabricated citation
56/56, altered quote 11/11; **false positives 0/56**. Limitation: labels added by tools around
a quote (e.g. "New risk factor:") are produced by the diff tool and are not re-verified.

## 3. Results: synthetic corpus, local CPU models (`results/fixtures_local_models/`)

`BAAI/bge-small-en-v1.5` embeddings and the `Xenova/ms-marco-MiniLM-L-6-v2` cross-encoder.

| Mode | Recall@5 [95% CI] | Recall@10 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|
| dense (bge-small) | **0.898 [0.833, 0.952]** | 0.914 | 0.912 | 0.877 | 17.4 |
| BM25 | 0.775 [0.668, 0.877] | 0.882 | 0.851 | 0.796 | 2.5 |
| hybrid RRF | 0.837 [0.769, 0.909] | 0.914 | 0.908 | 0.850 | 20.1 |
| hybrid + cross-encoder | 0.855 [0.789, 0.923] | 0.914 | 0.916 | 0.855 | 844.5 |
| … without inferred filters | 0.726 [0.646, 0.809] | 0.941 | 0.916 | 0.808 | 1810.1 |

Answer accuracy matches §2 (B–E 0.537, F 1.000). The E configuration's P50 latency rises to
780 ms because of the cross-encoder.

**Observations (synthetic data only):**
1. With a real embedding model, dense retrieval beats BM25 on Recall@5 (0.898 vs 0.775). The
   synthetic text is templated, so this ordering needs confirming on real filings.
2. Cross-encoder reranking did not improve over RRF here (CIs overlap) and adds about
   0.8–1.3 s per query on CPU. Whether it pays for itself is the key open question for real data.
3. Removing inferred metadata filters lowers Recall@5 in both runs (0.863 → 0.528 with
   hashing; 0.855 → 0.726 with bge-small): filtering matters even on 3 companies.
4. The retrieval benchmark found a real bug: filtering to exactly FY t missed FY-t values
   restated in the FY t+1 10-K. Inferred year filters now include t+1 for metric questions.

## 4. Real-filing corpus and data-quality findings

Ingested 2026-12-15 with `python -m finintel ingest` (SEC User-Agent with the owner's contact,
≤5 req/s): 8 companies, 40 filings (24 10-K: latest three fiscal years per company; 16 10-Q:
latest two per company), 662 sections, 8,905 chunks, 32,229 XBRL fact observations. No filing
failed to parse.

Spot checks against published figures (all exact): NVIDIA FY2024 revenue $60.922B and gross
margin 72.72%; Apple FY2023 revenue $383.285B and FCF $110.543B − $10.959B = $99.584B; Microsoft
FY2024 revenue $245.122B.

| Finding | Where | Fix / handling |
|---|---|---|
| Words split across inline `<span>`s ("PR"+"OPERTIES") | Microsoft | browser-like text extraction (inline joins, blocks separate) |
| "PART II" / "Item 7" printed at the top of every page became fake headings; MD&A ended up in Item 6 "[Reserved]" (7.4k tokens) | Microsoft | running headers removed; titled headings preferred → MD&A 9.5k, Risk Factors 12.4k tokens |
| Non-standard layout without "Item N." headings | Intel | short title variants ("Management's Discussion and Analysis", "Financial Statements and Supplemental Details") |
| Financial statements placed under Item 15, cross-referenced from Item 8 | NVIDIA, Qualcomm | correct per filing; numbers come from XBRL anyway |
| Filer's XBRL `fy` tag off by one for FY2011–FY2014 (49 facts) | NVIDIA | fiscal year derived from period end; tag only used as a sanity check |
| Periods reported with different values across filings (restatements, split-adjusted per-share data) | all: AAPL 89, MSFT 97, NVDA 157, AMD 81, INTC 57, QCOM 118, AVGO 18, TXN 82 | every observation kept; `latest` / `original` / `as_of` policies |
| Prompt-injection scanner false positives: "Securities Act as …", "report the value … as other assets" (11 of 8,905 chunks) | AMD, NVIDIA | rules tightened (role word required after "act as"; a figure required after "report … as"); `finintel rescan-security` |
| "Semiconductor companies" resolved by SEC SIC code 3674 → AMD, AVGO, INTC, NVDA, TXN | Qualcomm is filed under a different SIC | documented behaviour |

## 5. What is not yet measured (and how to measure it)

| Gap | Command |
|---|---|
| Real SEC filings (8 companies, ~24 10-Ks) | `make ingest-demo && make dataset && make evaluate` |
| Direct-LLM baseline (A), LLM reader (E), LLM planner/composer (F), verification ablation | add `ANTHROPIC_API_KEY` to `.env`; `python -m finintel real-run` runs `A_direct_llm, E_rag_hybrid_rerank, F_agent, F-no_verification` on a budget-sized stratified sample (persistent $10 cap) |
| Verification ablation with an LLM composer (unsupported-claim rate with vs without verification) | same as above; compare `F_agent` vs `F-no_verification` |
| FinanceBench | `make financebench`, ingest its fiscal years, `python -m finintel evaluate --financebench evaluations/external/financebench_open_source.jsonl` |

## 6. Limitations

* Relevance labels are rule-based (value strings, sections, keywords), not human judgements.
  They can miss relevant chunks that phrase a value differently ("$60.9 billion").
* Narrative correctness is a proxy (a relevant chunk is cited), not a judgement of answer quality.
* The synthetic corpus is clean and generated by this project. The agent's perfect score
  there shows the pipeline works end to end, not that it generalizes.
* Small n gives wide CIs (e.g., n=3 per category for several categories).
* Latency was measured on one Windows laptop CPU (AMD Family 25), single process.
