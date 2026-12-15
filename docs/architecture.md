# Architecture

## 1. Component view

```mermaid
flowchart TB
  subgraph Sources[SEC EDGAR]
    T[company_tickers.json]
    S[submissions/CIK.json]
    CF[api/xbrl/companyfacts/CIK.json]
    A[Archives/.../primary 10-K/10-Q HTML]
  end
  subgraph Ingestion[finintel.ingestion]
    SC[SECClient<br/>UA · 5 req/s limiter · retry/backoff · disk cache · offline]
    FS[filings.py<br/>select forms & fiscal years]
    XN[xbrl.py<br/>FiscalCalendar · period kinds · dedup · restatements]
    PIPE[pipeline.py<br/>incremental · content-hash dedup · ingestion_runs]
  end
  subgraph Processing[finintel.processing]
    HP[html_parser.py<br/>hidden iXBRL removal · table linearization · PDF]
    SEC2[sections.py<br/>Item detection · TOC disambiguation]
    CK[chunking.py<br/>section-aware · tables intact · overlap · context headers]
  end
  subgraph Store[PostgreSQL + pgvector  /  SQLite fallback]
    C1[(companies)]
    C2[(filings)]
    C3[(sections)]
    C4[(chunks)]
    C5[(chunk_embeddings<br/>vector(384), HNSW)]
    C6[(financial_facts<br/>NUMERIC, all observations)]
    V[(v_companies · v_filings · v_financial_facts<br/>read-only views)]
  end
  subgraph Retrieval[finintel.retrieval]
    BM[BM25 inverted index]
    DN[Dense: pgvector HNSW or NumPy]
    RRF[Reciprocal Rank Fusion]
    RR[Rerankers: cross-encoder · lexical]
    QR[Query rewrite + inferred filters + dedup + trace]
  end
  subgraph Agent[finintel.agent — LangGraph]
    G[graph.py] --> TL[tools.py registry]
    TL --> T1[get_financial_metric]
    TL --> T2[run_sql — sql_guard]
    TL --> T3[calculate — Decimal AST]
    TL --> T4[search_documents]
    TL --> T5[read_metric_from_documents]
    TL --> T6[compare_risk_factors]
    TL --> T7[detect_fact_conflicts]
    G --> CO[composer.py] --> VE[verifier.py]
  end
  T & S & CF & A --> SC --> FS & XN & PIPE
  PIPE --> HP --> SEC2 --> CK --> C3 & C4
  XN --> C6
  C4 --> C5
  C4 & C5 --> BM & DN --> RRF --> RR --> QR
  QR --> T4 & T5
  C6 --> T1 & T7
  V --> T2
  Agent --> API[FastAPI] --> UI[Streamlit]
  Agent -. spans .-> OTEL[OpenTelemetry → Jaeger / Langfuse]
```

## 2. Request sequence (agent)

```mermaid
sequenceDiagram
  autonumber
  participant U as User / UI
  participant API as FastAPI
  participant G as LangGraph agent
  participant N as NLU (classifier)
  participant T as Tools
  participant DB as Postgres (facts, chunks)
  participant L as LLM (optional)
  U->>API: POST /v1/query {question}
  API->>API: request id, rate limit, cache lookup
  API->>G: run(question, options)
  G->>N: understand: intent, companies, metrics, fiscal years
  alt out of scope
    G-->>API: abstain with reason
  else in scope
    G->>L: (optional) propose plan (JSON schema)
    L-->>G: steps — validated against tool allow-list
    G->>G: deterministic plan fallback
    loop execute ⇄ reflect (bounded by steps / tool calls / time / cost)
      G->>T: get_financial_metric (bound params)
      T->>DB: SELECT ... financial_facts
      G->>T: search_documents (hybrid RRF, filters)
      T->>DB: BM25 index · pgvector <=>
      G->>G: reflect: missing facts → document fallback; inputs ready → calculate
      G->>T: calculate(expression, variables, citations)
    end
    G->>G: compose claims (facts, calculations, interpretations, unavailable)
    G->>L: (optional) write answer from evidence pack (untrusted docs wrapped)
    G->>DB: verify: re-read cited facts, re-run calculations, check numbers & quotes
    G-->>API: AnswerResponse (+ trace, tool calls, verification, usage)
  end
  API-->>U: JSON (X-Request-ID)
```

