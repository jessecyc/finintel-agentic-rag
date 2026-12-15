# Evaluation results — fixtures_smoke

_Generated 2026-12-15T06:50:27+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/fixtures_qa.jsonl` (43 questions, sha256 25d32dfceaa9). LLM: none (deterministic mode). Embeddings: hashing-384. Reranker: lexical_rerank. Code: f5a808c._

> SYNTHETIC fixture corpus (3 fictional companies) with hashing embeddings and lexical reranker. Harness smoke test only; not a benchmark of real-filing performance.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | | |
| B_rag_dense | 0.535 [0.372, 0.698] | 0.500 | 0.500 | 1.000 | 0.540 | 1.000 | 1.000 | 0.000 | — | 2.7 | 3.8 | 1360 | 0.000 |
| C_rag_bm25 | 0.558 [0.395, 0.721] | 0.500 | 0.500 | 1.000 | 0.513 | 1.000 | 1.000 | 0.000 | — | 2.7 | 3.2 | 1493 | 0.000 |
| D_rag_hybrid | 0.558 [0.395, 0.721] | 0.500 | 0.500 | 1.000 | 0.513 | 1.000 | 1.000 | 0.000 | — | 2.8 | 3.5 | 1458 | 0.000 |
| E_rag_hybrid_rerank | 0.558 [0.395, 0.721] | 0.500 | 0.500 | 1.000 | 0.513 | 1.000 | 1.000 | 0.000 | — | 4.4 | 6.4 | 1584 | 0.000 |
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 5.5 | 10.8 | 443 | 0.000 |
| F-no_sql_tools | 0.884 [0.791, 0.977] | 0.867 | 0.867 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.162 | 8.6 | 16.9 | 1577 | 0.000 |
| F-no_calculator | 0.721 [0.558, 0.861] | 0.600 | 0.600 | 1.000 | 0.243 | 1.000 | 1.000 | 0.000 | 0.540 | 7.1 | 15.0 | 1026 | 0.000 |
| F-no_verification | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 5.4 | 9.2 | 443 | 0.000 |
| F-dense_retrieval | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 5.5 | 9.3 | 430 | 0.000 |
| F-with_rerank | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 5.7 | 11.4 | 454 | 0.000 |
| F-no_sql_with_rerank | 0.884 [0.791, 0.977] | 0.867 | 0.867 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 0.162 | 9.1 | 19.7 | 1561 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.33 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 0.67 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| C_rag_bm25 | 0.33 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| D_rag_hybrid | 0.33 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| E_rag_hybrid_rerank | 0.33 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-no_calculator | 0.33 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=6) |
| F-no_sql_tools | 0.89 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-no_sql_with_rerank | 0.89 (n=9) | 1.00 (n=3) | 0.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-no_verification | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F-with_rerank | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |
| F_agent | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=1) | 1.00 (n=9) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=6) |

## Retrieval (k = 10, rule-based relevance labels)

| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|---|
| dense | 33 | 0.549 [0.450, 0.653] | 0.763 | 0.849 | 0.764 [0.632, 0.896] | 0.657 | 1.4 |
| bm25 | 33 | 0.764 [0.656, 0.859] | 0.877 | 0.909 | 0.860 [0.758, 0.955] | 0.787 | 1.4 |
| hybrid_rrf | 33 | 0.666 [0.560, 0.774] | 0.832 | 0.879 | 0.815 [0.690, 0.939] | 0.729 | 1.6 |
| hybrid_rrf_rerank | 33 | 0.854 [0.786, 0.920] | 0.908 | 1.000 | 0.912 [0.821, 0.980] | 0.845 | 3.1 |
| hybrid_rrf_rerank_no_filters | 33 | 0.521 [0.447, 0.600] | 0.786 | 0.939 | 0.896 [0.788, 0.980] | 0.705 | 5.8 |
| hybrid_rrf_rerank_no_rewrite | 33 | 0.748 [0.664, 0.832] | 0.877 | 1.000 | 0.901 [0.807, 0.976] | 0.793 | 2.9 |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.884 | 1.000 | -0.116 [-0.209, -0.023] | 0.000 |
| F-no_calculator | 0.721 | 1.000 | -0.279 [-0.442, -0.140] | 0.000 |
| F-no_verification | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-with_rerank | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |
| F-no_sql_with_rerank | 0.884 | 1.000 | -0.116 [-0.209, -0.023] | 0.000 |
| E_rag_hybrid_rerank | 0.558 | 1.000 | -0.442 [-0.605, -0.279] | 0.000 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| altered_quote | 11 | 11 | 1.000 |
| control | 61 | 0 | 0.000 |
| fabricated_citation | 61 | 61 | 1.000 |
| numeric_change | 50 | 50 | 1.000 |
| wrong_citation | 10 | 10 | 1.000 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/retrieval_by_mode.png](plots/retrieval_by_mode.png)
![plots/ablations.png](plots/ablations.png)
