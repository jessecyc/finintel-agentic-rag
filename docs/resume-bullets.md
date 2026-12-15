# Resume bullets

Rules: only implemented features, only numbers that exist in `results/`, and say what they were measured
on. Source: `results/real_holdout_rescored` and `results/real_holdout_llm_rescored`.

## Three bullets

- **Built an agentic RAG platform over real SEC filings** (Python, LangGraph, FastAPI, PostgreSQL/pgvector,
  Claude) covering 8 companies, 40 10-K/10-Q filings and 32K XBRL facts. On 22 held-out numeric questions it
  returned every figure correctly, versus 17/22 for the same model with hybrid RAG and 17/22 with no
  retrieval, by combining LLM planning with read-only SQL tools and a deterministic calculator.

- **Designed an evaluation harness** comparing 6 systems and 6 ablations on separate development and held-out
  question sets with paired bootstrap confidence intervals. Showed that removing structured-data tools cuts
  accuracy from 0.89 to 0.38, and dropped cross-encoder reranking after measuring about 2 s of added latency with no
  retrieval gain.

- **Found and fixed failures that only real data exposed:** a parser bug that had flattened half of all table
  rows in the filings, and a scoring rule that overstated the system's own accuracy (0.98 → 0.89). Shipped with
  208 credential-free tests and CI on Python 3.12/3.13 with a real pgvector service.

## Shorter alternatives

- Built a citation verifier that re-checks every figure against its source and flagged 771 of 772 injected
  errors in held-out answers; enforced a hard LLM spending cap across all evaluation runs.
- Normalized 52/53-week fiscal calendars, restatements and point-in-time ("as of") values from XBRL to prevent
  look-ahead bias, and derived Q4 figures that companies do not report separately.

## Be ready for these questions

| If you say | Expect | Honest answer |
|---|---|---|
| "22/22 vs 17/22" | How big is the sample? | Small: 22 questions, limited by a $10 budget. The paired 95% CI of the difference is [+0.045, +0.409], so the direction is supported but the size is uncertain. |
| "held-out" | Who wrote the questions? | I did, from templates, with the same categories as the development set. They test wording and period changes, not new kinds of question. |
| "every figure correct" | Isn't your ground truth the same database? | Yes, XBRL. The score measures finding and computing the right fact. I checked separately that 53 of the 54 underlying values are printed in the filings. |
| overall accuracy 33/36 | Where does the lead come from? | Partly from risk-change and restatement questions, where the expected answer uses the agent's own tools. Without those and the narrative questions it is 22/25 vs 20/25. |
| "verifier" | Did it improve real answers? | Not measurably. It caught injected errors, but removed 6 correct sentences from Claude's drafts, which I then fixed. |

Do **not** claim: an AWS deployment, a live Langfuse/Jaeger setup, a FinanceBench score, or production users.
