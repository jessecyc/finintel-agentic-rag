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


@app.command("rescan-security")
def rescan_security() -> None:
    """Re-run the prompt-injection scanner over stored chunks (after rule changes; no re-embedding)."""
    from finintel.runtime import open_database
    from finintel.security import injection_flags

    _, repo = open_database(_settings())
    changed: dict[str, list[str] | None] = {}
    total = flagged = 0
    for chunk in repo.load_chunks():
        total += 1
        new = injection_flags(chunk.text) or None
        flagged += bool(new)
        if (new or None) != (chunk.injection_flags or None):
            changed[chunk.id] = new
    repo.update_injection_flags(changed)
    typer.echo(json.dumps({"chunks": total, "flagged": flagged, "updated": len(changed)}))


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
def search(query: str, mode: str = "hybrid", k: int = 5) -> None:
    """Run retrieval only and print the ranked chunks with stage scores."""
    from finintel.runtime import build_runtime

    rt = build_runtime(_settings(), use_configured_llm=False)
    res = rt.retrieval.search(query, mode=mode, k=k)
    typer.echo(json.dumps(res.to_dict(max_chars=300), indent=2, default=str))


def _dataset_path(variant: str) -> Path:
    return Path(f"evaluations/datasets/finintel_qa_{variant}.jsonl")


@app.command("build-dataset")
def build_dataset(
    out: Annotated[
        Path | None, typer.Option(help="Output JSONL (default: evaluations/datasets/finintel_qa_<variant>.jsonl)")
    ] = None,
    variant: Annotated[
        str, typer.Option(help="dev (used while developing) | holdout (other wording, periods, pairings)")
    ] = "dev",
    seed: Annotated[int | None, typer.Option(help="Override the variant's seed")] = None,
    max_per_category: int = 12,
) -> None:
    """Generate the FinIntel-QA set from XBRL ground truth in the current database."""
    from finintel.evaluation.dataset import DatasetBuilder, save_dataset
    from finintel.financial.facts_service import FactsService
    from finintel.runtime import open_database

    _, repo = open_database(_settings())
    out = out or _dataset_path(variant)
    items = DatasetBuilder(repo, FactsService(repo), seed, variant).build(max_per_category)
    save_dataset(items, out)
    counts: dict[str, int] = {}
    for i in items:
        counts[i.category] = counts.get(i.category, 0) + 1
    typer.echo(json.dumps({"path": str(out), "n": len(items), "by_category": counts}, indent=2))


LLM_CONFIGS = ["A_direct_llm", "D_rag_hybrid", "F_agent", "F-no_verification"]


def _replay(llm, settings, name: str):  # type: ignore[no-untyped-def]
    """Record/replay Claude responses per run so paired ablations share the same model output."""
    from finintel.llm.providers import ReplayLLM

    return ReplayLLM(llm, settings.data_dir / "llm_replay" / name, settings.llm_effort) if llm is not None else None


@app.command()
def evaluate(
    dataset: Annotated[Path, typer.Option(help="Dataset JSONL")] = Path("evaluations/datasets/finintel_qa_dev.jsonl"),
    out: Annotated[Path | None, typer.Option(help="Output directory")] = None,
    run_name: Annotated[str, typer.Option(help="Name for this run")] = "latest",
    ablations: Annotated[bool, typer.Option(help="Include ablation configurations")] = True,
    financebench: Annotated[Path | None, typer.Option(help="FinanceBench JSONL to add (filtered to corpus)")] = None,
    note: Annotated[str | None, typer.Option(help="Note written into the report header")] = None,
    configs: Annotated[str | None, typer.Option(help="Comma-separated config names, e.g. A_direct_llm,F_agent")] = None,
    limit: Annotated[int | None, typer.Option(help="Stratified sample of N questions (cost control)")] = None,
    retrieval: Annotated[bool, typer.Option(help="Run the retrieval benchmark")] = True,
) -> None:
    """Run systems A-F (+ ablations), retrieval and verifier benchmarks; write results/."""
    from finintel.evaluation.dataset import load_dataset, load_financebench, stratified_sample
    from finintel.evaluation.runner import run_evaluation
    from finintel.runtime import build_runtime

    s = _settings()
    rt = build_runtime(s)
    rt.llm = _replay(rt.llm, s, run_name)
    items = load_dataset(dataset)
    if limit:
        items = stratified_sample(items, limit, seed=2)
    if financebench is not None:
        companies = {c["ticker"]: c["name"] for c in rt.repo.list_companies()}
        items += load_financebench(financebench, companies)
    out = out or Path("results") / run_name
    res = run_evaluation(
        rt,
        items,
        out,
        run_name=run_name,
        llm=rt.llm,
        dataset_path=dataset,
        include_ablations=ablations,
        note=note,
        config_names=[c.strip() for c in configs.split(",")] if configs else None,
        include_retrieval=retrieval,
    )
    typer.echo((out / "report.md").read_text(encoding="utf-8"))
    typer.echo(f"\nWrote {out} in {res['meta']['seconds']} s")


