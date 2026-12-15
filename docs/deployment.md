# Deployment

Status legend: **verified** = run on the development machine; **written** = committed but
not executed there (CI runs it on push); **reference** = design only, not deployed.

## 1. Local, no services (verified)

```bash
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev,ml,llm]"                          # behind a broken global pip.ini: pip --isolated install ...
python -m finintel demo                                 # synthetic corpus, SQLite, no network
python -m finintel serve --port 8000 & python -m finintel ui
```

The UI runs in-process if the API is unreachable.

## 2. Real SEC data, local (needs your SEC identity in `.env`)

```bash
python -m finintel doctor      # confirms SEC_USER_AGENT / ANTHROPIC_API_KEY are set (yes/no only)
python -m finintel real-run    # ingest -> dataset -> eval -> capped Claude run -> benchmarks -> results/real_dev*   (--variant holdout for the held-out questions)
```

Manual equivalent:

```bash
export SEC_USER_AGENT="Your Name your.email@domain.com"
export FININTEL_EMBEDDING_PROVIDER=fastembed FININTEL_RERANKER_PROVIDER=cross_encoder
python -m finintel ingest --tickers AAPL,MSFT,NVDA,AMD,INTC,QCOM,AVGO,TXN --years-back 3
python -m finintel build-dataset && python -m finintel evaluate --run-name real_dev
```

Responses are cached under `data/cache/sec`. Re-runs with `FININTEL_SEC_OFFLINE=true` are
fully reproducible and make no network calls. Models download once to `data/models` (~150 MB).

## 3. PostgreSQL tests without Docker: PGlite (verified)

```bash
python scripts/setup_pglite.py          # needs Node.js >= 18; writes .pglite/ and runs npm install
pytest tests/integration                # Postgres 17 + pgvector in WASM on 127.0.0.1:54329
```

PGlite runs a single shared session, so the tests use `db_prepared_statements=false`,
`db_null_pool=true`, and `db_insert_batch_size=16`. Use the same first two settings behind
PgBouncer in transaction-pooling mode.

## 4. Docker Compose (image verified by CI; the compose stack was not run because Docker is not installed on the development machine)

```bash
cp .env.example .env    # set SEC_USER_AGENT
docker compose up -d --build db redis api ui
docker compose run --rm ingest
docker compose --profile observability up -d jaeger     # traces at http://localhost:16686
```

* `db`: `pgvector/pgvector:pg17`. `docker/initdb/01-init.sh` creates the `vector`
  extension and the `finintel_reader` LOGIN role (read-only defaults, 3 s statement
  timeout). `finintel init-db` grants it SELECT on the `v_*` views only.
* `api` uses `FININTEL_DATABASE_READONLY_URL` with the reader credentials for the SQL tool,
  and Redis for the cache and rate limits.
* The image runs as a non-root user and has a `/health` healthcheck.

## 5. CI (verified: green on GitHub)

`.github/workflows/ci.yml`: ruff lint/format; pytest on Python 3.12 and 3.13 with a
`pgvector/pgvector:pg17` service (`FININTEL_TEST_PG_URL`); an evaluation smoke job (demo →
dataset → evaluate, results uploaded as an artifact); Docker build. No secrets are needed.
First run on https://github.com/jessecyc/finintel-agentic-rag/actions passed every job.

## 6. AWS reference architecture (reference, not deployed)

```mermaid
flowchart LR
  U[Users] --> CF[CloudFront + WAF] --> ALB[Application Load Balancer]
  ALB --> ECSA[ECS Fargate: api x N]
  ALB --> ECSU[ECS Fargate: ui]
  ECSA --> RDS[(RDS PostgreSQL 16+ with pgvector<br/>writer + read replica)]
  ECSA --> EC[(ElastiCache Redis)]
  ECSA --> SM[Secrets Manager]
  ECSA --> OT[ADOT collector → X-Ray / Langfuse]
  EB[EventBridge schedule] --> ING[ECS task: finintel ingest] --> RDS
  ING --> S3[(S3: SEC cache, model weights)]
  ECSA --> BR[Claude via Amazon Bedrock or Anthropic API]
```

| Concern | Choice |
|---|---|
| Compute | ECS Fargate services (API, UI); ingestion as a scheduled ECS task (nightly), not in the API path |
| Database | RDS PostgreSQL with the `vector` extension; HNSW index; the SQL tool connects to a **read replica** as `finintel_reader` |
| Pooling | RDS Proxy or PgBouncer → `FININTEL_DB_PREPARED_STATEMENTS=false` |
| Cache / rate limits | ElastiCache Redis (`FININTEL_CACHE_BACKEND=redis`, `FININTEL_RATE_LIMIT_BACKEND=redis`) |
| Secrets | Secrets Manager → task env (`ANTHROPIC_API_KEY`, DB passwords, Langfuse keys) |
| Observability | OTLP to the ADOT collector; JSON logs to CloudWatch with `request_id`/`trace_id` |
| Models | bge-small / MiniLM weights baked into the image or pulled from S3; CPU is sufficient |
| LLM | Anthropic API or Bedrock, behind spending limits (`FININTEL_MAX_COST_USD_*`) |
| Security | private subnets, SG-restricted DB, WAF rate rules, least-privilege task roles |

## 7. Operational settings

| Setting | Default | Purpose |
|---|---|---|
| `FININTEL_AGENT_MAX_TOOL_CALLS` | 48 | hard cap per question |
| `FININTEL_AGENT_TIMEOUT_SECONDS` | 60 | wall-clock deadline per question |
| `FININTEL_TOOL_TIMEOUT_SECONDS` | 20 | per-tool timeout (retryable errors retried once) |
| `FININTEL_MAX_COST_USD_PER_QUERY` / `_TOTAL` | 0.25 / 5.00 | LLM spending limits (checked before each call) |
| `FININTEL_RATE_LIMIT_PER_MINUTE` | 60 | per client (`X-API-Client` header or IP) |
| `FININTEL_SQL_STATEMENT_TIMEOUT_MS` | 3000 | SQL tool timeout |
| `FININTEL_RETRIEVAL_CANDIDATE_K` | 40 | candidates sent to the reranker (the main latency knob) |
| `FININTEL_API_KEYS` | (empty) | comma-separated keys; when set, `/v1/*` requires `X-API-Key` |
| `FININTEL_TENQ_QUARTERS_BACK` | 2 | most recent 10-Qs to ingest when `10-Q` is in `FININTEL_FORM_TYPES` |
| `FININTEL_DB_PREPARED_STATEMENTS` / `FININTEL_DB_NULL_POOL` | true / false | set false / true behind PgBouncer |
