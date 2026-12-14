"""Database schema and engine management.

One logical schema, two physical backends:

* **PostgreSQL + pgvector** (production / Docker / CI): embeddings are ``vector(n)`` with an
  HNSW cosine index, financial values are ``NUMERIC`` and the SQL tool connects with a
  read-only role that can only SELECT from ``v_*`` views.
* **SQLite** (zero-dependency local fallback and fast unit tests): embeddings are float32
  blobs searched with NumPy, decimals are stored as canonical strings.

The schema is created with SQLAlchemy Core (no ORM) so that query shapes stay explicit.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import numpy as np
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    func,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlalchemy.types import TypeDecorator

from finintel.config import Settings
from finintel.logging_utils import get_logger

log = get_logger(__name__)
metadata = MetaData()
_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class DecimalType(TypeDecorator):
    """Exact decimals: NUMERIC on Postgres, canonical string on SQLite (no float rounding)."""

    impl = String
    cache_ok = True

    def load_dialect_impl(self, dialect):  # type: ignore[no-untyped-def]
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Numeric(38, 6, asdecimal=True))
        return dialect.type_descriptor(String(64))

    def process_bind_param(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        if dialect.name == "postgresql":
            return Decimal(value)
        return format(Decimal(value), "f")

    def process_result_value(self, value, dialect):  # type: ignore[no-untyped-def]
        return None if value is None else Decimal(str(value))


class EmbeddingType(TypeDecorator):
    """pgvector ``vector(dim)`` on Postgres, float32 bytes on SQLite."""

    impl = LargeBinary
    cache_ok = True

    def __init__(self, dim: int):
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):  # type: ignore[no-untyped-def]
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(LargeBinary())

    def process_bind_param(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        arr = np.asarray(value, dtype=np.float32)
        if dialect.name == "postgresql":
            return arr
        return arr.tobytes()

    def process_result_value(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        if isinstance(value, (bytes, bytearray, memoryview)):
            return np.frombuffer(bytes(value), dtype=np.float32)
        return np.asarray(value, dtype=np.float32)


EMBEDDING_DIM = 384  # replaced at runtime by init_schema(settings)

companies = Table(
    "companies",
    metadata,
    Column("cik", BigInteger, primary_key=True, autoincrement=False),
    Column("ticker", String(16), nullable=False, unique=True),
    Column("name", String(255), nullable=False),
    Column("sic", String(8)),
    Column("sic_description", String(255)),
    Column("fiscal_year_end", String(4)),
    Column("exchange", String(32)),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

filings = Table(
    "filings",
    metadata,
    Column("accession", String(32), primary_key=True),
    Column("cik", BigInteger, ForeignKey("companies.cik"), nullable=False),
    Column("ticker", String(16), nullable=False),
    Column("form", String(16), nullable=False),
    Column("filing_date", Date, nullable=False),
    Column("report_date", Date),
    Column("fiscal_year", Integer),
    Column("fiscal_period", String(8)),
    Column("primary_document", String(255)),
    Column("source_url", Text),
    Column("content_sha256", String(64)),
    Column("is_amendment", Boolean, nullable=False, default=False),
    Column("status", String(16), nullable=False, default="pending"),  # pending|parsed|failed
    Column("error", Text),
    Column("n_sections", Integer),
    Column("n_chunks", Integer),
    Column("parsed_at", DateTime(timezone=True)),
    Index("ix_filings_ticker_fy", "ticker", "fiscal_year"),
)

sections = Table(
    "sections",
    metadata,
    Column("id", String(80), primary_key=True),
    Column("accession", String(32), ForeignKey("filings.accession", ondelete="CASCADE"), nullable=False),
    Column("section_key", String(64), nullable=False),
    Column("item", String(8)),
    Column("title", Text),
    Column("ordinal", Integer, nullable=False),
    Column("text", Text, nullable=False),
    Column("token_count", Integer),
    Index("ix_sections_acc_key", "accession", "section_key"),
)

chunks = Table(
    "chunks",
    metadata,
    Column("id", String(80), primary_key=True),
    Column("accession", String(32), ForeignKey("filings.accession", ondelete="CASCADE"), nullable=False),
    Column("cik", BigInteger, nullable=False),
    Column("ticker", String(16), nullable=False),
    Column("company_name", String(255)),
    Column("form", String(16), nullable=False),
    Column("fiscal_year", Integer),
    Column("fiscal_period", String(8)),
    Column("filing_date", Date),
    Column("section_key", String(64), nullable=False),
    Column("section_title", Text),
    Column("chunk_index", Integer, nullable=False),
    Column("context_header", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("token_count", Integer, nullable=False),
    Column("has_table", Boolean, nullable=False, default=False),
    Column("content_sha256", String(64), nullable=False),
    Column("injection_flags", JSON),
    Column("source_url", Text),
    Index("ix_chunks_filter", "ticker", "fiscal_year", "form", "section_key"),
    Index("ix_chunks_accession", "accession"),
)


def _embeddings_table(dim: int) -> Table:
    return Table(
        "chunk_embeddings",
        metadata,
        Column("chunk_id", String(80), ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True),
        Column("model", String(128), primary_key=True),
        Column("embedding", EmbeddingType(dim), nullable=False),
        extend_existing=True,
    )


chunk_embeddings = _embeddings_table(EMBEDDING_DIM)

financial_facts = Table(
    "financial_facts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("cik", BigInteger, nullable=False),
    Column("ticker", String(16), nullable=False),
    Column("taxonomy", String(16), nullable=False),
    Column("concept", String(255), nullable=False),
    Column("label", Text),
    Column("unit", String(32), nullable=False),
    Column("value", DecimalType(), nullable=False),
    Column("period_start", Date),
    Column("period_end", Date, nullable=False),
    Column("period_kind", String(16), nullable=False),
    Column("duration_days", Integer),
    Column("fiscal_year", Integer, nullable=False),
    Column("fiscal_period", String(8), nullable=False),
    Column("accession", String(32), nullable=False),
    Column("form", String(16), nullable=False),
    Column("filed_date", Date, nullable=False),
    Column("filing_fy", Integer),
    Column("filing_fp", String(8)),
    Column("frame", String(16)),
    Column("is_amendment", Boolean, nullable=False, default=False),
    UniqueConstraint("cik", "taxonomy", "concept", "unit", "period_start", "period_end", "accession", name="uq_fact_obs"),
    Index("ix_facts_lookup", "ticker", "concept", "fiscal_year", "period_kind"),
)

ingestion_runs = Table(
    "ingestion_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("started_at", DateTime(timezone=True), server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    Column("status", String(16), nullable=False, default="running"),
    Column("params", JSON),
    Column("stats", JSON),
    Column("error", Text),
)

# Read-only analytics surface for the SQL tool. The agent never sees base tables.
VIEW_DEFINITIONS = {
    "v_companies": "SELECT cik, ticker, name, sic, sic_description, fiscal_year_end FROM companies",
    "v_filings": (
        "SELECT accession, ticker, form, filing_date, report_date, fiscal_year, fiscal_period, "
        "is_amendment, source_url FROM filings"
    ),
    "v_financial_facts": (
        "SELECT ticker, taxonomy, concept, label, unit, value, period_start, period_end, period_kind, "
        "fiscal_year, fiscal_period, accession, form, filed_date, is_amendment FROM financial_facts"
    ),
}
READONLY_VIEWS = tuple(VIEW_DEFINITIONS)


def _sqlite_pragmas(dbapi_conn, _record):  # type: ignore[no-untyped-def]
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA journal_mode=WAL")
    cur.close()


def make_engine(
    url: str,
    *,
    readonly: bool = False,
    statement_timeout_ms: int | None = None,
    set_role: str | None = None,
    prepared_statements: bool = True,
    null_pool: bool = False,
) -> Engine:
    """Create an engine.

    ``readonly=True`` gives defense in depth for the SQL tool: on SQLite the file is opened
    read-only *and* ``query_only`` is set; on PostgreSQL every transaction is ``READ ONLY``,
    has a ``statement_timeout`` and (optionally) drops privileges with ``SET LOCAL ROLE`` to a
    role that can only read the ``v_*`` views.
    """
    if url.startswith("sqlite"):
        if readonly:
            path = url.split("sqlite:///", 1)[1]
            ro_url = f"sqlite:///file:{Path(path).as_posix()}?mode=ro&uri=true"
            engine = create_engine(ro_url, future=True)

            @event.listens_for(engine, "connect")
            def _ro(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
                dbapi_conn.execute("PRAGMA query_only=ON")

            return engine
        if url != "sqlite://" and ":memory:" not in url:
            Path(url.split("sqlite:///", 1)[1]).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, future=True)
        event.listen(engine, "connect", _sqlite_pragmas)
        return engine

    connect_args = {} if prepared_statements else {"prepare_threshold": None}
    pool_kwargs: dict = {"poolclass": NullPool} if null_pool else {"pool_pre_ping": True}
    engine = create_engine(url, future=True, connect_args=connect_args, **pool_kwargs)
    if readonly:
        if set_role and not _IDENT_RE.match(set_role):
            raise ValueError(f"invalid role name {set_role!r}")
        timeout = int(statement_timeout_ms or 0)

        @event.listens_for(engine, "begin")
        def _ro_txn(conn):  # type: ignore[no-untyped-def]
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            if timeout:
                conn.exec_driver_sql(f"SET LOCAL statement_timeout = {timeout}")
            if set_role:
                conn.exec_driver_sql(f"SET LOCAL ROLE {set_role}")

    return engine


def init_schema(engine: Engine, settings: Settings) -> None:
    """Create extensions, tables, indexes and read-only views (idempotent)."""
    global chunk_embeddings
    chunk_embeddings = _embeddings_table(settings.embedding_dim)
    is_pg = engine.dialect.name == "postgresql"
    with engine.begin() as conn:
        if is_pg:
            conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        metadata.create_all(conn)
        for name, body in VIEW_DEFINITIONS.items():
            if is_pg:
                conn.exec_driver_sql(f"CREATE OR REPLACE VIEW {name} AS {body}")
            else:
                conn.exec_driver_sql(f"DROP VIEW IF EXISTS {name}")
                conn.exec_driver_sql(f"CREATE VIEW {name} AS {body}")
        if is_pg:
            conn.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_chunk_embeddings_hnsw ON chunk_embeddings USING hnsw (embedding vector_cosine_ops)"
            )
    log.info("schema_ready", extra={"dialect": engine.dialect.name, "embedding_dim": settings.embedding_dim})


def ensure_readonly_role(engine: Engine, role: str = "finintel_reader", password: str | None = None) -> None:
    """Create (or refresh) a role that can only SELECT the analytics views (PostgreSQL)."""
    if engine.dialect.name != "postgresql":
        return
    if not _IDENT_RE.match(role):
        raise ValueError(f"invalid role name {role!r}")
    with engine.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).scalar()
        if not exists:
            if password:
                # Utility statements cannot take bind parameters; quote the literal safely.
                pw = password.replace("'", "''")
                conn.exec_driver_sql(f"CREATE ROLE {role} LOGIN PASSWORD '{pw}'")
            else:
                conn.exec_driver_sql(f"CREATE ROLE {role} NOLOGIN")
        conn.exec_driver_sql(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}")
        conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {role}")
        for view in READONLY_VIEWS:
            conn.exec_driver_sql(f"GRANT SELECT ON {view} TO {role}")
        conn.exec_driver_sql(f"ALTER ROLE {role} SET default_transaction_read_only = on")


def embedding_table() -> Table:
    return chunk_embeddings


__all__ = [
    "Float",
    "chunk_embeddings",
    "chunks",
    "companies",
    "embedding_table",
    "ensure_readonly_role",
    "filings",
    "financial_facts",
    "ingestion_runs",
    "init_schema",
    "make_engine",
    "metadata",
    "sections",
]
