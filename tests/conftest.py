"""Shared fixtures. All tests run offline on the synthetic SEC corpus (no credentials)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from finintel.config import Settings
from finintel.demo_data import write_fixture_tree
from finintel.logging_utils import configure_logging

configure_logging("WARNING", json_logs=False)
FIXTURE_TICKERS = ["ACME", "GLBX", "INIT"]


def make_settings(tmp: Path, **overrides) -> Settings:  # type: ignore[no-untyped-def]
    base = dict(
        _env_file=None,
        data_dir=tmp,
        database_url=f"sqlite:///{(tmp / 'finintel.db').as_posix()}",
        tickers=FIXTURE_TICKERS,
        embedding_provider="hash",
        reranker_provider="lexical",
        llm_provider="mock",
        sec_user_agent="FinIntel-Tests tests@localhost",
        cache_backend="memory",
        log_json=False,
        log_level="WARNING",
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture(scope="session")
def fixture_root(tmp_path_factory) -> Path:  # type: ignore[no-untyped-def]
    return write_fixture_tree(tmp_path_factory.mktemp("sec_fixtures"))


@pytest.fixture(scope="session")
def ingested_settings(tmp_path_factory, fixture_root) -> Settings:  # type: ignore[no-untyped-def]
    from finintel.runtime import ingest

    tmp = tmp_path_factory.mktemp("db")
    s = make_settings(tmp)
    stats = ingest(s, tickers=FIXTURE_TICKERS, fixture_root=fixture_root)
    assert stats.filings_parsed == 9, stats.to_dict()
    return s


@pytest.fixture(scope="session")
def runtime(ingested_settings):  # type: ignore[no-untyped-def]
    from finintel.runtime import build_runtime

    return build_runtime(ingested_settings, use_configured_llm=False)


@pytest.fixture()
def fresh_settings(tmp_path) -> Settings:  # type: ignore[no-untyped-def]
    return make_settings(tmp_path)


# ----------------------------------------------------------------------------- PostgreSQL
@pytest.fixture(scope="session")
def pg_url(tmp_path_factory):  # type: ignore[no-untyped-def]
    """PostgreSQL+pgvector DSN: CI service container (FININTEL_TEST_PG_URL) or local PGlite."""
    url = os.environ.get("FININTEL_TEST_PG_URL")
    if url:
        yield url
        return
    if not shutil.which("node"):
        pytest.skip("no FININTEL_TEST_PG_URL and Node.js not available for PGlite")
    try:
        from py_pglite import PGliteConfig, PGliteManager
    except ImportError:
        pytest.skip("py-pglite not installed")
    work = Path(os.environ.get("FININTEL_PGLITE_DIR", Path.cwd() / ".pglite"))
    if not (work / "node_modules").exists():
        pytest.skip(f"PGlite node_modules missing in {work}; run `npm install` there (see docs/deployment.md)")
    cfg = PGliteConfig(
        use_tcp=True,
        tcp_port=54329,
        extensions=["pgvector"],
        work_dir=work,
        timeout=120,
        log_level="WARNING",
        auto_install_deps=False,
    )
    with PGliteManager(cfg) as manager:
        dsn = manager.get_dsn()  # "host=... port=... dbname=... user=... password=..."
        parts = dict(p.split("=", 1) for p in dsn.split())
        yield (
            f"postgresql+psycopg://{parts['user']}:{parts['password']}@{parts['host']}:{parts['port']}/"
            f"{parts['dbname']}?sslmode=disable"
        )
