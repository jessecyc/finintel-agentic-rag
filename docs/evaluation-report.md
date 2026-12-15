# Evaluation report

> **Read this first.** The headline numbers come from **held-out questions on real SEC filings**
> (8 companies, 40 filings). Bugs were fixed on a separate development set, and no system was run on the
> held-out questions until the code was committed. Reading the answers afterwards exposed an error in
> one scoring rule, so every system was rescored with the corrected rule. Both scorings are shown. The
> correction *lowered* the rule-based agent from 0.979 to 0.894 and raised the agent with Claude from
> 31/36 to 33/36. Samples are small, and section 7 lists what these numbers do not show.

## 1. Headline results (held-out, real filings)

### With Claude Opus 5.5 (36 questions, stratified sample, effort medium)

| System | Accuracy [95% CI] | As first scored | All figures right | … also stated in the prose | P50 latency | Cost per correct answer |
|---|---|---|---|---|---|---|
| A. Claude alone (no retrieval) | **18/36** = 0.500 [0.361, 0.667] | 18/36 | 17/22 | 16/22 | 4.7 s | $0.031 |
| D. Claude + hybrid RAG | **23/36** = 0.639 [0.500, 0.806] | 23/36 | 17/22 | 17/22 | 4.8 s | $0.059 |
| **F. Agent + Claude** | **33/36** = 0.917 [0.833, 1.000] | 31/36 | 22/22 | 22/22 | 11.7 s | $0.051 |

Paired differences on the same questions (95% bootstrap CI):

| | Accuracy | All figures right (n=22) | Accuracy without narrative, risk-change and restatement questions (n=25) |
|---|---|---|---|
| F − D | +0.278 [+0.111, +0.444] | +0.227 [+0.045, +0.409] | +0.080 [-0.080, +0.240] |
| F − A | +0.417 [+0.250, +0.583] | +0.227 [+0.091, +0.409] | +0.160 [+0.000, +0.320] |

How to read this:

* **Supported:** the agent gets exact figures right more often than Claude alone or Claude with
  single-shot RAG (22/22 vs 17/22 and 17/22).
* **Much of the overall gap comes from two categories.** On risk-factor changes and restatements the
  agent scores 3/3 and 4/4; A and D score 0 on both. The
  expected answers there are computed by the same diff and restatement code the agent calls, so these
  categories show that it uses the right tool and reports the result, not that an independent judge agrees.
* **On the remaining financial and unanswerable questions** the agent leads D by only
  22/25 to 20/25, and the interval includes zero.
* **Claude alone is a strong baseline for older periods.** It answers 17/22 numeric questions
  correctly from memory, without sources. On the recent quarters it scores 0/3,
  abstaining each time.

Accuracy by category (corrected scoring):

| System | metric_lookup | calculation | trend | comparison | profitability | quarterly | narrative | risk_change | conflict | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 3/4 | 4/4 | 3/3 | 4/4 | 3/4 | 0/3 | 0/4 | 0/3 | 0/4 | 1/3 |
| D | 4/4 | 4/4 | 3/3 | 3/4 | 1/4 | 2/3 | 3/4 | 0/3 | 0/4 | 3/3 |
| F | 4/4 | 4/4 | 3/3 | 4/4 | 2/4 | 3/3 | 4/4 | 3/3 | 4/4 | 2/3 |

A cannot score on `narrative`, which requires citing a relevant passage.

### Without an LLM (94 questions)

Rule-based planner, extractive reader and template composer. No API key is needed.

| System | Accuracy [95% CI] | As first scored | Numeric acc. | Context tokens | P50 |
|---|---|---|---|---|---|
| B. Dense RAG | 0.277 [0.181, 0.372] | 0.277 | 0.188 | 2496 | 19 ms |
| C. BM25 RAG | 0.213 [0.138, 0.298] | 0.213 | 0.125 | 2532 | 9 ms |
| D. Hybrid RAG | 0.245 [0.160, 0.340] | 0.245 | 0.156 | 2507 | 25 ms |
| E. Hybrid + cross-encoder RAG | 0.234 [0.149, 0.330] | 0.234 | 0.125 | 2558 | 2.0 s |
| **F. Agent** | 0.894 [0.830, 0.957] | 0.979 | 0.984 | 1217 | 22 ms |

