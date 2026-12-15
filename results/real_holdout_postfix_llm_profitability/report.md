# Evaluation results — real_holdout_postfix_llm_profitability

_Generated 2026-12-15T06:50:11+00:00 by `finintel evaluate`. Dataset: `data/holdout_profitability4.jsonl` (4 questions, sha256 37451dbf8bd4). LLM: claude-opus-5-5. Embeddings: BAAI/bge-small-en-v1.5. Reranker: cross_encoder. Code: f5a808c._

> The 4 held-out profitability questions re-asked after the prior-year-margin fix. Not a held-out result.

## Systems (same questions for every configuration)

| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F_agent | 1.000 [1.000, 1.000] | 1.000 | 1.000 | — | 0.000 | 1.000 | 1.000 | 0.069 | 1.000 | 14122.9 | 16135.0 | 1815 | 0.054 |

## Accuracy by question category

| Config | profitability |
|---|---|
| F_agent | 1.00 (n=4) |

## Citation verifier: detection of injected errors

| Perturbation | n | Flagged | Rate |
|---|---|---|---|
| control | 29 | 0 | 0.000 |
| fabricated_citation | 29 | 29 | 1.000 |
| numeric_change | 16 | 16 | 1.000 |
| wrong_citation | 29 | 29 | 1.000 |

`control` = unmodified verified claims (the rate is the false-positive rate).

## Plots

![plots/accuracy_by_config.png](plots/accuracy_by_config.png)
![plots/latency_by_config.png](plots/latency_by_config.png)
