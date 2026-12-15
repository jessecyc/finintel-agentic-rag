# Evaluation results — real_holdout_rescored

_Generated 2026-12-15T05:42:19+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa_holdout.jsonl` (94 questions, sha256 102f16a74fbb). LLM: none (deterministic mode). Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder. Code: 79279d3._

> Same system and questions as real_holdout, rescored with the corrected profitability rule.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | | |
| B_rag_dense | 0.277 [0.181, 0.372] | 0.188 | 0.188 | 1.000 | 0.545 | 1.000 | 1.000 | 0.015 | — | 18.7 | 22.3 | 2496 | 0.000 |
| C_rag_bm25 | 0.213 [0.138, 0.298] | 0.125 | 0.125 | 1.000 | 0.602 | 1.000 | 1.000 | 0.017 | — | 8.7 | 12.8 | 2532 | 0.000 |
| D_rag_hybrid | 0.245 [0.160, 0.340] | 0.156 | 0.156 | 1.000 | 0.557 | 1.000 | 1.000 | 0.031 | — | 24.8 | 29.7 | 2507 | 0.000 |
| E_rag_hybrid_rerank | 0.234 [0.149, 0.330] | 0.125 | 0.125 | 1.000 | 0.568 | 1.000 | 1.000 | 0.032 | — | 2024.0 | 2163.3 | 2558 | 0.000 |
| F_agent | 0.894 [0.830, 0.957] | 0.984 | 0.984 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 0.989 | 22.5 | 195.4 | 1217 | 0.000 |
| F-no_sql_tools | 0.383 [0.287, 0.489] | 0.281 | 0.281 | 0.833 | 0.193 | 1.000 | 1.000 | 0.000 | 0.182 | 62.7 | 195.2 | 4266 | 0.000 |
| F-no_calculator | 0.564 [0.457, 0.660] | 0.375 | 0.375 | 0.833 | 0.193 | 1.000 | 1.000 | 0.007 | 0.523 | 41.9 | 194.2 | 2423 | 0.000 |
| F-no_verification | 0.894 [0.830, 0.957] | 0.984 | 0.984 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 0.989 | 21.7 | 193.1 | 1217 | 0.000 |
| F-dense_retrieval | 0.894 [0.830, 0.957] | 0.984 | 0.984 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 0.989 | 18.0 | 208.5 | 1207 | 0.000 |
| F-with_rerank | 0.894 [0.830, 0.957] | 0.984 | 0.984 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 0.989 | 1721.5 | 2689.1 | 1235 | 0.000 |
| F-no_sql_with_rerank | 0.425 [0.330, 0.521] | 0.344 | 0.344 | 0.833 | 0.159 | 1.000 | 1.000 | 0.000 | 0.182 | 4038.6 | 10827.9 | 4222 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.33 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| C_rag_bm25 | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 0.75 (n=8) | 0.00 (n=8) | 0.08 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| D_rag_hybrid | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 0.88 (n=8) | 0.00 (n=8) | 0.25 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| E_rag_hybrid_rerank | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.08 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.88 (n=8) | 0.83 (n=6) |
| F-no_calculator | 0.17 (n=12) | 0.33 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.83 (n=6) |
| F-no_sql_tools | 0.33 (n=12) | 0.08 (n=12) | 0.00 (n=8) | 0.58 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.00 (n=12) | 1.00 (n=8) | 0.38 (n=8) | 0.83 (n=6) |
| F-no_sql_with_rerank | 0.25 (n=12) | 0.25 (n=12) | 0.00 (n=8) | 0.67 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.08 (n=12) | 1.00 (n=8) | 0.50 (n=8) | 0.83 (n=6) |
| F-no_verification | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.88 (n=8) | 0.83 (n=6) |
| F-with_rerank | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.88 (n=8) | 0.83 (n=6) |
| F_agent | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.88 (n=8) | 0.83 (n=6) |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.383 | 0.894 | -0.511 [-0.606, -0.415] | 0.000 |
| F-no_calculator | 0.564 | 0.894 | -0.330 [-0.436, -0.245] | 0.007 |
| F-no_verification | 0.894 | 0.894 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 0.894 | 0.894 | +0.000 [+0.000, +0.000] | 0.000 |
| F-with_rerank | 0.894 | 0.894 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_sql_with_rerank | 0.425 | 0.894 | -0.468 [-0.564, -0.372] | 0.000 |
| E_rag_hybrid_rerank | 0.234 | 0.894 | -0.660 [-0.755, -0.543] | 0.032 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| altered_quote | 106 | 106 | 1.000 |
| control | 319 | 0 | 0.000 |
| fabricated_citation | 319 | 319 | 1.000 |
| numeric_change | 213 | 212 | 0.995 |
| wrong_citation | 134 | 134 | 1.000 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/ablations.png](plots/ablations.png)