## 3. Data model

```mermaid
erDiagram
  companies ||--o{ filings : files
  filings ||--o{ sections : contains
  filings ||--o{ chunks : contains
  chunks ||--o{ chunk_embeddings : "embedded by model"
  companies ||--o{ financial_facts : reports
  companies { bigint cik PK  string ticker  string name  string sic  string fiscal_year_end }
  filings { string accession PK  string form  date filing_date  date report_date  int fiscal_year  string fiscal_period  string content_sha256  string status }
  sections { string id PK  string accession FK  string section_key  string item  text text }
  chunks { string id PK  string accession FK  string ticker  int fiscal_year  string section_key  text context_header  text text  json injection_flags }
  chunk_embeddings { string chunk_id PK  string model PK  vector embedding }
  financial_facts { int id PK  string concept  string unit  numeric value  date period_start  date period_end  string period_kind  int fiscal_year  string fiscal_period  string accession  date filed_date  bool is_amendment }
```

`financial_facts` keeps **every observation** (one row per concept, unit, period and filing),
so restatements and point-in-time ("as of") queries are possible. The agent's SQL tool can
read only the three `v_*` views.

## 4. Retrieval pipeline

```mermaid
flowchart LR
  Q[question] --> NLU[entities: tickers, metrics, years, sections]
  NLU --> RW[rewrite: + statement vocabulary<br/>e.g. FCF → operating activities, capex]
  NLU --> FL[inferred filters: ticker, fiscal year t and t+1 for metrics]
  RW & FL --> B[BM25 top-40] & D[dense top-40]
  B & D --> F[RRF k=60]
  F -. optional .-> X[cross-encoder rerank]
  X --> DD[near-duplicate removal<br/>5-gram Jaccard ≥ 0.85]
  DD --> K[top-k with per-stage scores & ranks]
```

Every stage records latency and the IDs it produced (`StageTrace`), so the UI's evidence
viewer shows why a chunk ranked where it did.

## 5. Periods and follow-ups

* Every metric value carries `fiscal_period` (`FY` or `Q1`–`Q4`). Quarterly durations come from
  10-Q facts; Q4 is derived as FY − nine-month YTD when not tagged (cited inputs, flagged as derived).
* A `conversation_id` attaches previous-turn entities. Short follow-ups ("What about AMD?",
  "And in fiscal 2023?") inherit the missing companies/metrics/period; inherited fields are traced.

## 6. Module map

| Module | Responsibility |
|---|---|
| `config.py` | pydantic-settings; all env vars (`FININTEL_*`), secrets as `SecretStr` |
| `ingestion/sec_client.py` | fair-access HTTP client (rate limit, retries, cache, offline) |
| `ingestion/xbrl.py` | Company Facts normalization, fiscal calendars, point-in-time selection |
| `ingestion/pipeline.py` | incremental ingestion, duplicate detection, error isolation per filing |
| `processing/*` | HTML/PDF → blocks → sections → chunks |
| `storage/db.py` | schema, dialect-specific types, read-only engine/role |
| `retrieval/*` | BM25, dense, RRF, rerankers, pipeline + trace |
| `financial/*` | metric catalog, facts service, Decimal calculator |
| `nlu.py` | rule-based entity extraction and intent classification |
| `agent/*` | LangGraph graph, planner, tools, SQL guard, composer, verifier |
| `llm/providers.py` | Claude provider, scripted test LLM, pricing, spend ledger |
| `security.py` | prompt-injection scan / neutralize / wrap |
| `evaluation/*` | datasets, systems A–F, metrics, runner, report |
| `api/app.py`, `ui/streamlit_app.py`, `cli.py` | interfaces: REST, SSE streaming (`/v1/query/stream`), UI with live progress, CLI (`doctor`, `real-run`, …) |
| `agent/graph.py::ConversationStore` | previous-turn memory for follow-up questions (memory or Redis) |
| `observability.py`, `logging_utils.py`, `cache.py`, `errors.py` | cross-cutting concerns |
