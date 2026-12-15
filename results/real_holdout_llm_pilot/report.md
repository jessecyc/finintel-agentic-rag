# Evaluation results — real_holdout_llm_pilot

_Generated 2026-12-15T05:07:57+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa_holdout.jsonl` (3 questions, sha256 102f16a74fbb). LLM: claude-opus-5-5. Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder. Code: 2a5ae19._

> Pilot for cost sizing.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | 0.667 [0.333, 1.000] | 1.000 | 1.000 | — | 0.000 | 0.000 | — | 0.000 | — | 5160.6 | 9701.8 | 0 | 0.025 |
| D_rag_hybrid | 0.667 [0.333, 1.000] | 1.000 | 1.000 | — | 0.000 | 1.000 | 1.000 | 0.286 | — | 4952.3 | 9590.0 | 2241 | 0.055 |
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | — | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 7863.3 | 11147.6 | 1945 | 0.044 |
| F-no_verification | 1.000 [1.000, 1.000] | 1.000 | 1.000 | — | 0.000 | 1.000 | 1.000 | 0.000 | 1.000 | 7850.8 | 11143.5 | 1945 | 0.044 |

## Accuracy by question category

| Config | calculation | comparison | conflict |
|---|---|---|---|
| A_direct_llm | 1.00 (n=1) | 1.00 (n=1) | 0.00 (n=1) |
| D_rag_hybrid | 1.00 (n=1) | 1.00 (n=1) | 0.00 (n=1) |
| F-no_verification | 1.00 (n=1) | 1.00 (n=1) | 1.00 (n=1) |
| F_agent | 1.00 (n=1) | 1.00 (n=1) | 1.00 (n=1) |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_verification | 1.000 | 1.000 | +0.000 [+0.000, +0.000] | 0.000 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| control | 17 | 0 | 0.000 |
| fabricated_citation | 17 | 17 | 1.000 |
| numeric_change | 12 | 12 | 1.000 |
| wrong_citation | 15 | 13 | 0.867 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/ablations.png](plots/ablations.png)
