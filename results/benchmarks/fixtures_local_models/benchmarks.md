# Benchmarks — fixtures_local_models

Corpus: {'companies': 3, 'filings': 9, 'sections': 102, 'chunks': 111, 'embeddings': 222, 'financial_facts': 357}
Settings: {'database': 'sqlite', 'embedding': 'fastembed', 'reranker': 'cross_encoder'}
Machine: {'python': '3.13.5', 'platform': 'Windows-11-10.0.26300-SP0', 'processor': 'AMD64 Family 25 Model 33 Stepping 0, AuthenticAMD'}

| Measure | P50 ms | P95 ms | n |
|---|---|---|---|
| retrieval:bm25 | 1.96 | 4.12 | 45 |
| retrieval:dense | 11.15 | 25.45 | 45 |
| retrieval:hybrid | 10.06 | 19.54 | 45 |
| retrieval:hybrid_rerank | 1256.55 | 1893.62 | 45 |
| agent:metric_lookup | 64.77 | 82.31 | 3 |
| agent:calculation | 82.19 | 93.08 | 3 |
| agent:comparison | 282.44 | 290.43 | 3 |
| agent:narrative | 168.0 | 174.51 | 3 |
| agent:risk_change | 10.33 | 10.83 | 3 |
| api:/v1/query uncached | 139.85 | 175.7 | 3 |
| api:/v1/query cached | 3.66 | 4.03 | 3 |

BM25 build: 12.93 ms; embedding throughput: 10.0 chunks/s; runtime build: 1.051 s