@app.command()
def doctor() -> None:
    """Check configuration and environment. Prints only yes/no, never secret values."""
    import platform
    import shutil

    from finintel import __version__
    from finintel.llm.providers import SpendLedger

    s = _settings()
    checks: list[tuple[str, bool, str]] = []
    env = Path(".env")
    checks.append((".env file present", env.exists(), str(env.resolve())))
    ua = s.sec_user_agent
    checks.append(("SEC_USER_AGENT set with a contact email", bool(ua) and "@" in ua, "required for real SEC downloads"))
    checks.append(
        (
            "SEC_USER_AGENT is not a placeholder",
            bool(ua) and not s.sec_user_agent_is_placeholder(),
            "example.com/example.org addresses are treated as placeholders",
        )
    )
    key = s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else ""
    checks.append(("ANTHROPIC_API_KEY present", len(key) > 20, "needed only for paid Claude runs"))
    ledger = SpendLedger(s.max_cost_usd_total, path=s.data_dir / "llm_spend.json")
    checks.append(
        (
            "Claude spend within cap",
            ledger.spent_usd <= s.max_cost_usd_total,
            f"spent ${ledger.spent_usd:.4f} of ${s.max_cost_usd_total:.2f} (data/llm_spend.json)",
        )
    )
    try:
        from finintel.runtime import open_database

        engine, repo = open_database(s)
        st = repo.stats()
        checks.append(("database reachable", True, f"{engine.dialect.name}: {st}"))
    except Exception as exc:  # report, keep going
        checks.append(("database reachable", False, type(exc).__name__))
    models = s.model_cache_dir or Path("data/models")
    checks.append(("local model cache", models.exists() and any(models.iterdir()), str(models)))
    checks.append(("Node.js (PGlite tests)", shutil.which("node") is not None, "optional"))
    checks.append(("Docker", shutil.which("docker") is not None, "optional: docker compose stack"))
    typer.echo(f"FinIntel {__version__} · Python {platform.python_version()}")
    for name, ok, note in checks:
        typer.echo(f"  [{'ok' if ok else '--'}] {name:<42} {note}")


@app.command("llm-check")
def llm_check() -> None:
    """One small structured-output call to Claude (opt-in; costs well under $0.01)."""
    from pydantic import BaseModel

    from finintel.llm.providers import get_llm

    class Ping(BaseModel):
        ok: bool
        model_family: str

    s = _settings(llm_provider="anthropic")
    llm = get_llm(s)
    assert llm is not None
    out, usage = llm.complete_json(
        system="Reply with JSON only.", prompt="Set ok=true and model_family to your model family.", schema=Ping, max_tokens=1000
    )
    typer.echo(
        json.dumps(
            {
                "ok": out.ok,
                "model": usage.model,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cost_usd": round(usage.cost_usd, 6),
                "refusal_fallback_beta": getattr(llm, "use_fallbacks", None),
            }
        )
    )