**B–E are weak baselines here by construction.** Their rule-based reader has no calculator, so it
answers a margin or growth question only if the filing prints the figure precisely enough. Use the
Claude table for a fair comparison of RAG and agent.

By category, F scores metric_lookup 12/12, calculation 12/12, trend 7/8, comparison 12/12, profitability 0/8, quarterly 12/12, narrative 8/8, risk_change 8/8, conflict 8/8, unanswerable 5/6.

### Ablations (no LLM, paired bootstrap against the full agent)

| Removed | Accuracy | Δ [95% CI] | Reading |
|---|---|---|---|
| SQL/XBRL tools | 0.383 | -0.511 [-0.606, -0.415] | figures must then be read from retrieved tables; restatements and most quarterly questions are lost |
| calculator | 0.564 | -0.330 [-0.436, -0.245] | margins and growth only when the filing states them |
| citation verification | 0.894 | +0.000 [+0.000, +0.000] | the template composer makes no unsupported claims |
| hybrid → dense retrieval | 0.894 | +0.000 [+0.000, +0.000] | structured tools carry the numeric questions |
| reranking *added* | 0.894 | +0.000 [+0.000, +0.000] | no change in accuracy; P50 rises from 22 ms to 1.7 s |

**Verification with Claude.** With recorded responses, both variants judged the same drafts. Accuracy was
identical (33/36). The verifier removed 6 sentences, and reading them showed that **all 6 were
correct** (each figure was found in the filings): five quoted table figures whose units are stated elsewhere in the filing, and one mentioned
"10-Qs". On this sample verification therefore had no measured benefit and a small cost. The causes are
fixed (section 3). The injected-error test below shows what it catches when a draft does contain errors.

### Retrieval (k = 10, n = 78 labelled questions, rule-based labels)

| Mode | Recall@5 [95% CI] | Recall@10 | Hit@5 | MRR [95% CI] | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|
| dense (bge-small) | 0.118 [0.089, 0.149] | 0.203 | 0.782 | 0.520 [0.437, 0.607] | 0.350 | 19 |
| BM25 | 0.085 [0.057, 0.122] | 0.133 | 0.628 | 0.380 [0.300, 0.464] | 0.232 | 14 |
| hybrid RRF (default) | 0.109 [0.081, 0.139] | 0.180 | 0.692 | 0.456 [0.377, 0.536] | 0.310 | 25 |
| hybrid + cross-encoder | 0.076 [0.057, 0.095] | 0.155 | 0.679 | 0.457 [0.380, 0.548] | 0.290 | 2122 |
| … without inferred filters | 0.064 [0.045, 0.082] | 0.148 | 0.590 | 0.373 [0.294, 0.459] | 0.247 | 2119 |
| … without query rewriting | 0.075 [0.055, 0.097] | 0.144 | 0.679 | 0.401 [0.333, 0.479] | 0.259 | 2017 |

* Recall is low in absolute terms because a figure such as total revenue appears in many passages, and
  all of them count as relevant. Hit@5 is closer to what a reader needs.
* The cross-encoder did not improve any of these metrics over plain hybrid retrieval beyond the width of
  the intervals, and it adds about two seconds on a laptop CPU. It is therefore off by default.
* Dense retrieval alone was at least as good as hybrid on this set. The intervals overlap, so hybrid
  stays the default for exact-term queries, but the data does not show that it is better.

### Verifier: detection of injected errors

| Injected error | Rule-based answers | Claude's answers |
|---|---|---|
| number changed (×0.5–×1.5) | 212/213 | 103/103 |
| citation swapped to another fact | 134/134 | 118/132 |
| citation id that does not exist | 319/319 | 239/239 |
| one word altered in a quote | 106/106 | — |
| **unmodified claims (false positives)** | 0/319 | 3/239 |

The false-positive row uses claims that had already passed verification, so it understates the problem
described above.

## 2. Methodology

### Corpus
8 companies (AAPL, AMD, AVGO, INTC, MSFT, NVDA, QCOM, TXN), 40 filings (24 10-K, 16 10-Q), 9,705
chunks and 32,229 XBRL observations, ingested 2026-12-14 at ≤5 requests/s.

### Question sets
Each set has 94 questions in ten categories, generated from templates and the XBRL facts in the database
(`evaluation/dataset.py`); see [evaluations/README.md](../evaluations/README.md).

