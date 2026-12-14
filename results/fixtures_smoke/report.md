# Evaluation results — fixtures_smoke

_Generated 2026-12-14T10:37:21+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/fixtures_qa.jsonl` (38 questions, sha256 81d2b62f092b). LLM: none (deterministic mode). Embeddings: hashing-384. Reranker: lexical_rerank._

> SYNTHETIC fixture corpus (3 fictional companies) with hashing embeddings and lexical reranker. Harness smoke test only; not a benchmark of real-filing performance.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | |
| B_rag_dense | 0.553 [0.395, 0.711] | 0.520 | 1.000 | 0.531 | 1.000 | 1.000 | 0.000 | — | 3.0 | 4.8 | 1316 | 0.000 |
| C_rag_bm25 | 0.579 [0.421, 0.737] | 0.520 | 1.000 | 0.500 | 1.000 | 1.000 | 0.000 | — | 3.3 | 4.2 | 1476 | 0.000 |
| D_rag_hybrid | 0.579 [0.421, 0.737] | 0.520 | 1.000 | 0.500 | 1.000 | 1.000 | 0.000 | — | 3.5 | 4.8 | 1438 | 0.000 |
| E_rag_hybrid_rerank | 0.579 [0.421, 0.737] | 0.520 | 1.000 | 0.500 | 1.000 | 1.000 | 0.000 | — | 6.1 | 8.2 | 1568 | 0.000 |
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 7.8 | 15.8 | 483 | 0.000 |
| F-no_sql_tools | 0.921 [0.816, 1.000] | 0.920 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.188 | 10.6 | 22.8 | 1533 | 0.000 |
| F-no_calculator | 0.684 [0.526, 0.816] | 0.520 | 1.000 | 0.281 | 1.000 | 1.000 | 0.000 | 0.500 | 8.1 | 17.0 | 1096 | 0.000 |
| F-no_verification | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 6.8 | 13.9 | 483 | 0.000 |
| F-dense_retrieval | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 6.3 | 11.1 | 455 | 0.000 |
| F-no_rerank | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 6.8 | 11.5 | 475 | 0.000 |
| F-no_sql_no_rerank | 0.921 [0.816, 1.000] | 0.920 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.188 | 8.1 | 16.8 | 1532 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 0.67 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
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
| dense | 31 | 0.533 [0.422, 0.644] | 0.760 | 0.839 | 0.663 [0.527, 0.798] | 0.614 | 1.7 |
| bm25 | 31 | 0.775 [0.668, 0.877] | 0.882 | 0.903 | 0.851 [0.740, 0.952] | 0.796 | 1.7 |
| hybrid_rrf | 31 | 0.685 [0.562, 0.798] | 0.823 | 0.871 | 0.802 [0.669, 0.919] | 0.724 | 1.9 |
| hybrid_rrf_rerank | 31 | 0.863 [0.795, 0.931] | 0.914 | 1.000 | 0.906 [0.812, 0.978] | 0.845 | 3.7 |
| hybrid_rrf_rerank_no_filters | 31 | 0.528 [0.452, 0.612] | 0.793 | 0.935 | 0.890 [0.780, 0.978] | 0.708 | 7.9 |
| hybrid_rrf_rerank_no_rewrite | 31 | 0.766 [0.683, 0.852] | 0.882 | 1.000 | 0.895 [0.804, 0.978] | 0.794 | 3.0 |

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
