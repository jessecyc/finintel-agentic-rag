# Benchmarks — real_holdout

Corpus: {'companies': 8, 'filings': 40, 'sections': 667, 'chunks': 9705, 'embeddings': 9705, 'financial_facts': 32229}
Settings: {'database': 'sqlite', 'embedding': 'fastembed', 'reranker': 'cross_encoder'}
Machine: {'python': '3.13.5', 'platform': 'Windows-11-10.0.26300-SP0', 'processor': 'AMD64 Family 25 Model 33 Stepping 0, AuthenticAMD'}

| Measure | P50 ms | P95 ms | n |
|---|---|---|---|
| retrieval:bm25 | 7.55 | 10.15 | 45 |
| retrieval:dense | 13.36 | 14.53 | 45 |
| retrieval:hybrid | 18.08 | 21.01 | 45 |
| retrieval:hybrid_rerank | 2004.49 | 2081.8 | 45 |
| agent:metric_lookup | 22.57 | 30.68 | 3 |
| agent:calculation | 29.35 | 29.36 | 3 |
| agent:comparison | 45.09 | 45.42 | 3 |
| agent:narrative | 24.78 | 25.8 | 3 |
| agent:risk_change | 266.08 | 266.33 | 3 |
| api:/v1/query uncached | 53.56 | 59.59 | 3 |
| api:/v1/query cached | 7.17 | 7.67 | 3 |

BM25 build: 1538.87 ms; embedding throughput: 8.1 chunks/s; runtime build: 2.518 s
