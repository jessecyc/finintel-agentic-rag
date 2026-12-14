# Evaluation results — fixtures_local_models

_Generated 2026-12-14T10:41:43+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/fixtures_qa.jsonl` (38 questions, sha256 81d2b62f092b). LLM: none (deterministic mode). Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder._

> SYNTHETIC fixture corpus (3 fictional companies) with local CPU models (bge-small-en-v1.5, ms-marco-MiniLM-L-6-v2). Harness check only; not a benchmark of real-filing performance.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | |
| B_rag_dense | 0.579 [0.421, 0.737] | 0.520 | 1.000 | 0.500 | 1.000 | 1.000 | 0.000 | — | 14.4 | 21.9 | 1574 | 0.000 |
| C_rag_bm25 | 0.579 [0.421, 0.737] | 0.520 | 1.000 | 0.500 | 1.000 | 1.000 | 0.000 | — | 4.2 | 5.3 | 1476 | 0.000 |
| D_rag_hybrid | 0.579 [0.421, 0.737] | 0.520 | 1.000 | 0.500 | 1.000 | 1.000 | 0.000 | — | 12.8 | 18.4 | 1570 | 0.000 |
| E_rag_hybrid_rerank | 0.579 [0.421, 0.737] | 0.520 | 1.000 | 0.500 | 1.000 | 1.000 | 0.000 | — | 912.1 | 1548.4 | 1475 | 0.000 |
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 86.8 | 973.2 | 484 | 0.000 |
| F-no_sql_tools | 0.921 [0.816, 1.000] | 0.920 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.188 | 1264.0 | 2993.3 | 1445 | 0.000 |
| F-no_calculator | 0.684 [0.526, 0.816] | 0.520 | 1.000 | 0.281 | 1.000 | 1.000 | 0.000 | 0.500 | 626.2 | 2176.0 | 1053 | 0.000 |
| F-no_verification | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 107.4 | 961.8 | 484 | 0.000 |
| F-dense_retrieval | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 17.5 | 36.2 | 466 | 0.000 |
| F-no_rerank | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 17.3 | 47.1 | 469 | 0.000 |
| F-no_sql_no_rerank | 0.921 [0.816, 1.000] | 0.920 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.188 | 36.3 | 77.1 | 1506 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| C_rag_bm25 | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| D_rag_hybrid | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| E_rag_hybrid_rerank | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-no_calculator | 0.25 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| F-no_rerank | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-no_sql_no_rerank | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.67 (n=3) | 1.00 (n=3) | 0.67 (n=3) | 1.00 (n=6) |
| F-no_sql_tools | 1.00 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 0.67 (n=3) | 1.00 (n=3) | 0.67 (n=3) | 1.00 (n=6) |
| F-no_verification | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F_agent | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=8) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |

## Retrieval (k = 10, rule-based relevance labels)

| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|---|
| dense | 31 | 0.898 [0.833, 0.952] | 0.914 | 1.000 | 0.912 [0.827, 0.984] | 0.877 | 17.4 |
| bm25 | 31 | 0.775 [0.668, 0.877] | 0.882 | 0.903 | 0.851 [0.740, 0.952] | 0.796 | 2.5 |
| hybrid_rrf | 31 | 0.837 [0.769, 0.909] | 0.914 | 1.000 | 0.908 [0.819, 0.984] | 0.850 | 20.1 |
| hybrid_rrf_rerank | 31 | 0.855 [0.789, 0.923] | 0.914 | 1.000 | 0.916 [0.832, 0.984] | 0.855 | 844.5 |
| hybrid_rrf_rerank_no_filters | 31 | 0.726 [0.646, 0.809] | 0.941 | 1.000 | 0.916 [0.832, 0.984] | 0.808 | 1810.1 |
| hybrid_rrf_rerank_no_rewrite | 31 | 0.861 [0.794, 0.925] | 0.914 | 1.000 | 0.917 [0.836, 0.984] | 0.854 | 1028.1 |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.921 | 1.000 | -0.079 [-0.184, +0.000] | 0.000 |
| F-no_calculator | 0.684 | 1.000 | -0.316 [-0.474, -0.184] | 0.000 |
| F-no_verification | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_rerank | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_sql_no_rerank | 0.921 | 1.000 | -0.079 [-0.184, +0.000] | 0.000 |
| E_rag_hybrid_rerank | 0.579 | 1.000 | -0.421 [-0.579, -0.263] | 0.000 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| altered_quote | 11 | 11 | 1.000 |
| control | 53 | 0 | 0.000 |
| fabricated_citation | 53 | 53 | 1.000 |
| numeric_change | 42 | 42 | 1.000 |
| wrong_citation | 10 | 10 | 1.000 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/retrieval_by_mode.png](plots/retrieval_by_mode.png)
![plots/ablations.png](plots/ablations.png)
