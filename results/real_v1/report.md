# Evaluation results — real_v1

_Generated 2026-12-15T02:57:45+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa.jsonl` (94 questions, sha256 9fcc7be4dc6a). LLM: none (deterministic mode). Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder._

> Real SEC filings; deterministic mode (no LLM); local CPU models.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | |
| B_rag_dense | 0.181 [0.106, 0.255] | 0.047 | 1.000 | 0.455 | 1.000 | 1.000 | 0.080 | — | 16.6 | 21.5 | 2616 | 0.000 |
| C_rag_bm25 | 0.160 [0.085, 0.234] | 0.031 | 0.833 | 0.500 | 1.000 | 1.000 | 0.054 | — | 8.8 | 10.2 | 2601 | 0.000 |
| D_rag_hybrid | 0.170 [0.096, 0.245] | 0.047 | 0.833 | 0.466 | 1.000 | 1.000 | 0.064 | — | 19.4 | 24.3 | 2574 | 0.000 |
| E_rag_hybrid_rerank | 0.181 [0.106, 0.266] | 0.047 | 1.000 | 0.466 | 1.000 | 1.000 | 0.065 | — | 2091.7 | 2461.8 | 2548 | 0.000 |
| F_agent | 0.979 [0.947, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1717.5 | 3232.0 | 1267 | 0.000 |
| F-no_sql_tools | 0.266 [0.181, 0.362] | 0.047 | 1.000 | 0.125 | 1.000 | 1.000 | 0.000 | 0.182 | 4362.1 | 10144.4 | 3962 | 0.000 |
| F-no_calculator | 0.575 [0.479, 0.670] | 0.406 | 1.000 | 0.193 | 1.000 | 1.000 | 0.028 | 0.557 | 2101.9 | 7759.6 | 2434 | 0.000 |
| F-no_verification | 0.979 [0.947, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1686.3 | 3165.0 | 1267 | 0.000 |
| F-dense_retrieval | 0.979 [0.947, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 15.6 | 205.0 | 1205 | 0.000 |
| F-no_rerank | 0.979 [0.947, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 18.8 | 181.3 | 1214 | 0.000 |
| F-no_sql_no_rerank | 0.287 [0.192, 0.383] | 0.078 | 1.000 | 0.182 | 1.000 | 1.000 | 0.000 | 0.182 | 49.8 | 180.5 | 4106 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.08 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.17 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.00 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| C_rag_bm25 | 0.08 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.08 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.00 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 0.83 (n=6) |
| D_rag_hybrid | 0.08 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.17 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.00 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 0.83 (n=6) |
| E_rag_hybrid_rerank | 0.08 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.17 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.00 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=12) | 1.00 (n=12) | 0.75 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |
| F-no_calculator | 0.08 (n=12) | 0.58 (n=12) | 0.75 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| F-no_rerank | 1.00 (n=12) | 1.00 (n=12) | 0.75 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |
| F-no_sql_no_rerank | 0.17 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.08 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.00 (n=12) | 1.00 (n=8) | 0.25 (n=8) | 1.00 (n=6) |
| F-no_sql_tools | 0.08 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.17 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| F-no_verification | 1.00 (n=12) | 1.00 (n=12) | 0.75 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |
| F_agent | 1.00 (n=12) | 1.00 (n=12) | 0.75 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |

## Retrieval (k = 10, rule-based relevance labels)

| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|---|
| dense | 78 | 0.127 [0.090, 0.169] | 0.205 | 0.641 | 0.475 [0.383, 0.558] | 0.302 | 15.5 |
| bm25 | 78 | 0.082 [0.055, 0.114] | 0.139 | 0.500 | 0.383 [0.291, 0.477] | 0.228 | 11.0 |
| hybrid_rrf | 78 | 0.106 [0.076, 0.141] | 0.225 | 0.615 | 0.369 [0.294, 0.450] | 0.265 | 19.2 |
| hybrid_rrf_rerank | 78 | 0.080 [0.051, 0.117] | 0.171 | 0.513 | 0.328 [0.247, 0.402] | 0.227 | 2013.7 |
| hybrid_rrf_rerank_no_filters | 78 | 0.063 [0.041, 0.086] | 0.121 | 0.474 | 0.255 [0.190, 0.323] | 0.175 | 2037.8 |
| hybrid_rrf_rerank_no_rewrite | 78 | 0.080 [0.052, 0.109] | 0.159 | 0.513 | 0.331 [0.253, 0.409] | 0.217 | 1959.7 |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.266 | 0.979 | -0.713 [-0.798, -0.617] | 0.000 |
| F-no_calculator | 0.575 | 0.979 | -0.404 [-0.500, -0.308] | 0.028 |
| F-no_verification | 0.979 | 0.979 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 0.979 | 0.979 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_rerank | 0.979 | 0.979 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_sql_no_rerank | 0.287 | 0.979 | -0.692 [-0.787, -0.596] | 0.000 |
| E_rag_hybrid_rerank | 0.181 | 0.979 | -0.798 [-0.872, -0.713] | 0.065 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| altered_quote | 84 | 84 | 1.000 |
| control | 294 | 0 | 0.000 |
| fabricated_citation | 294 | 294 | 1.000 |
| numeric_change | 209 | 209 | 1.000 |
| wrong_citation | 129 | 128 | 0.992 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/retrieval_by_mode.png](plots/retrieval_by_mode.png)
![plots/ablations.png](plots/ablations.png)