@app.command("real-run")
def real_run(
    run_name: Annotated[str, typer.Option(help="Results directory name")] = "real_dev",
    variant: Annotated[str, typer.Option(help="Question set: dev | holdout")] = "dev",
    llm: Annotated[bool, typer.Option(help="Also run the paid Claude configurations (capped)")] = True,
    llm_questions: Annotated[int, typer.Option(help="Max questions for the Claude run (stratified)")] = 30,
    skip_ingest: Annotated[bool, typer.Option(help="Reuse the already-ingested database")] = False,
    fixtures: Annotated[Path | None, typer.Option(help="Use the synthetic corpus instead of SEC (pipeline test)")] = None,
    benchmark: Annotated[bool, typer.Option(help="Run latency benchmarks at the end")] = True,
) -> None:
    """End-to-end real-data run: ingest -> dataset -> deterministic eval -> (Claude eval) -> benchmarks."""
    import subprocess

    from finintel.evaluation.dataset import DatasetBuilder, load_dataset, save_dataset, stratified_sample
    from finintel.evaluation.runner import run_evaluation
    from finintel.llm.providers import SpendLedger, get_llm
    from finintel.runtime import build_runtime
    from finintel.runtime import ingest as do_ingest

    s = _settings()
    if fixtures is not None:
        s = s.model_copy(update={"tickers": ["ACME", "GLBX", "INIT"]})
        do_ingest(s, fixture_root=fixtures)
        skip_ingest = True
    if not skip_ingest:
        if not s.sec_user_agent or "@" not in s.sec_user_agent:
            raise typer.BadParameter("Set SEC_USER_AGENT in .env first (see `python -m finintel doctor`).")
        typer.echo("[1/5] ingesting SEC filings ...")
        stats = do_ingest(s)
        typer.echo(json.dumps({k: v for k, v in stats.to_dict().items() if k != "errors"}, default=str))
        if stats.errors:
            typer.echo(f"  {len(stats.errors)} error(s): {json.dumps(stats.errors[:5], default=str)}")
    typer.echo("[2/5] building FinIntel-QA from XBRL ground truth ...")
    rt = build_runtime(s, use_configured_llm=False)
    ds_path = _dataset_path(variant) if fixtures is None else Path("evaluations/datasets/fixtures_qa.jsonl")
    save_dataset(DatasetBuilder(rt.repo, rt.facts, variant=variant).build(), ds_path)
    items = load_dataset(ds_path)
    typer.echo(f"  {len(items)} questions")
    typer.echo("[3/5] deterministic evaluation (configs A-F + ablations) ...")
    run_evaluation(
        rt,
        items,
        Path("results") / run_name,
        run_name=run_name,
        llm=None,
        dataset_path=ds_path,
        note=f"{'Real SEC filings' if fixtures is None else 'Synthetic corpus'}; {variant} questions; "
        "deterministic mode (no LLM); local CPU models.",
    )
    if llm:
        key = s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else ""
        if len(key) < 20:
            typer.echo("[4/5] skipped Claude run: ANTHROPIC_API_KEY not set")
        else:
            ls = s.model_copy(update={"llm_provider": "anthropic", "allow_paid_apis": True})
            ledger = SpendLedger(ls.max_cost_usd_total, path=ls.data_dir / "llm_spend.json")
            remaining = ls.max_cost_usd_total - ledger.spent_usd
            # Pilot on 3 questions to measure real cost per question, then size the sample to the budget.
            client = _replay(get_llm(ls), ls, f"{run_name}_llm")
            rt_llm = build_runtime(ls, llm=client)
            # Nested samples (same seed): the pilot's answers are replayed in the full run, not bought twice.
            pilot = stratified_sample(items, 3, seed=2)
            before = SpendLedger(ls.max_cost_usd_total, path=ls.data_dir / "llm_spend.json").spent_usd
            run_evaluation(
                rt_llm,
                pilot,
                Path("results") / f"{run_name}_llm_pilot",
                run_name=f"{run_name}_llm_pilot",
                llm=client,
                dataset_path=ds_path,
                config_names=LLM_CONFIGS,
                include_retrieval=False,
                note="Pilot for cost sizing.",
            )
            spent_pilot = SpendLedger(ls.max_cost_usd_total, path=ls.data_dir / "llm_spend.json").spent_usd - before
            per_q = max(spent_pilot / 3, 1e-6)
            remaining = ls.max_cost_usd_total - (before + spent_pilot)
            n = int(min(llm_questions, 3 + 0.8 * remaining / per_q))
            typer.echo(
                f"[4/5] Claude run: pilot ${spent_pilot:.4f} (${per_q:.4f}/question); ${remaining:.2f} left -> {n} questions"
            )
            if n >= 5:
                sample = stratified_sample(items, n, seed=2)
                run_evaluation(
                    rt_llm,
                    sample,
                    Path("results") / f"{run_name}_llm",
                    run_name=f"{run_name}_llm",
                    llm=client,
                    dataset_path=ds_path,
                    config_names=LLM_CONFIGS,
                    include_retrieval=False,
                    note=f"Real SEC filings; {variant} questions; Claude {ls.llm_model} (effort {ls.llm_effort}); "
                    f"{n}-question stratified sample; spend capped at ${ls.max_cost_usd_total:.2f}.",
                )
    if benchmark:
        typer.echo("[5/5] latency benchmarks ...")
        subprocess.call([sys.executable, "benchmarks/run_benchmarks.py", "--name", run_name, "--repeats", "3"])
    typer.echo(f"Done. See results/{run_name}/report.md")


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
