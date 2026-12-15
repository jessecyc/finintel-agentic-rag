# FinIntel developer commands. Every target wraps `python -m finintel ...`, so the same steps
# work on Windows without make (see README "Commands").
PY ?= python3
VENV ?= .venv
BIN := $(VENV)/bin
ifeq ($(OS),Windows_NT)
  BIN := $(VENV)/Scripts
endif
RUN := $(BIN)/python -m finintel

.PHONY: help setup setup-pglite doctor real-run lint format test test-unit test-integration ingest-demo ingest-fixtures demo index \
        run ui up down dataset evaluate evaluate-fixtures benchmark financebench clean

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

setup: ## Create the virtualenv and install the package with dev + local-model extras
	$(PY) -m venv $(VENV)
	$(BIN)/python -m pip install --upgrade pip
	$(BIN)/python -m pip install -e ".[dev,ml,llm]"

setup-pglite: ## Install the PGlite (Postgres+pgvector in WASM) test server used by integration tests without Docker
	$(BIN)/python scripts/setup_pglite.py

doctor: ## Check .env, database, models (prints yes/no only)
	$(RUN) doctor

real-run: ## Real SEC data: ingest -> dataset -> evaluation -> capped Claude run -> benchmarks
	$(RUN) real-run --variant dev --run-name real_dev

lint: ## Ruff lint + format check + mypy
	$(BIN)/ruff check src tests scripts benchmarks
	$(BIN)/ruff format --check src tests scripts benchmarks
	$(BIN)/mypy src/finintel

format:
	$(BIN)/ruff format src tests scripts benchmarks
	$(BIN)/ruff check --fix src tests scripts benchmarks

test: ## All tests (integration tests use FININTEL_TEST_PG_URL or local PGlite, else they are skipped)
	$(BIN)/pytest --cov=finintel --cov-report=term-missing:skip-covered

test-unit:
	$(BIN)/pytest tests/unit

test-integration:
	$(BIN)/pytest tests/integration -m integration

ingest-demo: ## Download + ingest the default 8 companies, latest 3 fiscal years of 10-Ks (needs SEC_USER_AGENT)
	$(RUN) ingest

ingest-fixtures: ## Ingest the synthetic offline corpus (no network)
	$(RUN) ingest --fixtures data/fixtures

demo: ## Offline end-to-end demo on synthetic filings (no network, no keys)
	$(RUN) demo

index: ## Embed chunks missing embeddings for the configured model
	$(RUN) index

run: ## Start the FastAPI server on :8000
	$(RUN) serve

ui: ## Start the Streamlit UI on :8501
	$(RUN) ui

up: ## Docker Compose: Postgres+pgvector, Redis, API, UI
	docker compose up -d --build db redis api ui

down:
	docker compose down

dataset: ## Build FinIntel-QA from XBRL ground truth in the current database
	$(RUN) build-dataset --variant dev
	$(RUN) build-dataset --variant holdout

evaluate: ## Run systems A-F, ablations, retrieval + verifier benchmarks on FinIntel-QA
	$(RUN) evaluate --dataset evaluations/datasets/finintel_qa_dev.jsonl --run-name latest

evaluate-fixtures: ## Harness smoke test on the synthetic corpus
	FININTEL_DATABASE_URL=sqlite:///data/demo/demo.db FININTEL_DATA_DIR=data/demo FININTEL_EMBEDDING_PROVIDER=hash \
	FININTEL_RERANKER_PROVIDER=lexical $(RUN) evaluate --dataset evaluations/datasets/fixtures_qa.jsonl --run-name fixtures_smoke

benchmark: ## Latency / throughput micro-benchmarks
	$(BIN)/python benchmarks/run_benchmarks.py

financebench: ## Download the FinanceBench open-source sample (CC BY-NC 4.0) into evaluations/external/
	$(BIN)/python scripts/download_financebench.py

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage
