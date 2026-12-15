# Evaluation results — real_holdout

_Generated 2026-12-15T05:06:44+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa_holdout.jsonl` (94 questions, sha256 102f16a74fbb). LLM: none (deterministic mode). Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder. Code: 2a5ae19._

> Real SEC filings; holdout questions; deterministic mode (no LLM); local CPU models.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | | |
| B_rag_dense | 0.277 [0.181, 0.372] | 0.188 | 0.188 | 1.000 | 0.545 | 1.000 | 1.000 | 0.015 | — | 18.4 | 30.6 | 2496 | 0.000 |
| C_rag_bm25 | 0.213 [0.138, 0.298] | 0.125 | 0.125 | 1.000 | 0.602 | 1.000 | 1.000 | 0.017 | — | 9.0 | 12.4 | 2532 | 0.000 |
| D_rag_hybrid | 0.245 [0.160, 0.340] | 0.156 | 0.156 | 1.000 | 0.557 | 1.000 | 1.000 | 0.031 | — | 24.7 | 29.4 | 2507 | 0.000 |
| E_rag_hybrid_rerank | 0.234 [0.149, 0.330] | 0.125 | 0.125 | 1.000 | 0.568 | 1.000 | 1.000 | 0.032 | — | 2136.8 | 2887.5 | 2558 | 0.000 |
| F_agent | 0.979 [0.947, 1.000] | 0.984 | 0.984 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 0.989 | 24.1 | 200.8 | 1217 | 0.000 |
| F-no_sql_tools | 0.415 [0.319, 0.511] | 0.281 | 0.281 | 0.833 | 0.193 | 1.000 | 1.000 | 0.000 | 0.182 | 62.4 | 190.0 | 4266 | 0.000 |
| F-no_calculator | 0.564 [0.457, 0.660] | 0.375 | 0.375 | 0.833 | 0.193 | 1.000 | 1.000 | 0.007 | 0.523 | 48.9 | 352.1 | 2423 | 0.000 |
| F-no_verification | 0.979 [0.947, 1.000] | 0.984 | 0.984 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 0.989 | 42.2 | 259.6 | 1217 | 0.000 |
| F-dense_retrieval | 0.979 [0.947, 1.000] | 0.984 | 0.984 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 0.989 | 22.1 | 276.1 | 1207 | 0.000 |
| F-with_rerank | 0.979 [0.947, 1.000] | 0.984 | 0.984 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 0.989 | 2005.6 | 3475.8 | 1235 | 0.000 |
| F-no_sql_with_rerank | 0.457 [0.362, 0.564] | 0.344 | 0.344 | 0.833 | 0.159 | 1.000 | 1.000 | 0.000 | 0.182 | 4591.2 | 10562.4 | 4222 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.33 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| C_rag_bm25 | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 0.75 (n=8) | 0.00 (n=8) | 0.08 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| D_rag_hybrid | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 0.88 (n=8) | 0.00 (n=8) | 0.25 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| E_rag_hybrid_rerank | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.08 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.88 (n=8) | 0.83 (n=6) |
| F-no_calculator | 0.17 (n=12) | 0.33 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.83 (n=6) |
| F-no_sql_tools | 0.33 (n=12) | 0.08 (n=12) | 0.00 (n=8) | 0.58 (n=12) | 1.00 (n=8) | 0.38 (n=8) | 0.00 (n=12) | 1.00 (n=8) | 0.38 (n=8) | 0.83 (n=6) |
| F-no_sql_with_rerank | 0.25 (n=12) | 0.25 (n=12) | 0.00 (n=8) | 0.67 (n=12) | 1.00 (n=8) | 0.38 (n=8) | 0.08 (n=12) | 1.00 (n=8) | 0.50 (n=8) | 0.83 (n=6) |
| F-no_verification | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.88 (n=8) | 0.83 (n=6) |
| F-with_rerank | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.88 (n=8) | 0.83 (n=6) |
| F_agent | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.88 (n=8) | 0.83 (n=6) |

## Retrieval (k = 10, rule-based relevance labels)

| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|---|
| dense | 78 | 0.118 [0.089, 0.149] | 0.203 | 0.782 | 0.520 [0.437, 0.607] | 0.350 | 19.3 |
| bm25 | 78 | 0.085 [0.057, 0.122] | 0.133 | 0.628 | 0.380 [0.300, 0.464] | 0.232 | 13.8 |
| hybrid_rrf | 78 | 0.109 [0.081, 0.139] | 0.180 | 0.692 | 0.456 [0.377, 0.536] | 0.310 | 24.9 |
| hybrid_rrf_rerank | 78 | 0.076 [0.057, 0.095] | 0.155 | 0.679 | 0.457 [0.380, 0.548] | 0.290 | 2121.6 |
| hybrid_rrf_rerank_no_filters | 78 | 0.064 [0.045, 0.082] | 0.148 | 0.590 | 0.373 [0.294, 0.459] | 0.247 | 2119.4 |
| hybrid_rrf_rerank_no_rewrite | 78 | 0.075 [0.055, 0.097] | 0.144 | 0.679 | 0.401 [0.333, 0.479] | 0.259 | 2017.3 |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.415 | 0.979 | -0.564 [-0.660, -0.468] | 0.000 |
| F-no_calculator | 0.564 | 0.979 | -0.415 [-0.521, -0.330] | 0.007 |
| F-no_verification | 0.979 | 0.979 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 0.979 | 0.979 | +0.000 [+0.000, +0.000] | 0.000 |
| F-with_rerank | 0.979 | 0.979 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_sql_with_rerank | 0.457 | 0.979 | -0.521 [-0.617, -0.415] | 0.000 |
| E_rag_hybrid_rerank | 0.234 | 0.979 | -0.745 [-0.830, -0.638] | 0.032 |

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
![plots/retrieval_by_mode.png](plots/retrieval_by_mode.png)
![plots/ablations.png](plots/ablations.png)
