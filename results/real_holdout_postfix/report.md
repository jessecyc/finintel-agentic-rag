# Evaluation results — real_holdout_postfix

_Generated 2026-12-15T06:24:20+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa_holdout.jsonl` (94 questions, sha256 102f16a74fbb). LLM: none (deterministic mode). Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder. Code: f5a808c._

> After fixing the bugs the held-out questions exposed. These questions are therefore no longer held out: use results/real_holdout_rescored for the unbiased estimate.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | | |
| B_rag_dense | 0.277 [0.181, 0.372] | 0.188 | 0.188 | 1.000 | 0.557 | 1.000 | 1.000 | 0.016 | — | 18.2 | 21.6 | 2496 | 0.000 |
| C_rag_bm25 | 0.223 [0.149, 0.308] | 0.141 | 0.141 | 1.000 | 0.614 | 1.000 | 1.000 | 0.017 | — | 8.6 | 11.0 | 2530 | 0.000 |
| D_rag_hybrid | 0.245 [0.160, 0.340] | 0.156 | 0.156 | 1.000 | 0.568 | 1.000 | 1.000 | 0.031 | — | 23.4 | 28.8 | 2517 | 0.000 |
| E_rag_hybrid_rerank | 0.245 [0.160, 0.340] | 0.141 | 0.141 | 1.000 | 0.580 | 1.000 | 1.000 | 0.032 | — | 1992.7 | 2128.6 | 2553 | 0.000 |
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 22.2 | 194.7 | 1243 | 0.000 |
| F-no_sql_tools | 0.436 [0.340, 0.532] | 0.297 | 0.297 | 1.000 | 0.182 | 1.000 | 1.000 | 0.000 | 0.182 | 61.3 | 191.9 | 4284 | 0.000 |
| F-no_calculator | 0.575 [0.468, 0.670] | 0.375 | 0.375 | 1.000 | 0.193 | 1.000 | 1.000 | 0.007 | 0.523 | 40.6 | 193.9 | 2587 | 0.000 |
| F-no_verification | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 21.4 | 194.3 | 1243 | 0.000 |
| F-dense_retrieval | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 17.8 | 191.6 | 1231 | 0.000 |
| F-with_rerank | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1704.9 | 2877.8 | 1264 | 0.000 |
| F-no_sql_with_rerank | 0.457 [0.362, 0.564] | 0.344 | 0.344 | 1.000 | 0.159 | 1.000 | 1.000 | 0.000 | 0.182 | 4136.3 | 10420.3 | 4283 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.33 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| C_rag_bm25 | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 0.75 (n=8) | 0.00 (n=8) | 0.17 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| D_rag_hybrid | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 0.88 (n=8) | 0.00 (n=8) | 0.25 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| E_rag_hybrid_rerank | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.17 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |
| F-no_calculator | 0.17 (n=12) | 0.33 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| F-no_sql_tools | 0.33 (n=12) | 0.08 (n=12) | 0.00 (n=8) | 0.58 (n=12) | 1.00 (n=8) | 0.38 (n=8) | 0.00 (n=12) | 1.00 (n=8) | 0.50 (n=8) | 1.00 (n=6) |
| F-no_sql_with_rerank | 0.25 (n=12) | 0.25 (n=12) | 0.00 (n=8) | 0.67 (n=12) | 1.00 (n=8) | 0.25 (n=8) | 0.08 (n=12) | 1.00 (n=8) | 0.50 (n=8) | 1.00 (n=6) |
| F-no_verification | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |
| F-with_rerank | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |
| F_agent | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |

## Retrieval (k = 10, rule-based relevance labels)

| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|---|
| dense | 78 | 0.118 [0.089, 0.149] | 0.203 | 0.782 | 0.522 [0.438, 0.608] | 0.351 | 17.5 |
| bm25 | 78 | 0.085 [0.057, 0.122] | 0.134 | 0.628 | 0.380 [0.300, 0.464] | 0.233 | 12.5 |
| hybrid_rrf | 78 | 0.110 [0.082, 0.139] | 0.180 | 0.692 | 0.464 [0.385, 0.546] | 0.311 | 22.4 |
| hybrid_rrf_rerank | 78 | 0.077 [0.060, 0.097] | 0.150 | 0.692 | 0.458 [0.382, 0.552] | 0.290 | 2001.6 |
| hybrid_rrf_rerank_no_filters | 78 | 0.064 [0.046, 0.083] | 0.148 | 0.590 | 0.378 [0.299, 0.463] | 0.249 | 2001.4 |
| hybrid_rrf_rerank_no_rewrite | 78 | 0.075 [0.055, 0.097] | 0.143 | 0.679 | 0.406 [0.335, 0.485] | 0.258 | 1899.6 |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.436 | 1.000 | -0.564 [-0.660, -0.468] | 0.000 |
| F-no_calculator | 0.575 | 1.000 | -0.425 [-0.532, -0.330] | 0.007 |
| F-no_verification | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-with_rerank | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_sql_with_rerank | 0.457 | 1.000 | -0.543 [-0.638, -0.436] | 0.000 |
| E_rag_hybrid_rerank | 0.245 | 1.000 | -0.755 [-0.840, -0.660] | 0.032 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| altered_quote | 106 | 106 | 1.000 |
| control | 335 | 0 | 0.000 |
| fabricated_citation | 335 | 335 | 1.000 |
| numeric_change | 229 | 228 | 0.996 |
| wrong_citation | 135 | 134 | 0.993 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/retrieval_by_mode.png](plots/retrieval_by_mode.png)
![plots/ablations.png](plots/ablations.png)
