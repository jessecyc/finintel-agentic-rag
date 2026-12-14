"""Command-line interface: ``python -m finintel <command>`` (also installed as ``finintel``)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from finintel.config import Settings, get_settings
from finintel.logging_utils import configure_logging

app = typer.Typer(add_completion=False, help="FinIntel: agentic financial intelligence over SEC filings.")


def _settings(**overrides) -> Settings:  # type: ignore[no-untyped-def]
    s = get_settings()
    upd = {k: v for k, v in overrides.items() if v is not None}
    s = s.model_copy(update=upd) if upd else s
    configure_logging(s.log_level, s.log_json)
    return s


@app.command("init-db")
def init_db() -> None:
    """Create tables, indexes, read-only views (and the read-only role on PostgreSQL)."""
    from finintel.runtime import open_database

    s = _settings()
    engine, repo = open_database(s)
    typer.echo(json.dumps({"database": engine.dialect.name, **repo.stats()}))


@app.command()
def ingest(
    tickers: Annotated[str | None, typer.Option(help="Comma-separated tickers (default: FININTEL_TICKERS)")] = None,
    years_back: Annotated[int | None, typer.Option(help="Latest N fiscal years of filings")] = None,
    forms: Annotated[str | None, typer.Option(help="Comma-separated forms, e.g. 10-K,10-Q")] = None,
    fixtures: Annotated[Path | None, typer.Option(help="Ingest the synthetic offline corpus from/into this directory")] = None,
    force: Annotated[bool, typer.Option(help="Re-parse filings even if already ingested")] = False,
    embed: Annotated[bool, typer.Option(help="Compute embeddings for new chunks")] = True,
) -> None:
    """Download (or load fixtures), parse, chunk, store and embed filings + XBRL facts."""
    from finintel.runtime import ingest as do_ingest

    s = _settings(fiscal_years_back=years_back, form_types=[f.strip() for f in forms.split(",")] if forms else None)
    tick = [t.strip().upper() for t in tickers.split(",")] if tickers else None
    if fixtures is not None and tick is None:
        tick = ["ACME", "GLBX", "INIT"]
    stats = do_ingest(s, tickers=tick, force=force, fixture_root=fixtures, embed=embed)
    typer.echo(json.dumps(stats.to_dict(), indent=2, default=str))


@app.command()
def index() -> None:
    """Embed chunks that have no embedding for the configured model."""
    from finintel.embeddings.providers import get_embedder
    from finintel.runtime import index_embeddings, open_database

    s = _settings()
    _, repo = open_database(s)
    n = index_embeddings(repo, get_embedder(s), s.embedding_batch_size)
    typer.echo(json.dumps({"new_embeddings": n, **repo.stats()}))


@app.command()
def stats() -> None:
    """Show database contents."""
    from finintel.runtime import open_database

    _, repo = open_database(_settings())
    typer.echo(json.dumps(repo.stats(), indent=2))


@app.command()
def ask(
    question: str,
    system: Annotated[
        str, typer.Option(help="agent | rag_dense | rag_bm25 | rag_hybrid | rag_hybrid_rerank | direct_llm")
    ] = "agent",
    as_json: Annotated[bool, typer.Option("--json", help="Print the full JSON response")] = False,
) -> None:
    """Answer a question from the command line."""
    from finintel.evaluation.systems import build_system
    from finintel.runtime import build_runtime

    rt = build_runtime(_settings())
    resp = build_system(system, rt, llm=rt.llm).answer(question)
    if as_json:
        typer.echo(resp.model_dump_json(indent=2))
    else:
        typer.echo(resp.answer_markdown)
        typer.echo(
            f"\n[{resp.system} | intent={resp.intent} | {resp.latency_ms:.0f} ms | ${resp.cost_usd:.4f} | "
            f"verification passed={resp.verification.get('passed')}]"
        )


@app.command()
def search(query: str, mode: str = "hybrid_rerank", k: int = 5) -> None:
    """Run retrieval only and print the ranked chunks with stage scores."""
    from finintel.runtime import build_runtime

    rt = build_runtime(_settings(), use_configured_llm=False)
    res = rt.retrieval.search(query, mode=mode, k=k)
    typer.echo(json.dumps(res.to_dict(max_chars=300), indent=2, default=str))


@app.command("build-dataset")
def build_dataset(
    out: Annotated[Path, typer.Option(help="Output JSONL")] = Path("evaluations/datasets/finintel_qa.jsonl"),
    seed: int = 7,
    max_per_category: int = 12,
) -> None:
    """Generate the FinIntel-QA set from XBRL ground truth in the current database."""
    from finintel.evaluation.dataset import DatasetBuilder, save_dataset
    from finintel.financial.facts_service import FactsService
    from finintel.runtime import open_database

    _, repo = open_database(_settings())
    items = DatasetBuilder(repo, FactsService(repo), seed).build(max_per_category)
    save_dataset(items, out)
    counts: dict[str, int] = {}
    for i in items:
        counts[i.category] = counts.get(i.category, 0) + 1
    typer.echo(json.dumps({"path": str(out), "n": len(items), "by_category": counts}, indent=2))


@app.command()
def evaluate(
    dataset: Annotated[Path, typer.Option(help="Dataset JSONL")] = Path("evaluations/datasets/finintel_qa.jsonl"),
    out: Annotated[Path | None, typer.Option(help="Output directory")] = None,
    run_name: Annotated[str, typer.Option(help="Name for this run")] = "latest",
    ablations: Annotated[bool, typer.Option(help="Include ablation configurations")] = True,
    financebench: Annotated[Path | None, typer.Option(help="FinanceBench JSONL to add (filtered to corpus)")] = None,
    note: Annotated[str | None, typer.Option(help="Note written into the report header")] = None,
) -> None:
    """Run systems A-F (+ ablations), retrieval and verifier benchmarks; write results/."""
    from finintel.evaluation.dataset import load_dataset, load_financebench
    from finintel.evaluation.runner import run_evaluation
    from finintel.runtime import build_runtime

    s = _settings()
    rt = build_runtime(s)
    items = load_dataset(dataset)
    if financebench is not None:
        companies = {c["ticker"]: c["name"] for c in rt.repo.list_companies()}
        items += load_financebench(financebench, companies)
    out = out or Path("results") / run_name
    res = run_evaluation(
        rt, items, out, run_name=run_name, llm=rt.llm, dataset_path=dataset, include_ablations=ablations, note=note
    )
    typer.echo((out / "report.md").read_text(encoding="utf-8"))
    typer.echo(f"\nWrote {out} in {res['meta']['seconds']} s")


@app.command()
def serve(host: str = "0.0.0.0", port: int = 8000, reload: bool = False) -> None:
    """Start the FastAPI server."""
    import uvicorn

    _settings()
    uvicorn.run("finintel.api.app:app_factory", factory=True, host=host, port=port, reload=reload)


@app.command()
def ui(port: int = 8501, host: str = "localhost") -> None:
    """Start the Streamlit UI (expects the API at FININTEL_API_URL; falls back to in-process mode)."""
    import subprocess

    path = Path(__file__).parent / "ui" / "streamlit_app.py"
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(path),
        "--server.port",
        str(port),
        "--server.address",
        host,
        "--browser.gatherUsageStats",
        "false",
    ]
    raise typer.Exit(subprocess.call(cmd))


@app.command()
def demo(
    workdir: Annotated[Path, typer.Option(help="Where to put the demo DB and fixtures")] = Path("data/demo"),
) -> None:
    """Offline end-to-end demo on the synthetic corpus (no network, no API keys)."""
    from finintel.runtime import build_runtime
    from finintel.runtime import ingest as do_ingest

    workdir.mkdir(parents=True, exist_ok=True)
    s = _settings(
        database_url=f"sqlite:///{(workdir / 'demo.db').as_posix()}",
        embedding_provider="hash",
        reranker_provider="lexical",
        data_dir=workdir,
    )
    do_ingest(s, tickers=["ACME", "GLBX", "INIT"], fixture_root=workdir / "fixtures")
    rt = build_runtime(s, use_configured_llm=False)
    for q in [
        "Compare Acme and Initech revenue growth and gross margins over the past three fiscal years.",
        "Calculate Globex's free cash flow for fiscal year 2024 and explain the calculation.",
        "Identify the major changes in Acme's risk disclosures.",
        "What was Tesla's revenue in 2023?",
    ]:
        typer.echo("=" * 100 + f"\nQ: {q}\n")
        typer.echo(rt.agent.answer(q).answer_markdown)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    app()


if __name__ == "__main__":
    main()