* **dev** was used to find and fix bugs, so scores on it are optimistic.
* **holdout** uses other wording, earlier fiscal years, the previous quarter, other topics and other
  pairings. No question and no numeric target is shared with dev. It does share the companies, the
  filings and the categories, and the same author wrote both sets of templates.

Ground truth is XBRL. The agent reads the same facts table, so its numeric score measures whether it
understands the question, fetches the right fact and computes correctly, not whether XBRL is right. That
was checked separately: 53 of the 54 distinct input values behind the held-out questions are also printed
in a parsed filing (dev: 49 of 52), and the others are derived figures such as Q4.

### Configurations
| ID | System | Reader |
|---|---|---|
| A | Direct LLM, no retrieval | LLM only |
| B / C / D | dense / BM25 / hybrid (RRF) retrieval, 8 passages | extractive reader, or Claude |
| E | D + cross-encoder reranking | extractive reader, or Claude |
| F | LangGraph agent with structured tools | template composer, or Claude as planner and composer |

### Correctness rules (the same for every system)
* **Figures:** every expected value present, for the right company, year and period, within 0.5% (amounts)
  or 0.06 percentage points (ratios). "Also stated in the prose" additionally requires the figure in the
  written answer, so that an LLM cannot be credited for a tool result it misquotes.
* **Profitability:** figures right *and* the answer concludes the right direction of operating margin.
* **Restatements:** one claim gives both the original and the revised value of a real restatement.
* **Risk changes:** a claim describes a risk factor that was added or removed.
* **Narrative:** a relevant passage is cited (a proxy, not a judgement of quality).
* **Unanswerable:** the system abstains.

Confidence intervals are percentile bootstraps over questions (1,000 resamples); differences use a paired
bootstrap. Claude's responses are recorded, so configurations that send the same request share one response.
No Claude call failed in the held-out run.

## 3. What the held-out set exposed

| Finding | Effect | Status |
|---|---|---|
| **Scoring:** the profitability rule looked for this project's own wording and skipped answers that gave no conclusion | rejected two correct Claude conclusions, and gave full marks to 8 rule-based answers that never said whether margins improved | rule corrected, checked against a manual reading of the 12 Claude answers (12/12 agree), all systems rescored |
| "Did operating margin improve along with revenue growth?" was not recognized as a comparison with the prior year | 0/8 (no LLM) and 2/4 (Claude) on profitability | fixed |
| Revenue for fiscal 1998 was answered with the FY2025 figure | a wrong answer instead of an abstention, the most serious error found | fixed: years outside the data are reported as unavailable |
| "Change in Texas Instruments's revenue" was read as a plain lookup | one trend question missed | fixed |
| The verifier removed correct claims | 6 removed claims, all correct; 2 more of the same kind in the re-run below | fixed; a replay of the re-run removes none, and detection of injected errors is unchanged |

**After these fixes** (no longer held-out, shown only to confirm the repairs): the rule-based agent scores
1.000 [1.000, 1.000] on the same questions, and Claude answers 4/4 of the four profitability questions
correctly (before: 2/4). On the dev set it scores 0.989 [0.968, 1.000]. The remaining miss is open: asked how many
retail stores Apple operated, the agent quotes loosely related sentences instead of abstaining.

## 4. What the first real-data run exposed

The first run (`results/real_v1`, `results/real_v1_llm`) looked implausible: Claude alone and Claude with
RAG scored 0.000 on figures. Reading individual answers showed that bugs had distorted it, so it was not
used. It is kept unchanged for the record.

| | First run (dev questions) | Held-out, corrected scoring |
|---|---|---|
| Agent, no LLM | 0.979 | 0.894 |
| Agent without SQL tools, no LLM | 0.266 | 0.383 |
| Agent + Claude | 0.533 | 0.917 |
| Claude + RAG (reranked in the first run) | 0.200 | 0.639 |
| Claude alone | 0.100 | 0.500 |

The two columns use different questions, so the differences are not a like-for-like improvement.

Main causes, all fixed with regression tests:

1. **Parser.** Column headers were lost when the years shared a row with the unit label (Microsoft) or one
   header spanned several columns (Texas Instruments). Tables inside inline-XBRL wrappers were flattened to
   text. The fixes raised the number of table rows with two or more labelled figures from 7,819 to 15,943.
2. **Reader.** Quarterly and segment values were taken for the annual company total.
3. **LLM planner.** The prompt lacked the tools' argument names and the requested period, and a quarterly
   value could overwrite the annual one.
