# Evaluation results — real_v1_llm

_Generated 2026-12-15T03:25:48+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa.jsonl` (30 questions, sha256 9fcc7be4dc6a). LLM: claude-opus-5-5. Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder._

> Real SEC filings; Claude claude-opus-5-5 (effort medium); 30-question stratified sample; spend capped at $10.00.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | 0.100 [0.000, 0.200] | 0.000 | 1.000 | 0.630 | 0.000 | — | 0.000 | — | 6028.9 | 12784.5 | 0 | 0.130 |
| E_rag_hybrid_rerank | 0.200 [0.067, 0.367] | 0.000 | 1.000 | 0.111 | 1.000 | 1.000 | 0.462 | — | 9731.7 | 23972.3 | 2584 | 0.215 |
| F_agent | 0.533 [0.367, 0.733] | 0.556 | 1.000 | 0.148 | 1.000 | 1.000 | 0.016 | 0.593 | 15785.9 | 34713.0 | 3538 | 0.077 |
| F-no_verification | 0.633 [0.467, 0.800] | 0.722 | 1.000 | 0.148 | 0.992 | 1.000 | 0.025 | 0.704 | 15242.6 | 27833.2 | 3194 | 0.061 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) |
| E_rag_hybrid_rerank | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) |
| F-no_verification | 1.00 (n=3) | 0.67 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 0.67 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) |
| F_agent | 1.00 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 0.33 (n=3) | 1.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_verification | 0.633 | 0.533 | +0.100 [-0.033, +0.233] | 0.025 |
| E_rag_hybrid_rerank | 0.200 | 0.533 | -0.333 [-0.533, -0.167] | 0.462 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| control | 126 | 0 | 0.000 |
| fabricated_citation | 126 | 126 | 1.000 |
| numeric_change | 37 | 37 | 1.000 |
| wrong_citation | 39 | 31 | 0.795 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/ablations.png](plots/ablations.png)
