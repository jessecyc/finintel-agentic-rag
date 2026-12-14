"""PostgreSQL + pgvector integration: schema, ingestion, HNSW search, read-only SQL tool.

Runs against FININTEL_TEST_PG_URL (CI service container) or a local PGlite instance.
"""

import pytest
from sqlalchemy import text

from finintel.agent.sql_guard import execute_readonly, validate_sql
from finintel.demo_data import expected_value
from finintel.retrieval.retrievers import PgVectorRetriever
from finintel.runtime import build_runtime, ingest

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def pg_runtime(pg_url, tmp_path_factory, fixture_root):
    from tests.conftest import make_settings

    tmp = tmp_path_factory.mktemp("pg")
    # PGlite is a single shared session: no server-side prepared statements, small batches.
    s = make_settings(tmp, database_url=pg_url, db_prepared_statements=False, db_insert_batch_size=16, db_null_pool=True)
    # clean slate for re-runs against a persistent CI database
    from finintel.storage.db import make_engine

    eng = make_engine(pg_url, prepared_statements=False, null_pool=True)
    with eng.begin() as conn:
        for t in ("chunk_embeddings", "chunks", "sections", "financial_facts", "filings", "companies", "ingestion_runs"):
            conn.exec_driver_sql(f"DROP TABLE IF EXISTS {t} CASCADE")
        for v in ("v_companies", "v_filings", "v_financial_facts"):
            conn.exec_driver_sql(f"DROP VIEW IF EXISTS {v} CASCADE")
    eng.dispose()
    stats = ingest(s, tickers=["ACME", "GLBX", "INIT"], fixture_root=fixture_root)
    assert stats.filings_parsed == 9
    return build_runtime(s, use_configured_llm=False)


def test_schema_uses_pgvector_and_numeric(pg_runtime):
    with pg_runtime.engine.connect() as conn:
        col = conn.execute(
            text(
                "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                "WHERE attrelid = 'chunk_embeddings'::regclass AND attname = 'embedding'"
            )
        ).scalar()
        assert col == "vector(384)"
        idx = conn.execute(text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_chunk_embeddings_hnsw'")).scalar()
        assert "hnsw" in idx and "vector_cosine_ops" in idx
        val = conn.execute(text("SELECT pg_typeof(value)::text FROM financial_facts LIMIT 1")).scalar()
        assert val == "numeric"


def test_pgvector_dense_retrieval_with_filters(pg_runtime):
    assert isinstance(pg_runtime.retrieval.dense, PgVectorRetriever)
    res = pg_runtime.retrieval.search("Acme revenue fiscal year 2024", mode="dense", k=5)
    assert res.results and all(r.chunk.ticker == "ACME" for r in res.results)
    hybrid = pg_runtime.retrieval.search("Globex risk factors consumer spending", mode="hybrid_rerank", k=5)
    assert hybrid.results and hybrid.results[0].chunk.ticker == "GLBX"


def test_readonly_role_and_transaction(pg_runtime):
    v = validate_sql("SELECT ticker FROM v_companies ORDER BY ticker", dialect="postgres")
    assert execute_readonly(pg_runtime.readonly_engine, v)["rows"][0] == ["ACME"]
    with pytest.raises(Exception), pg_runtime.readonly_engine.connect() as conn:
        conn.execute(text("DELETE FROM companies"))
    with pytest.raises(Exception), pg_runtime.readonly_engine.connect() as conn:
        conn.execute(text("SELECT * FROM financial_facts LIMIT 1"))  # base table: no privilege for the reader role
    assert pg_runtime.repo.stats()["companies"] == 3


def test_agent_on_postgres(pg_runtime):
    r = pg_runtime.agent.answer("Calculate Globex's free cash flow for fiscal year 2024.")
    calc = next(c for c in r.calculations if c.metric == "free_cash_flow")
    assert calc.value == expected_value("GLBX", "operating_cash_flow", 2024) - expected_value("GLBX", "capex", 2024)
    assert r.verification["passed"]
