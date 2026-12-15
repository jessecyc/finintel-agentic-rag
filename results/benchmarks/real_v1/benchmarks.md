# Benchmarks — real_v1

Corpus: {'companies': 8, 'filings': 40, 'sections': 662, 'chunks': 8905, 'embeddings': 8905, 'financial_facts': 32229}
Settings: {'database': 'sqlite', 'embedding': 'fastembed', 'reranker': 'cross_encoder'}
Machine: {'python': '3.13.5', 'platform': 'Windows-11-10.0.26300-SP0', 'processor': 'AMD64 Family 25 Model 33 Stepping 0, AuthenticAMD'}

| Measure | P50 ms | P95 ms | n |
|---|---|---|---|
| retrieval:bm25 | 5.77 | 6.57 | 45 |
| retrieval:dense | 10.18 | 12.56 | 45 |
| retrieval:hybrid | 13.96 | 16.03 | 45 |
| retrieval:hybrid_rerank | 1924.46 | 2122.48 | 45 |
| agent:metric_lookup | 1888.28 | 1921.22 | 3 |
| agent:calculation | 1979.63 | 1990.54 | 3 |
| agent:comparison | 3919.26 | 3969.75 | 3 |
| agent:narrative | 1809.41 | 1843.26 | 3 |
| agent:risk_change | 195.33 | 197.73 | 3 |
| api:/v1/query uncached | 2095.89 | 2138.53 | 3 |
| api:/v1/query cached | 7.34 | 7.89 | 3 |

BM25 build: 1377.49 ms; embedding throughput: 8.0 chunks/s; runtime build: 2.319 s
