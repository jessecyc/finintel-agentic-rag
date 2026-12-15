# Evaluation results — fixtures_smoke

_Generated 2026-12-15T00:18:31+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/fixtures_qa.jsonl` (41 questions, sha256 9c608458f74f). LLM: none (deterministic mode). Embeddings: hashing-384. Reranker: lexical_rerank._

> SYNTHETIC fixture corpus (3 fictional companies) with hashing embeddings and lexical reranker. Harness smoke test only; not a benchmark of real-filing performance.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | |
| B_rag_dense | 0.512 [0.366, 0.658] | 0.464 | 1.000 | 0.486 | 1.000 | 1.000 | 0.000 | — | 2.8 | 3.5 | 1302 | 0.000 |
| C_rag_bm25 | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 1.000 | 1.000 | 0.000 | — | 3.0 | 4.8 | 1455 | 0.000 |
| D_rag_hybrid | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 1.000 | 1.000 | 0.000 | — | 2.9 | 3.6 | 1421 | 0.000 |
| E_rag_hybrid_rerank | 0.537 [0.390, 0.683] | 0.464 | 1.000 | 0.457 | 1.000 | 1.000 | 0.000 | — | 4.3 | 5.8 | 1554 | 0.000 |
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 6.1 | 11.8 | 470 | 0.000 |
| F-no_sql_tools | 0.854 [0.732, 0.951] | 0.821 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.171 | 8.4 | 19.5 | 1522 | 0.000 |
| F-no_calculator | 0.707 [0.561, 0.854] | 0.571 | 1.000 | 0.257 | 1.000 | 1.000 | 0.000 | 0.543 | 6.0 | 14.4 | 1038 | 0.000 |
| F-no_verification | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 6.0 | 10.8 | 470 | 0.000 |
| F-dense_retrieval | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 5.9 | 9.6 | 444 | 0.000 |
| F-no_rerank | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 5.7 | 9.6 | 462 | 0.000 |
| F-no_sql_no_rerank | 0.854 [0.732, 0.951] | 0.821 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.171 | 8.1 | 15.0 | 1521 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.25 (n=8) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=8) | 0.67 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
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
| dense | 31 | 0.533 [0.422, 0.644] | 0.760 | 0.839 | 0.663 [0.527, 0.798] | 0.614 | 1.4 |
| bm25 | 31 | 0.775 [0.668, 0.877] | 0.882 | 0.903 | 0.851 [0.740, 0.952] | 0.796 | 1.5 |
| hybrid_rrf | 31 | 0.685 [0.562, 0.798] | 0.823 | 0.871 | 0.802 [0.669, 0.919] | 0.724 | 1.6 |
| hybrid_rrf_rerank | 31 | 0.863 [0.795, 0.931] | 0.914 | 1.000 | 0.906 [0.812, 0.978] | 0.845 | 3.2 |
| hybrid_rrf_rerank_no_filters | 31 | 0.528 [0.452, 0.612] | 0.793 | 0.935 | 0.890 [0.780, 0.978] | 0.708 | 5.7 |
| hybrid_rrf_rerank_no_rewrite | 31 | 0.766 [0.683, 0.852] | 0.882 | 1.000 | 0.895 [0.804, 0.978] | 0.794 | 3.0 |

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
