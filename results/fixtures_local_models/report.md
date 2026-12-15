# Evaluation results — fixtures_local_models

_Generated 2026-12-15T06:55:04+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/fixtures_qa.jsonl` (43 questions, sha256 25d32dfceaa9). LLM: none (deterministic mode). Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder. Code: f5a808c._

> SYNTHETIC fixture corpus (3 fictional companies) with local CPU models. Harness check only; not a benchmark of real-filing performance.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | | |
| B_rag_dense | 0.558 [0.395, 0.721] | 0.500 | 0.500 | 1.000 | 0.513 | 1.000 | 1.000 | 0.000 | — | 11.8 | 17.5 | 1612 | 0.000 |
| C_rag_bm25 | 0.558 [0.395, 0.721] | 0.500 | 0.500 | 1.000 | 0.513 | 1.000 | 1.000 | 0.000 | — | 2.9 | 4.1 | 1493 | 0.000 |
| D_rag_hybrid | 0.558 [0.395, 0.721] | 0.500 | 0.500 | 1.000 | 0.513 | 1.000 | 1.000 | 0.000 | — | 10.5 | 13.3 | 1580 | 0.000 |
| E_rag_hybrid_rerank | 0.558 [0.395, 0.721] | 0.500 | 0.500 | 1.000 | 0.513 | 1.000 | 1.000 | 0.000 | — | 873.4 | 1803.8 | 1516 | 0.000 |
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 14.8 | 37.6 | 444 | 0.000 |
| F-no_sql_tools | 0.861 [0.767, 0.954] | 0.833 | 0.833 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.162 | 22.1 | 59.1 | 1544 | 0.000 |
| F-no_calculator | 0.721 [0.558, 0.861] | 0.600 | 0.600 | 1.000 | 0.243 | 1.000 | 1.000 | 0.000 | 0.540 | 12.2 | 43.4 | 1026 | 0.000 |
| F-no_verification | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 11.6 | 20.3 | 444 | 0.000 |
| F-dense_retrieval | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 13.0 | 21.5 | 445 | 0.000 |
| F-with_rerank | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 54.6 | 1100.7 | 454 | 0.000 |
| F-no_sql_with_rerank | 0.861 [0.767, 0.954] | 0.833 | 0.833 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.162 | 1250.9 | 3116.2 | 1473 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.33 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| C_rag_bm25 | 0.33 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| D_rag_hybrid | 0.33 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| E_rag_hybrid_rerank | 0.33 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-no_calculator | 0.33 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| F-no_sql_tools | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.67 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 0.67 (n=3) | 1.00 (n=6) |
| F-no_sql_with_rerank | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.67 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 0.67 (n=3) | 1.00 (n=6) |
| F-no_verification | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-with_rerank | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F_agent | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |

## Retrieval (k = 10, rule-based relevance labels)

| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|---|
| dense | 33 | 0.892 [0.833, 0.949] | 0.908 | 1.000 | 0.918 [0.832, 0.985] | 0.879 | 22.4 |
| bm25 | 33 | 0.764 [0.656, 0.859] | 0.877 | 0.909 | 0.860 [0.758, 0.955] | 0.787 | 2.7 |
| hybrid_rrf | 33 | 0.819 [0.739, 0.891] | 0.908 | 0.970 | 0.915 [0.828, 0.985] | 0.845 | 18.1 |
| hybrid_rrf_rerank | 33 | 0.852 [0.786, 0.915] | 0.908 | 1.000 | 0.906 [0.818, 0.976] | 0.855 | 929.5 |
| hybrid_rrf_rerank_no_filters | 33 | 0.785 [0.708, 0.856] | 0.944 | 1.000 | 0.891 [0.797, 0.970] | 0.810 | 1872.1 |
| hybrid_rrf_rerank_no_rewrite | 33 | 0.842 [0.777, 0.905] | 0.908 | 1.000 | 0.919 [0.836, 0.985] | 0.856 | 1066.5 |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.861 | 1.000 | -0.140 [-0.233, -0.046] | 0.000 |
| F-no_calculator | 0.721 | 1.000 | -0.279 [-0.442, -0.140] | 0.000 |
| F-no_verification | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-with_rerank | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_sql_with_rerank | 0.861 | 1.000 | -0.140 [-0.233, -0.046] | 0.000 |
| E_rag_hybrid_rerank | 0.558 | 1.000 | -0.442 [-0.605, -0.279] | 0.000 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| altered_quote | 10 | 10 | 1.000 |
| control | 60 | 0 | 0.000 |
| fabricated_citation | 60 | 60 | 1.000 |
| numeric_change | 50 | 50 | 1.000 |
| wrong_citation | 10 | 10 | 1.000 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/retrieval_by_mode.png](plots/retrieval_by_mode.png)
![plots/ablations.png](plots/ablations.png)
