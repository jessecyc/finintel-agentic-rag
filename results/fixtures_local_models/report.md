# Evaluation results — fixtures_local_models

_Generated 2026-12-15T00:22:21+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/fixtures_qa.jsonl` (41 questions, sha256 9c608458f74f). LLM: none (deterministic mode). Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder._

> SYNTHETIC fixture corpus (3 fictional companies) with local CPU models (bge-small-en-v1.5, ms-marco-MiniLM-L-6-v2). Harness check only; not a benchmark of real-filing performance.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | |
| B_rag_dense | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 1.000 | 1.000 | 0.000 | — | 10.5 | 14.1 | 1540 | 0.000 |
| C_rag_bm25 | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 1.000 | 1.000 | 0.000 | — | 2.6 | 3.3 | 1455 | 0.000 |
| D_rag_hybrid | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 1.000 | 1.000 | 0.000 | — | 10.8 | 13.5 | 1535 | 0.000 |
| E_rag_hybrid_rerank | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 1.000 | 1.000 | 0.000 | — | 780.4 | 1414.0 | 1448 | 0.000 |
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 46.4 | 715.0 | 471 | 0.000 |
| F-no_sql_tools | 0.854 [0.732, 0.951] | 0.821 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.171 | 1011.7 | 2596.2 | 1427 | 0.000 |
| F-no_calculator | 0.707 [0.561, 0.854] | 0.571 | 1.000 | 0.257 | 1.000 | 1.000 | 0.000 | 0.543 | 152.9 | 1654.0 | 998 | 0.000 |
| F-no_verification | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 41.1 | 657.0 | 471 | 0.000 |
| F-dense_retrieval | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 11.3 | 18.8 | 454 | 0.000 |
| F-no_rerank | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 10.2 | 20.1 | 457 | 0.000 |
| F-no_sql_no_rerank | 0.854 [0.732, 0.951] | 0.821 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.171 | 21.1 | 46.1 | 1483 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| C_rag_bm25 | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| D_rag_hybrid | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| E_rag_hybrid_rerank | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-no_calculator | 0.25 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| F-no_rerank | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-no_sql_no_rerank | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.67 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 0.67 (n=3) | 1.00 (n=6) |
| F-no_sql_tools | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.67 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 0.67 (n=3) | 1.00 (n=6) |
| F-no_verification | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F_agent | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |

## Retrieval (k = 10, rule-based relevance labels)

| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|---|
| dense | 31 | 0.898 [0.833, 0.952] | 0.914 | 1.000 | 0.912 [0.827, 0.984] | 0.877 | 14.2 |
| bm25 | 31 | 0.775 [0.668, 0.877] | 0.882 | 0.903 | 0.851 [0.740, 0.952] | 0.796 | 2.5 |
| hybrid_rrf | 31 | 0.837 [0.769, 0.909] | 0.914 | 1.000 | 0.908 [0.819, 0.984] | 0.850 | 13.9 |
| hybrid_rrf_rerank | 31 | 0.855 [0.789, 0.923] | 0.914 | 1.000 | 0.916 [0.832, 0.984] | 0.855 | 796.3 |
| hybrid_rrf_rerank_no_filters | 31 | 0.726 [0.646, 0.809] | 0.941 | 1.000 | 0.916 [0.832, 0.984] | 0.808 | 1626.7 |
| hybrid_rrf_rerank_no_rewrite | 31 | 0.861 [0.794, 0.925] | 0.914 | 1.000 | 0.917 [0.836, 0.984] | 0.854 | 917.7 |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.854 | 1.000 | -0.146 [-0.268, -0.049] | 0.000 |
| F-no_calculator | 0.707 | 1.000 | -0.293 [-0.439, -0.146] | 0.000 |
| F-no_verification | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_rerank | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_sql_no_rerank | 0.854 | 1.000 | -0.146 [-0.268, -0.049] | 0.000 |
| E_rag_hybrid_rerank | 0.537 | 1.000 | -0.463 [-0.610, -0.317] | 0.000 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| altered_quote | 11 | 11 | 1.000 |
| control | 56 | 0 | 0.000 |
| fabricated_citation | 56 | 56 | 1.000 |
| numeric_change | 45 | 45 | 1.000 |
| wrong_citation | 10 | 10 | 1.000 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/retrieval_by_mode.png](plots/retrieval_by_mode.png)
![plots/ablations.png](plots/ablations.png)
