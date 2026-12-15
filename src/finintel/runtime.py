"""Composition root: builds and wires all long-lived components once per process."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.engine import Engine

from finintel.agent.graph import AgentService, ConversationStore
from finintel.agent.tools import ToolRegistry
from finintel.config import Settings
from finintel.embeddings.providers import Embedder, get_embedder
from finintel.financial.facts_service import FactsService
from finintel.ingestion.pipeline import IngestionPipeline, IngestionStats
from finintel.ingestion.sec_client import SECClient
from finintel.llm.providers import LLM, get_llm
from finintel.logging_utils import get_logger
from finintel.retrieval.pipeline import RetrievalService
from finintel.retrieval.retrievers import Reranker
from finintel.storage.db import ensure_readonly_role, init_schema, make_engine
from finintel.storage.repository import Repository

log = get_logger(__name__)
READONLY_ROLE = "finintel_reader"


def open_database(settings: Settings) -> tuple[Engine, Repository]:
    engine = make_engine(
        settings.database_url, prepared_statements=settings.db_prepared_statements, null_pool=settings.db_null_pool
    )
    init_schema(engine, settings)
    if engine.dialect.name == "postgresql":
        ensure_readonly_role(engine, READONLY_ROLE)
    return engine, Repository(engine, settings.db_insert_batch_size)


def readonly_engine_for(settings: Settings, engine: Engine) -> Engine:
    if settings.database_readonly_url:
        return make_engine(
            settings.database_readonly_url,
            readonly=True,
            statement_timeout_ms=settings.sql_statement_timeout_ms,
            prepared_statements=settings.db_prepared_statements,
            null_pool=settings.db_null_pool,
        )
    if engine.dialect.name == "postgresql":
        # Same DSN, but every transaction is READ ONLY and runs as the SELECT-only role.
        return make_engine(
            settings.database_url,
            readonly=True,
            statement_timeout_ms=settings.sql_statement_timeout_ms,
            set_role=READONLY_ROLE,
            prepared_statements=settings.db_prepared_statements,
            null_pool=settings.db_null_pool,
        )
    return make_engine(settings.database_url, readonly=True)


def index_embeddings(repo: Repository, embedder: Embedder, batch_size: int = 64) -> int:
    missing = repo.chunk_ids_missing_embedding(embedder.name)
    if not missing:
        return 0
    total = 0
    for i in range(0, len(missing), batch_size * 8):
        ids = missing[i : i + batch_size * 8]
        chunks = repo.load_chunks(ids)
        vecs = embedder.embed_documents([c.indexed_text for c in chunks])
        total += repo.save_embeddings(embedder.name, zip([c.id for c in chunks], vecs, strict=True))
        log.info("embedded", extra={"done": total, "remaining": len(missing) - total, "model": embedder.name})
    return total


@dataclass
class Runtime:
    settings: Settings
    engine: Engine
    readonly_engine: Engine
    repo: Repository
    retrieval: RetrievalService
    facts: FactsService
    tools: ToolRegistry
    agent: AgentService
    llm: LLM | None
    conversations: ConversationStore

    def refresh(self) -> None:
        """Rebuild in-memory indexes after new ingestion."""
        self.retrieval = RetrievalService(
            self.settings, self.repo, embedder=self.retrieval.embedder, reranker=self.retrieval._reranker
        )
        self.tools = ToolRegistry(self.settings, self.repo, self.retrieval, self.facts, self.readonly_engine)
        self.agent = AgentService(self.settings, self.tools, self.llm, self.conversations)


def build_runtime(
    settings: Settings,
    *,
    llm: LLM | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    use_configured_llm: bool = True,
) -> Runtime:
    engine, repo = open_database(settings)
    ro = readonly_engine_for(settings, engine)
    emb = embedder or get_embedder(settings)
    retrieval = RetrievalService(settings, repo, embedder=emb, reranker=reranker)
    facts = FactsService(repo)
    tools = ToolRegistry(settings, repo, retrieval, facts, ro)
    if llm is None and use_configured_llm:
        llm = get_llm(settings)
    conversations = ConversationStore()
    agent = AgentService(settings, tools, llm, conversations)
    return Runtime(settings, engine, ro, repo, retrieval, facts, tools, agent, llm, conversations)


def ingest(
    settings: Settings,
    *,
    tickers: list[str] | None = None,
    force: bool = False,
    fixture_root: Path | None = None,
    embed: bool = True,
) -> IngestionStats:
    """Ingest filings (real SEC, or a fixture tree served at SEC URLs) and embed new chunks."""
    engine, repo = open_database(settings)
    transport = None
    cache_root = None
    if fixture_root is not None:
        from finintel.demo_data import FixtureTransport, write_fixture_tree

        if not (fixture_root / "company_tickers.json").exists():
            write_fixture_tree(fixture_root)
        transport = FixtureTransport(fixture_root)
        cache_root = fixture_root / ".http_cache"  # never mix fixture responses into the real SEC cache
        if not settings.sec_user_agent:
            settings = settings.model_copy(update={"sec_user_agent": "FinIntel-Fixtures fixtures@localhost"})
    with SECClient(settings, transport=transport, cache_root=cache_root) as sec:
        stats = IngestionPipeline(settings, repo, sec).run(tickers, force=force)
    if embed:
        n = index_embeddings(repo, get_embedder(settings), settings.embedding_batch_size)
        log.info("embedding_index_updated", extra={"new_embeddings": n})
    engine.dispose()
    return stats
