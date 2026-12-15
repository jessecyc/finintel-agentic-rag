# Benchmarks — real_final

Corpus: {'companies': 8, 'filings': 40, 'sections': 667, 'chunks': 9706, 'embeddings': 9706, 'financial_facts': 32229}
Settings: {'database': 'sqlite', 'embedding': 'fastembed', 'reranker': 'cross_encoder'}
Machine: {'python': '3.13.5', 'platform': 'Windows-11-10.0.26300-SP0', 'processor': 'AMD64 Family 25 Model 33 Stepping 0, AuthenticAMD'}

| Measure | P50 ms | P95 ms | n |
|---|---|---|---|
| retrieval:bm25 | 6.12 | 7.28 | 75 |
| retrieval:dense | 11.12 | 13.58 | 75 |
| retrieval:hybrid | 15.13 | 18.99 | 75 |
| retrieval:hybrid_rerank | 1924.55 | 2165.27 | 75 |
| agent:metric_lookup | 21.44 | 32.52 | 5 |
| agent:calculation | 28.66 | 30.53 | 5 |
| agent:comparison | 64.46 | 88.42 | 5 |
| agent:narrative | 30.69 | 38.91 | 5 |
| agent:risk_change | 256.4 | 302.44 | 5 |
| api:/v1/query uncached | 46.8 | 49.24 | 5 |
| api:/v1/query cached | 6.2 | 6.83 | 5 |

BM25 build: 1519.78 ms; embedding throughput: 8.5 chunks/s; runtime build: 2.148 s