4. **Scoring.** Claude's "Total revenue" was compared literally with the key `revenue`.
5. **Restatements.** Rounding differences were reported as conflicts.

## 5. Data-quality findings on real filings

| Finding | Where | Handling |
|---|---|---|
| Words split across inline `<span>`s ("PR"+"OPERTIES") | Microsoft | browser-like text extraction |
| "PART II" / "Item 7" printed on every page became fake headings | Microsoft | running headers removed; titled headings preferred |
| No "Item N." headings | Intel | short title variants |
| Units stated once for the whole document | Texas Instruments | applied to dollar tables that state none |
| Filer's XBRL `fy` tag one year behind in 4 of 128 10-Ks (49 facts, FY2011–FY2014) | NVIDIA | fiscal year derived from the period end; the tag is only a cross-check |
| 699 periods reported with different values in different filings; 154 of them are share counts or per-share figures | all | every observation kept; `latest` / `original` / `as_of` policies; only changes ≥0.1% and ≥$1M count as restatements |
| Prompt-injection scanner flagged legal text ("Securities Act as …") | AMD, NVIDIA | rules tightened; 0 of 9,705 chunks flagged now |
| "Semiconductor companies" resolves to SIC 3674, which excludes Qualcomm (SIC 3663) | Qualcomm | documented behaviour |

Spot checks against the tables printed in the filings (all exact): NVIDIA FY2024 revenue $60,922M and gross
profit $44,301M (72.72%); Apple FY2023 net sales $383,285M, operating cash flow $110,543M and capital
expenditures $10,959M; Microsoft FY2024 revenue $245,122M.

## 6. Synthetic corpus (pipeline check only)

Three fictional companies, 43 questions, used by tests and CI. The corpus is clean and was
written by this project, so these scores say nothing about real filings.

| Run | E. Hybrid + rerank RAG | F. Agent | F without calculator | F without SQL tools |
|---|---|---|---|---|
| hashing embeddings, lexical reranker | 0.558 | 1.000 | 0.721 | 0.884 |
| bge-small, cross-encoder | 0.558 | 1.000 | 0.721 | 0.861 |

## 7. Limitations

* **Small samples.** The Claude comparison has 36 questions, 3–4 per category, limited by a $10 budget.
  One run per configuration; run-to-run variation of the model was not measured.
* **Template questions** by one author. Real analyst questions are more varied.
* **Shared code:** ground truth for risk changes and restatements comes from the functions the agent uses.
* **Restatement questions credit only revenue, net income and operating income.** Two baseline answers that
  named other real revisions (NVIDIA's split-adjusted EPS, a reclassified AMD cash-flow line) were scored wrong.
* **Relevance labels are rules**, not human judgements, and narrative correctness is a proxy.
* **Latency** was measured on one Windows laptop CPU, single process, SQLite. Claude latencies include the network.
* **Reranking with Claude was not re-tested** after the fixes; the conclusion above rests on retrieval
  metrics and the no-LLM agent.

## 8. Not measured

| Gap | How to measure it |
|---|---|
| FinanceBench | `make financebench`, ingest its fiscal years (mostly FY2015–FY2023), `python -m finintel evaluate --financebench evaluations/external/financebench_open_source.jsonl` |
| Answer quality of narrative responses | human labels, or an LLM judge calibrated against them |
| Other models or effort levels | `FININTEL_LLM_MODEL`, `FININTEL_LLM_EFFORT`, `evaluate --configs ...` |

Total Claude spend for all runs, including the discarded first one: $9.24.

## 9. Result directories

| Directory | Content |
|---|---|
| `real_holdout`, `real_holdout_llm` | held-out runs as first scored (code `2a5ae19`) |
| `real_holdout_rescored`, `real_holdout_llm_rescored` | the same systems and recorded Claude answers with the corrected rule. **Source of the headline numbers** |
| `real_holdout_postfix`, `real_holdout_postfix_llm_profitability` | after fixing what the held-out set exposed (not held-out) |
| `real_dev` | development questions, final code |
| `real_v1`, `real_v1_llm`, `real_v1_llm_pilot` | first run, distorted by the bugs in section 4 |
| `fixtures_smoke`, `fixtures_local_models` | synthetic corpus |
| `benchmarks/real_final` | latency and throughput |
