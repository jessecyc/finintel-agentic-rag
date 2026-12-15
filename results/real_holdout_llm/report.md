# Evaluation results — real_holdout_llm

_Generated 2026-12-15T05:21:36+00:00 by `finintel evaluate`. Dataset: `evaluations/datasets/finintel_qa_holdout.jsonl` (36 questions, sha256 102f16a74fbb). LLM: claude-opus-5-5. Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder. Code: 2a5ae19._

> Real SEC filings; holdout questions; Claude claude-opus-5-5 (effort medium); 36-question stratified sample; spend capped at $10.00.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | 0.500 [0.361, 0.667] | 0.773 | 0.727 | 0.333 | 0.303 | 0.000 | — | 0.000 | — | 4717.1 | 10276.8 | 0 | 0.031 |
| D_rag_hybrid | 0.639 [0.500, 0.806] | 0.773 | 0.773 | 1.000 | 0.212 | 1.000 | 1.000 | 0.102 | — | 4826.1 | 11785.1 | 2495 | 0.059 |
| F_agent | 0.861 [0.750, 0.972] | 1.000 | 1.000 | 0.667 | 0.000 | 1.000 | 1.000 | 0.025 | 1.000 | 11863.5 | 21969.8 | 2285 | 0.055 |
| F-no_verification | 0.861 [0.750, 0.972] | 1.000 | 1.000 | 0.667 | 0.000 | 1.000 | 1.000 | 0.025 | 1.000 | 11757.0 | 21951.4 | 2285 | 0.055 |

## Accuracy by question category

| Config | calculation | comparison | conflict | metric_lookup | narrative | profitability | quarterly | risk_change | trend | unanswerable |
|---|---|---|---|---|---|---|---|---|---|---|
| A_direct_llm | 1.00 (n=4) | 1.00 (n=4) | 0.00 (n=4) | 0.75 (n=4) | 0.00 (n=4) | 0.75 (n=4) | 0.00 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 0.33 (n=3) |
| D_rag_hybrid | 1.00 (n=4) | 0.75 (n=4) | 0.00 (n=4) | 1.00 (n=4) | 0.75 (n=4) | 0.25 (n=4) | 0.67 (n=3) | 0.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) |
| F-no_verification | 1.00 (n=4) | 1.00 (n=4) | 1.00 (n=4) | 1.00 (n=4) | 1.00 (n=4) | 0.00 (n=4) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 0.67 (n=3) |
| F_agent | 1.00 (n=4) | 1.00 (n=4) | 1.00 (n=4) | 1.00 (n=4) | 1.00 (n=4) | 0.00 (n=4) | 1.00 (n=3) | 1.00 (n=3) | 1.00 (n=3) | 0.67 (n=3) |

## Ablations (paired bootstrap vs. full agent)

| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |
|---|---|---|---|---|
| F-no_verification | 0.861 | 0.861 | +0.000 [+0.000, +0.000] | 0.025 |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| control | 239 | 3 | 0.013 |
| fabricated_citation | 239 | 239 | 1.000 |
| numeric_change | 103 | 103 | 1.000 |
| wrong_citation | 132 | 118 | 0.894 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
![plots/ablations.png](plots/ablations.png)
