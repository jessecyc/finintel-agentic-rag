# Evaluation results — real_dev

_Generated 2026-12-15T06:46:11+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa_dev.jsonl` (94 questions, sha256 329f5e29c50e). LLM: none (deterministic mode). Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder. Code: f5a808c._

> Development questions (used while fixing the pipeline), final code; deterministic mode (no LLM).

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | not run (requires LLM) | | | | | | | | | | | | |
| B_rag_dense | 0.266 [0.170, 0.351] | 0.172 | 0.172 | 1.000 | 0.523 | 1.000 | 1.000 | 0.058 | — | 17.7 | 21.3 | 2568 | 0.000 |
| C_rag_bm25 | 0.192 [0.106, 0.277] | 0.078 | 0.078 | 0.833 | 0.591 | 1.000 | 1.000 | 0.045 | — | 8.6 | 10.7 | 2501 | 0.000 |
| D_rag_hybrid | 0.234 [0.149, 0.319] | 0.141 | 0.141 | 0.833 | 0.545 | 1.000 | 1.000 | 0.058 | — | 23.1 | 26.8 | 2512 | 0.000 |
| E_rag_hybrid_rerank | 0.234 [0.149, 0.319] | 0.125 | 0.125 | 1.000 | 0.568 | 1.000 | 1.000 | 0.062 | — | 1944.1 | 2084.2 | 2490 | 0.000 |
| F_agent | 0.989 [0.968, 1.000] | 1.000 | 1.000 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 21.9 | 190.7 | 1190 | 0.000 |
| F-no_sql_tools | 0.447 [0.351, 0.543] | 0.328 | 0.328 | 0.833 | 0.250 | 1.000 | 1.000 | 0.000 | 0.182 | 60.2 | 183.4 | 3925 | 0.000 |
| F-no_calculator | 0.575 [0.468, 0.660] | 0.391 | 0.391 | 0.833 | 0.193 | 1.000 | 1.000 | 0.015 | 0.557 | 40.1 | 187.6 | 2388 | 0.000 |
| F-no_verification | 0.989 [0.968, 1.000] | 1.000 | 1.000 | 0.833 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 22.0 | 194.4 | 1190 | 0.000 |
| F-dense_retrieval | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 18.5 | 185.2 | 1178 | 0.000 |
| F-with_rerank | 1.000 [1.000, 1.000] | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 1809.0 | 3463.4 | 1228 | 0.000 |
| F-no_sql_with_rerank | 0.425 [0.319, 0.521] | 0.281 | 0.281 | 1.000 | 0.227 | 1.000 | 1.000 | 0.000 | 0.182 | 4479.9 | 10063.7 | 3926 | 0.000 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| B_rag_dense | 0.00 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.58 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.33 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| C_rag_bm25 | 0.00 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.00 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 0.83 (n=6) |
| D_rag_hybrid | 0.00 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.25 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 0.83 (n=6) |
| E_rag_hybrid_rerank | 0.00 (n=12) | 0.00 (n=12) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.17 (n=12) | 0.00 (n=8) | 0.00 (n=8) | 1.00 (n=6) |
| F-dense_retrieval | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |
| F-no_calculator | 0.00 (n=12) | 0.58 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.50 (n=12) | 1.00 (n=8) | 0.00 (n=8) | 0.83 (n=6) |
| F-no_sql_tools | 0.50 (n=12) | 0.25 (n=12) | 0.00 (n=8) | 0.42 (n=12) | 1.00 (n=8) | 0.38 (n=8) | 0.00 (n=12) | 1.00 (n=8) | 0.50 (n=8) | 0.83 (n=6) |
| F-no_sql_with_rerank | 0.33 (n=12) | 0.08 (n=12) | 0.00 (n=8) | 0.67 (n=12) | 1.00 (n=8) | 0.25 (n=8) | 0.00 (n=12) | 1.00 (n=8) | 0.38 (n=8) | 1.00 (n=6) |
| F-no_verification | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 0.83 (n=6) |
| F-with_rerank | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=6) |
| F_agent | 1.00 (n=12) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 1.00 (n=12) | 1.00 (n=8) | 1.00 (n=8) | 0.83 (n=6) |

## Retrieval (k = 10, rule-based relevance labels)

| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |
|---|---|---|---|---|---|---|---|
| dense | 78 | 0.105 [0.076, 0.135] | 0.221 | 0.615 | 0.472 [0.383, 0.563] | 0.287 | 17.5 |
| bm25 | 78 | 0.066 [0.040, 0.098] | 0.142 | 0.385 | 0.301 [0.224, 0.388] | 0.208 | 11.8 |
| hybrid_rrf | 78 | 0.119 [0.079, 0.167] | 0.216 | 0.577 | 0.384 [0.300, 0.467] | 0.269 | 21.4 |
| hybrid_rrf_rerank | 78 | 0.090 [0.053, 0.131] | 0.171 | 0.462 | 0.306 [0.232, 0.380] | 0.222 | 1970.9 |
| hybrid_rrf_rerank_no_filters | 78 | 0.072 [0.044, 0.104] | 0.134 | 0.436 | 0.279 [0.202, 0.350] | 0.187 | 2002.9 |
| hybrid_rrf_rerank_no_rewrite | 78 | 0.093 [0.062, 0.126] | 0.168 | 0.538 | 0.349 [0.264, 0.434] | 0.223 | 1911.5 |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_sql_tools | 0.447 | 0.989 | -0.543 [-0.628, -0.447] | 0.000 |
| F-no_calculator | 0.575 | 0.989 | -0.415 [-0.521, -0.319] | 0.015 |
| F-no_verification | 0.989 | 0.989 | +0.000 [+0.000, +0.000] | 0.000 |
| F-dense_retrieval | 1.000 | 0.989 | +0.011 [+0.000, +0.032] | 0.000 |
| F-with_rerank | 1.000 | 0.989 | +0.011 [+0.000, +0.032] | 0.000 |
| F-no_sql_with_rerank | 0.425 | 0.989 | -0.564 [-0.670, -0.457] | 0.000 |
| E_rag_hybrid_rerank | 0.234 | 0.989 | -0.755 [-0.851, -0.660] | 0.062 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| altered_quote | 92 | 92 | 1.000 |
| control | 322 | 0 | 0.000 |
| fabricated_citation | 322 | 322 | 1.000 |
| numeric_change | 229 | 229 | 1.000 |
| wrong_citation | 141 | 139 | 0.986 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/retrieval_by_mode.png](plots/retrieval_by_mode.png)
![plots/ablations.png](plots/ablations.png)
