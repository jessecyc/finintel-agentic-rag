# Evaluation results — real_v1_llm_pilot

_Generated 2026-12-15T03:00:37+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa.jsonl` (3 questions, sha256 9fcc7be4dc6a). LLM: claude-opus-5-5. Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder._

> Pilot for cost sizing.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | 0.000 [0.000, 0.000] | 0.000 | — | 1.000 | 0.000 | — | 0.000 | — | 6914.7 | 8349.7 | 0 | — |
| E_rag_hybrid_rerank | 0.000 [0.000, 0.000] | 0.000 | — | 0.000 | 1.000 | 1.000 | 0.300 | — | 9104.9 | 15294.6 | 2474 | — |
| F_agent | 0.333 [0.000, 1.000] | 0.500 | — | 0.333 | 1.000 | 1.000 | 0.000 | 0.667 | 20836.8 | 20869.9 | 5259 | 0.143 |
| F-no_verification | 0.000 [0.000, 0.000] | 0.000 | — | 0.000 | 1.000 | 1.000 | 0.000 | 0.333 | 18613.2 | 21289.5 | 5212 | — |

## Accuracy by question category

| Config | calculation | comparison | conflict |
|---|---|---|---|
| A_direct_llm | 0.00 (n=1) | 0.00 (n=1) | 0.00 (n=1) |
| E_rag_hybrid_rerank | 0.00 (n=1) | 0.00 (n=1) | 0.00 (n=1) |
| F-no_verification | 0.00 (n=1) | 0.00 (n=1) | 0.00 (n=1) |
| F_agent | 1.00 (n=1) | 0.00 (n=1) | 0.00 (n=1) |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_verification | 0.000 | 0.333 | -0.333 [-1.000, +0.000] | 0.000 |
| E_rag_hybrid_rerank | 0.000 | 0.333 | -0.333 [-1.000, +0.000] | 0.300 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| control | 8 | 0 | 0.000 |
| fabricated_citation | 8 | 8 | 1.000 |
| numeric_change | 4 | 4 | 1.000 |
| wrong_citation | 4 | 4 | 1.000 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/ablations.png](plots/ablations.png)
