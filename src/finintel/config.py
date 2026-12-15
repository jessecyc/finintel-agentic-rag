"""Central configuration.

All runtime configuration comes from environment variables (prefix ``FININTEL_``) or a
local ``.env`` file. Secrets (API keys, database passwords) are never hard-coded.
Components receive a ``Settings`` instance explicitly so tests can construct isolated
configurations without touching the process environment.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_TICKERS = ["AAPL", "MSFT", "NVDA", "AMD", "INTC", "QCOM", "AVGO", "TXN"]
PLACEHOLDER_USER_AGENT_DOMAINS = ("example.com", "example.org")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FININTEL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # ------------------------------------------------------------------ general
    env: Literal["dev", "test", "prod"] = "dev"
    data_dir: Path = Path("data")
    log_level: str = "INFO"
    log_json: bool = True

    # ------------------------------------------------------------------ database
    # SQLite is the zero-dependency fallback; production uses PostgreSQL + pgvector.
    database_url: str = "sqlite:///data/finintel.db"
    # Separate credentials for the SQL tool. On PostgreSQL this must be a role that only
    # has SELECT on the analytics views (see docker/initdb/01-roles.sql).
    database_readonly_url: str | None = None
    sql_statement_timeout_ms: int = 3000
    sql_max_rows: int = 200
    # Disable server-side prepared statements behind PgBouncer (transaction pooling) or PGlite.
    db_prepared_statements: bool = True
    # Open/close a connection per checkout (external pooler such as PgBouncer, or single-connection PGlite).
    db_null_pool: bool = False
    db_insert_batch_size: int = Field(default=500, ge=1, le=10000)

    # ------------------------------------------------------------------ SEC EDGAR
    sec_user_agent: str = Field(
        default="",
        validation_alias=AliasChoices("FININTEL_SEC_USER_AGENT", "SEC_USER_AGENT"),
        description="SEC fair-access identification: '<Org or name> <contact email>'.",
    )
    sec_max_requests_per_second: float = Field(default=5.0, gt=0, le=10.0)
    sec_timeout_seconds: float = 30.0
    sec_max_retries: int = 4
    sec_submissions_ttl_hours: float = 24.0
    sec_offline: bool = False  # serve only from cache; never touch the network

    tickers: Annotated[list[str], NoDecode] = Field(default_factory=lambda: list(DEFAULT_TICKERS))
    form_types: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["10-K"])
    fiscal_years_back: int = Field(default=3, ge=1, le=15)
    tenq_quarters_back: int = Field(default=2, ge=0, le=40)  # most recent 10-Qs to ingest when 10-Q is selected
    fiscal_year_min: int | None = None
    fiscal_year_max: int | None = None

    # ------------------------------------------------------------------ processing
    chunk_size_tokens: int = Field(default=350, ge=50, le=2000)
    chunk_overlap_tokens: int = Field(default=50, ge=0, le=500)
    min_chunk_tokens: int = Field(default=30, ge=1)

    # ------------------------------------------------------------------ embeddings / rerank
    embedding_provider: Literal["hash", "fastembed"] = "hash"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    embedding_batch_size: int = 64
    reranker_provider: Literal["none", "lexical", "cross_encoder"] = "lexical"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: Path | None = None

    # ------------------------------------------------------------------ retrieval
    retrieval_top_k: int = Field(default=8, ge=1, le=100)
    retrieval_candidate_k: int = Field(default=40, ge=1, le=500)
    rrf_k: int = Field(default=60, ge=1)
    query_rewrite: bool = True
    dedup_threshold: float = Field(default=0.85, ge=0.0, le=1.0)

    # ------------------------------------------------------------------ LLM
    llm_provider: Literal["mock", "anthropic"] = "mock"
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_max_output_tokens: int = 4000
    llm_timeout_seconds: float = 60.0
    llm_refusal_fallback: bool = True
    # Paid providers are refused unless explicitly enabled.
    allow_paid_apis: bool = False
    max_cost_usd_per_query: float = Field(default=0.25, ge=0)
    max_cost_usd_total: float = Field(default=5.0, ge=0)
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("FININTEL_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY")
    )

    # ------------------------------------------------------------------ agent budgets
    agent_max_steps: int = Field(default=12, ge=1, le=100)
    agent_max_tool_calls: int = Field(default=48, ge=1, le=200)
    agent_timeout_seconds: float = Field(default=60.0, gt=0)
    tool_timeout_seconds: float = Field(default=20.0, gt=0)
    tool_max_retries: int = Field(default=1, ge=0, le=5)

    # ------------------------------------------------------------------ API / caching
    cache_backend: Literal["none", "memory", "redis"] = "memory"
    cache_ttl_seconds: int = 3600
    redis_url: str = "redis://localhost:6379/0"
    rate_limit_per_minute: int = 60
    rate_limit_backend: Literal["memory", "redis"] = "memory"
    api_url: str = "http://localhost:8000"
    # Optional API keys (comma-separated). When set, /v1/* requires header X-API-Key.
    api_keys: Annotated[list[str], NoDecode] = Field(default_factory=list)
    max_question_chars: int = 2000

    # ------------------------------------------------------------------ observability
    otel_enabled: bool = False
    otel_exporter: Literal["console", "otlp", "none"] = "none"
    otel_endpoint: str = "http://localhost:4318/v1/traces"
    otel_service_name: str = "finintel"
    langfuse_public_key: str | None = Field(
        default=None, validation_alias=AliasChoices("FININTEL_LANGFUSE_PUBLIC_KEY", "LANGFUSE_PUBLIC_KEY")
    )
    langfuse_secret_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("FININTEL_LANGFUSE_SECRET_KEY", "LANGFUSE_SECRET_KEY")
    )
    langfuse_host: str = Field(
        default="https://cloud.langfuse.com",
        validation_alias=AliasChoices("FININTEL_LANGFUSE_HOST", "LANGFUSE_HOST"),
    )

    # ------------------------------------------------------------------ validators
    @field_validator("tickers", "form_types", "api_keys", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("tickers")
    @classmethod
    def _upper(cls, value: list[str]) -> list[str]:
        return [v.upper() for v in value]

    @field_validator("chunk_overlap_tokens")
    @classmethod
    def _overlap_lt_size(cls, value: int, info) -> int:  # type: ignore[no-untyped-def]
        size = info.data.get("chunk_size_tokens", 350)
        if value >= size:
            raise ValueError("chunk_overlap_tokens must be smaller than chunk_size_tokens")
        return value

    # ------------------------------------------------------------------ helpers
    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    def sec_user_agent_is_placeholder(self) -> bool:
        ua = self.sec_user_agent.lower()
        return (not ua) or "@" not in ua or any(d in ua for d in PLACEHOLDER_USER_AGENT_DOMAINS)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
