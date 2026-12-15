"""Evaluation runner: systems A-F, ablations, retrieval benchmark, verifier benchmark.

Everything written to ``results/<run>/`` is produced by this module from actual runs:
per-question JSONL, CSV/JSON summaries with bootstrap CIs, plots and a markdown report.
"""

from __future__ import annotations

import contextlib
import copy
import datetime as dt
import hashlib
import json
import platform
import random
import re
import time
from collections import defaultdict
from dataclasses import dataclass
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any

from finintel.agent.planner import AgentOptions
from finintel.agent.schemas import AnswerResponse, Claim
from finintel.agent.verifier import Verifier
from finintel.evaluation.dataset import EvalItem, relevance_grade
from finintel.evaluation.metrics import (
    answer_correct,
    bootstrap_ci,
    hit_at_k,
    mrr,
    ndcg_at_k,
    paired_bootstrap_diff,
    percentile,
    recall_at_k,
    score_values,
    values_stated,
)
from finintel.evaluation.systems import build_system
from finintel.llm.providers import LLM
from finintel.logging_utils import get_logger
from finintel.processing.text import normalize_whitespace

log = get_logger(__name__)


@dataclass(frozen=True)
class Config:
    name: str
    system: str
    description: str
    options: AgentOptions | None = None


MAIN_CONFIGS = [
    Config("A_direct_llm", "direct_llm", "Direct LLM, no retrieval"),
    Config("B_rag_dense", "rag_dense", "Dense-vector RAG"),
    Config("C_rag_bm25", "rag_bm25", "BM25 RAG"),
    Config("D_rag_hybrid", "rag_hybrid", "Hybrid BM25+dense (RRF) RAG"),
    Config("E_rag_hybrid_rerank", "rag_hybrid_rerank", "Hybrid + rerank RAG"),
    Config("F_agent", "agent", "Agentic RAG with structured tools", AgentOptions()),
]
ABLATION_CONFIGS = [
    Config("F-no_sql_tools", "agent", "Agent without structured SQL/XBRL tools", AgentOptions(use_sql_tools=False)),
    Config("F-no_calculator", "agent", "Agent without the calculator tool", AgentOptions(use_calculator=False)),
    Config("F-no_verification", "agent", "Agent without citation verification", AgentOptions(verify_citations=False)),
    Config("F-dense_retrieval", "agent", "Agent with dense-only retrieval (no hybrid)", AgentOptions(retrieval_mode="dense")),
    Config("F-with_rerank", "agent", "Agent with cross-encoder reranking added", AgentOptions(retrieval_mode="hybrid_rerank")),
    Config(
        "F-no_sql_with_rerank",
        "agent",
        "Agent without SQL tools, with reranking",
        AgentOptions(use_sql_tools=False, retrieval_mode="hybrid_rerank"),
    ),
]
RETRIEVAL_MODES: list[tuple[str, str, dict]] = [
    ("dense", "dense", {}),
    ("bm25", "bm25", {}),
    ("hybrid_rrf", "hybrid", {}),
    ("hybrid_rrf_rerank", "hybrid_rerank", {}),
    ("hybrid_rrf_rerank_no_filters", "hybrid_rerank", {"infer_filters": False}),
    ("hybrid_rrf_rerank_no_rewrite", "hybrid_rerank", {"rewrite": False}),
]


def _tools_used(resp: AnswerResponse) -> set[str]:
    return {t.tool for t in resp.tool_calls if t.status == "ok"}


def _evidence_grades(runtime: Any, item: EvalItem, chunk_ids: list[str]) -> list[int]:
    by_id = runtime.retrieval.corpus.by_id
    return [relevance_grade(by_id[c], item.relevance) if c in by_id else 0 for c in chunk_ids]


def _llm_failed(resp: AnswerResponse) -> bool:
    """An LLM call failed (budget, refusal, bad output); the agent then used its rule-based path."""
    failed = any(k in t.detail for t in resp.trace for k in ("llm_planner_error", "llm_composer_error"))
    return failed or bool(resp.config.get("error"))


def answer_row(config: Config, item: EvalItem, resp: AnswerResponse, runtime: Any) -> dict:
    ev_ids = [e["chunk_id"] for e in resp.evidence]
    grades = _evidence_grades(runtime, item, ev_ids) if item.relevance.get("type") in ("numeric", "section") else []
    correct = answer_correct(item, resp, grades)
    vc, vt = score_values(resp, item.expected_values)
    ver = resp.verification or {}
    substantive = [c for c in resp.claims if c.kind != "interpretation"]
    with_cit = sum(1 for c in substantive if c.citation_ids)
    used = _tools_used(resp)
    return {
        "config": config.name,
        "system": config.system,
        "item_id": item.id,
        "category": item.category,
        "answerable": item.answerable,
        "correct": int(correct),
        "values_correct": vc,
        "values_total": vt,
        "values_stated": 0 if resp.abstained else values_stated(resp, item.expected_values),
        "llm_error": int(_llm_failed(resp)),
        "abstained": int(resp.abstained),
        "skipped": int(bool(resp.config.get("skipped"))),
        # Replayed LLM responses return instantly; add back the latency measured when they were recorded.
        "latency_ms": round(resp.latency_ms + float(resp.usage.get("replayed_latency_ms", 0) or 0), 2),
        "cost_usd": resp.cost_usd,
        "llm_input_tokens": int(resp.usage.get("input_tokens", 0) or 0),
        "llm_output_tokens": int(resp.usage.get("output_tokens", 0) or 0),
        "context_tokens": resp.estimated_context_tokens,
        "claims_total": len(substantive),
        "claims_with_citation": with_cit,
        "claims_unsupported": len(ver.get("unsupported", [])),
        "claims_removed": len(ver.get("removed_claims", [])),
        "citations_checked": int(ver.get("citations_checked", 0) or 0),
        "citations_valid": int(ver.get("citations_valid", 0) or 0),
        "tools_used": sorted(used),
        "tool_selection_ok": int(set(item.expected_tools) <= used)
        if (config.system == "agent" and item.expected_tools)
        else None,
        "evidence_relevant": int(any(g > 0 for g in grades)) if grades else None,
        "n_tool_calls": len(resp.tool_calls),
    }


def run_answers(
    runtime: Any, items: list[EvalItem], configs: list[Config], llm: LLM | None, progress: bool = True
) -> tuple[list[dict], dict[str, dict[str, AnswerResponse]]]:
    rows: list[dict] = []
    responses: dict[str, dict[str, AnswerResponse]] = defaultdict(dict)
    for cfg in configs:
        system = build_system(cfg.system, runtime, llm=llm, options=cfg.options)
        t0 = time.perf_counter()
        for item in items:
            try:
                resp = system.answer(item.question)
            except Exception as exc:  # a crash is a wrong answer, recorded, not fatal
                log.exception("system_error", extra={"config": cfg.name, "item": item.id})
                resp = AnswerResponse(
                    question=item.question,
                    system=cfg.system,
                    intent="error",
                    answer_markdown="",
                    abstained=True,
                    abstain_reason=f"error: {exc}",
                )
            responses[cfg.name][item.id] = resp
            rows.append(answer_row(cfg, item, resp, runtime))
        if progress:
            acc = sum(r["correct"] for r in rows if r["config"] == cfg.name) / max(len(items), 1)
            log.info(
                "config_done",
                extra={"config": cfg.name, "accuracy": round(acc, 3), "seconds": round(time.perf_counter() - t0, 1)},
            )
    return rows, responses


def run_retrieval(runtime: Any, items: list[EvalItem], k: int = 10) -> list[dict]:
    rows: list[dict] = []
    corpus = runtime.retrieval.corpus
    labeled = [i for i in items if i.relevance.get("type") in ("numeric", "section")]
    for item in labeled:
        all_grades = [relevance_grade(c, item.relevance) for c in corpus.chunks]
        n_rel = sum(1 for g in all_grades if g > 0)
        if n_rel == 0:
            continue
        for name, mode, kwargs in RETRIEVAL_MODES:
            t0 = time.perf_counter()
            res = runtime.retrieval.search(item.question, mode=mode, k=k, **kwargs)
            ms = (time.perf_counter() - t0) * 1000
            grades = [relevance_grade(r.chunk, item.relevance) for r in res.results]
            rows.append(
                {
                    "mode": name,
                    "item_id": item.id,
                    "category": item.category,
                    "n_relevant": n_rel,
                    "recall@5": recall_at_k(grades, n_rel, 5),
                    "recall@10": recall_at_k(grades, n_rel, 10),
                    "hit@1": hit_at_k(grades, 1),
                    "hit@5": hit_at_k(grades, 5),
                    "hit@10": hit_at_k(grades, 10),
                    "mrr": mrr(grades),
                    "ndcg@10": ndcg_at_k(grades, all_grades, 10),
                    "latency_ms": ms,
                }
            )
    return rows


# ----------------------------------------------------------------------------- verifier benchmark
def _perturb_number(text: str, rng: random.Random) -> str | None:
    m = list(re.finditer(r"\$(\d[\d,]*\.?\d*)([BM])|(\d+\.\d+)%", text))
    if not m:
        return None
    target = rng.choice(m)
    factor = rng.choice([0.5, 0.8, 0.9, 1.1, 1.25, 1.5])
    if target.group(1):
        v = float(target.group(1).replace(",", "")) * factor
        new = f"${v:,.2f}{target.group(2)}"
    else:
        v = float(target.group(3)) * factor
        new = f"{v:.2f}%"
    return text[: target.start()] + new + text[target.end() :]


def verifier_benchmark(runtime: Any, responses: dict[str, AnswerResponse], seed: int = 0) -> dict:
    """Inject known errors into verified agent answers and measure detection.

    Perturbations: numeric change (x0.5-x1.5), citation swapped to another fact, fabricated
    citation id, altered quote. Unperturbed claims are the false-positive control.
    """
    rng = random.Random(seed)
    verifier = Verifier(runtime.repo)
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "flagged": 0})
    for resp in responses.values():
        if resp.abstained or not resp.claims:
            continue
        chunk_texts = {
            f"doc:{e['chunk_id']}": runtime.retrieval.corpus.by_id[e["chunk_id"]].text
            for e in resp.evidence
            if e["chunk_id"] in runtime.retrieval.corpus.by_id
        }
        for c in resp.citations:
            if c.id.startswith("doc:section:"):
                acc = c.id.split(":")[2]
                chunk_texts[c.id] = runtime.repo.get_section_text(acc, "risk_factors") or ""
        fact_ids = [c.id for c in resp.citations if c.kind == "xbrl_fact"]
        for claim in resp.claims:
            if claim.kind == "interpretation":
                continue
            variants: list[tuple[str, Claim]] = [("control", claim)]
            num = _perturb_number(claim.text, rng)
            if num:
                variants.append(("numeric_change", Claim(text=num, citation_ids=claim.citation_ids, kind=claim.kind)))
            if claim.kind == "fact" and len(fact_ids) > 1 and claim.citation_ids:
                others = [f for f in fact_ids if f not in claim.citation_ids]
                if others:
                    variants.append(
                        ("wrong_citation", Claim(text=claim.text, citation_ids=[rng.choice(others)], kind=claim.kind))
                    )
            variants.append(("fabricated_citation", Claim(text=claim.text, citation_ids=["fact:999999999"], kind=claim.kind)))
            if claim.kind == "document":
                # Alter one word of the *filing text* (inside “...” when the claim frames a quote;
                # framing labels such as "New risk factor:" come from the diff tool, not the filing).
                m = re.search(r"“([^”]+)”", claim.text)
                start, end = (m.start(1), m.end(1)) if m else (0, len(claim.text))
                words = claim.text[start:end].split()
                if len(words) > 6:
                    i = rng.randrange(len(words))
                    words[i] = "never" if words[i].lower() != "never" else "always"
                    altered = claim.text[:start] + " ".join(words) + claim.text[end:]
                    variants.append(
                        (
                            "altered_quote",
                            Claim(text=altered, citation_ids=claim.citation_ids, kind=claim.kind, quote=claim.quote),
                        )
                    )
            for kind, v in variants:
                _, rep = verifier.verify([v], resp.citations, resp.calculations, chunk_texts, enabled=False)
                counts[kind]["n"] += 1
                counts[kind]["flagged"] += int(bool(rep.unsupported))
    out = {k: {**v, "rate": round(v["flagged"] / v["n"], 4) if v["n"] else None} for k, v in counts.items()}
    return out


# ----------------------------------------------------------------------------- summaries
def summarize_answers(rows: list[dict], configs: list[Config]) -> list[dict]:
    out = []
    for cfg in configs:
        rs = [r for r in rows if r["config"] == cfg.name]
        if not rs:
            continue
        if all(r["skipped"] for r in rs):
            out.append({"config": cfg.name, "description": cfg.description, "n": len(rs), "status": "not run (requires LLM)"})
            continue
        acc = [r["correct"] for r in rs]
        ans = [r for r in rs if r["answerable"]]
        unans = [r for r in rs if not r["answerable"]]
        num = [r for r in rs if r["values_total"] > 0]
        est, lo, hi = bootstrap_ci(acc)
        nest, nlo, nhi = bootstrap_ci([int(r["values_correct"] == r["values_total"]) for r in num])
        claims = sum(r["claims_total"] for r in rs)
        unsupported = sum(r["claims_unsupported"] for r in rs)
        with_cit = sum(r["claims_with_citation"] for r in rs)
        cit_checked = sum(r["citations_checked"] for r in rs)
        cit_valid = sum(r["citations_valid"] for r in rs)
        tsel = [r["tool_selection_ok"] for r in rs if r["tool_selection_ok"] is not None]
        lat = [r["latency_ms"] for r in rs]
        cost = sum(r["cost_usd"] for r in rs)
        correct_n = sum(acc)
        out.append(
            {
                "config": cfg.name,
                "description": cfg.description,
                "n": len(rs),
                "status": "ok",
                "accuracy": round(est, 4),
                "accuracy_ci_low": round(lo, 4),
                "accuracy_ci_high": round(hi, 4),
                "numeric_accuracy": round(nest, 4) if num else None,
                "numeric_ci_low": round(nlo, 4) if num else None,
                "numeric_ci_high": round(nhi, 4) if num else None,
                "numeric_n": len(num),
                "numeric_stated_in_text": round(sum(r["values_stated"] == r["values_total"] for r in num) / len(num), 4)
                if num
                else None,
                "llm_errors": sum(r["llm_error"] for r in rs),
                "value_level_accuracy": round(
                    sum(r["values_correct"] for r in num) / max(sum(r["values_total"] for r in num), 1), 4
                ),
                "appropriate_abstention_rate": round(sum(r["abstained"] for r in unans) / len(unans), 4) if unans else None,
                "false_abstention_rate": round(sum(r["abstained"] for r in ans) / len(ans), 4) if ans else None,
                "citation_completeness": round(with_cit / claims, 4) if claims else None,
                "citation_correctness": round(cit_valid / cit_checked, 4) if cit_checked else None,
                "unsupported_claim_rate": round(unsupported / claims, 4) if claims else None,
                "tool_selection_accuracy": round(sum(tsel) / len(tsel), 4) if tsel else None,
                "latency_p50_ms": round(percentile(lat, 0.5), 2),
                "latency_p95_ms": round(percentile(lat, 0.95), 2),
                "avg_context_tokens": round(sum(r["context_tokens"] for r in rs) / len(rs), 1),
                "llm_tokens_total": sum(r["llm_input_tokens"] + r["llm_output_tokens"] for r in rs),
                "cost_usd_total": round(cost, 6),
                "cost_per_successful_query_usd": round(cost / correct_n, 6) if correct_n else None,
            }
        )
    return out


def summarize_by_category(rows: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str], list[int]] = defaultdict(list)
    for r in rows:
        if r["skipped"]:
            continue
        groups[(r["config"], r["category"])].append(r["correct"])
    return [
        {"config": c, "category": k, "n": len(v), "accuracy": round(sum(v) / len(v), 4)} for (c, k), v in sorted(groups.items())
    ]


def summarize_retrieval(rows: list[dict]) -> list[dict]:
    out = []
    for name, _, _ in RETRIEVAL_MODES:
        rs = [r for r in rows if r["mode"] == name]
        if not rs:
            continue
        rec = {"mode": name, "n": len(rs)}
        for m in ("recall@5", "recall@10", "hit@5", "hit@10", "mrr", "ndcg@10"):
            est, lo, hi = bootstrap_ci([r[m] for r in rs])
            rec[m] = round(est, 4)
            rec[f"{m}_ci"] = f"[{lo:.3f}, {hi:.3f}]"
        rec["latency_p50_ms"] = round(percentile([r["latency_ms"] for r in rs], 0.5), 2)
        rec["latency_p95_ms"] = round(percentile([r["latency_ms"] for r in rs], 0.95), 2)
        out.append(rec)
    return out


def ablation_deltas(rows: list[dict], base: str, others: list[str]) -> list[dict]:
    by: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        by[r["config"]][r["item_id"]] = r
    out = []
    for o in others:
        ids = sorted(set(by[base]) & set(by[o]))
        if not ids:
            continue
        a = [by[o][i]["correct"] for i in ids]
        b = [by[base][i]["correct"] for i in ids]
        est, lo, hi = paired_bootstrap_diff(a, b)
        unsup_o = sum(by[o][i]["claims_unsupported"] for i in ids)
        claims_o = sum(by[o][i]["claims_total"] for i in ids)
        out.append(
            {
                "config": o,
                "vs": base,
                "n": len(ids),
                "accuracy": round(sum(a) / len(a), 4),
                "baseline_accuracy": round(sum(b) / len(b), 4),
                "delta": round(est, 4),
                "delta_ci_low": round(lo, 4),
                "delta_ci_high": round(hi, 4),
                "unsupported_claim_rate": round(unsup_o / claims_o, 4) if claims_o else None,
            }
        )
    return out


# ----------------------------------------------------------------------------- outputs
def _write_csv(path: Path, rows: list[dict]) -> None:
    import csv

    if not rows:
        path.write_text("")
        return
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in r.items()})


def make_plots(out: Path, summary: list[dict], retrieval: list[dict], ablations: list[dict]) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plots = out / "plots"
    plots.mkdir(parents=True, exist_ok=True)
    files = []
    ran = [s for s in summary if s.get("status") == "ok"]
    if ran:
        fig, ax = plt.subplots(figsize=(9, 4.2))
        names = [s["config"] for s in ran]
        vals = [s["accuracy"] for s in ran]
        err = [[s["accuracy"] - s["accuracy_ci_low"] for s in ran], [s["accuracy_ci_high"] - s["accuracy"] for s in ran]]
        ax.bar(names, vals, yerr=err, capsize=4, color="#4C72B0")
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("Answer accuracy (95% bootstrap CI)")
        ax.set_title("Answer accuracy by configuration")
        ax.tick_params(axis="x", rotation=30)
        for i, v in enumerate(vals):
            ax.text(i, v + 0.02, f"{v:.2f}", ha="center", fontsize=8)
        fig.tight_layout()
        fig.savefig(plots / "accuracy_by_config.png", dpi=130)
        plt.close(fig)
        files.append("plots/accuracy_by_config.png")

        fig, ax = plt.subplots(figsize=(9, 4.2))
        p50 = [s["latency_p50_ms"] for s in ran]
        p95 = [s["latency_p95_ms"] for s in ran]
        x = range(len(ran))
        ax.bar([i - 0.2 for i in x], p50, width=0.4, label="P50")
        ax.bar([i + 0.2 for i in x], p95, width=0.4, label="P95")
        ax.set_xticks(list(x), names, rotation=30)
        ax.set_ylabel("Latency (ms)")
        ax.set_title("End-to-end latency by configuration")
        ax.legend()
        fig.tight_layout()
        fig.savefig(plots / "latency_by_config.png", dpi=130)
        plt.close(fig)
        files.append("plots/latency_by_config.png")
    if retrieval:
        metrics = ["recall@5", "recall@10", "mrr", "ndcg@10"]
        fig, ax = plt.subplots(figsize=(10, 4.5))
        width = 0.8 / len(retrieval)
        for j, r in enumerate(retrieval):
            ax.bar([i + j * width for i in range(len(metrics))], [r[m] for m in metrics], width=width, label=r["mode"])
        ax.set_xticks([i + 0.4 - width / 2 for i in range(len(metrics))], metrics)
        ax.set_ylim(0, 1.05)
        ax.set_title("Retrieval quality by mode (k=10)")
        ax.legend(fontsize=7, ncol=2)
        fig.tight_layout()
        fig.savefig(plots / "retrieval_by_mode.png", dpi=130)
        plt.close(fig)
        files.append("plots/retrieval_by_mode.png")
    if ablations:
        fig, ax = plt.subplots(figsize=(9, 4))
        names = [a["config"] for a in ablations]
        d = [a["delta"] for a in ablations]
        err = [[a["delta"] - a["delta_ci_low"] for a in ablations], [a["delta_ci_high"] - a["delta"] for a in ablations]]
        ax.barh(names, d, xerr=err, capsize=4, color=["#C44E52" if v < 0 else "#55A868" for v in d])
        ax.axvline(0, color="black", lw=0.8)
        ax.set_xlabel("Accuracy change vs full agent (paired bootstrap 95% CI)")
        ax.set_title("Ablations")
        fig.tight_layout()
        fig.savefig(plots / "ablations.png", dpi=130)
        plt.close(fig)
        files.append("plots/ablations.png")
    return files


def _fmt(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.3f}"
    return str(v)


def write_report(
    out: Path,
    meta: dict,
    summary: list[dict],
    by_cat: list[dict],
    retrieval: list[dict],
    ablations: list[dict],
    verifier: dict,
    plots: list[str],
) -> None:
    L = [
        f"# Evaluation results — {meta['run_name']}",
        "",
        f"_Generated {meta['generated_at']} by `finintel evaluate`. Dataset: `{meta['dataset']}` "
        f"({meta['n_items']} questions, sha256 {meta['dataset_sha256'][:12]}). LLM: {meta['llm']}. "
        f"Embeddings: {meta['embedding_model']}. Reranker: {meta['reranker']}. "
        f"Code: {meta['code']['commit'] or 'unknown'}{' + local changes' if meta['code']['source_modified'] else ''}._",
        "",
    ]
    if meta.get("note"):
        L += [f"> {meta['note']}", ""]
    L += [
        "## Systems (same questions for every configuration)",
        "",
        "| Config | Accuracy [95% CI] | Numeric acc. | … stated in text | Abstain (unanswerable) | False abstain | Citation compl. | "
        "Citation correct. | Unsupported claims | Tool sel. | P50 ms | P95 ms | Ctx tokens | Cost/success |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in summary:
        if s.get("status") != "ok":
            L.append(f"| {s['config']} | {s['status']} | | | | | | | | | | | | |")
            continue
        L.append(
            f"| {s['config']} | {s['accuracy']:.3f} [{s['accuracy_ci_low']:.3f}, {s['accuracy_ci_high']:.3f}] | "
            f"{_fmt(s['numeric_accuracy'])} | {_fmt(s['numeric_stated_in_text'])} | {_fmt(s['appropriate_abstention_rate'])} | {_fmt(s['false_abstention_rate'])} | "
            f"{_fmt(s['citation_completeness'])} | {_fmt(s['citation_correctness'])} | {_fmt(s['unsupported_claim_rate'])} | "
            f"{_fmt(s['tool_selection_accuracy'])} | {s['latency_p50_ms']:.1f} | {s['latency_p95_ms']:.1f} | "
            f"{s['avg_context_tokens']:.0f} | {_fmt(s['cost_per_successful_query_usd'])} |"
        )
    errors = {s["config"]: s["llm_errors"] for s in summary if s.get("llm_errors")}
    if errors:
        L += ["", f"LLM calls that failed (the agent then used its rule-based path): {errors}"]
    L += ["", "## Accuracy by question category", ""]
    cats = sorted({r["category"] for r in by_cat})
    cfgs = list(dict.fromkeys(r["config"] for r in by_cat))
    L.append("| Config | " + " | ".join(cats) + " |")
    L.append("|---|" + "---|" * len(cats))
    lookup = {(r["config"], r["category"]): r for r in by_cat}
    for c in cfgs:
        L.append(
            f"| {c} | "
            + " | ".join(f"{lookup[(c, k)]['accuracy']:.2f} (n={lookup[(c, k)]['n']})" if (c, k) in lookup else "—" for k in cats)
            + " |"
        )
    if retrieval:
        L += [
            "",
            "## Retrieval (k = 10, rule-based relevance labels)",
            "",
            "| Mode | n | Recall@5 | Recall@10 | Hit@5 | MRR | nDCG@10 | P50 ms |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in retrieval:
            L.append(
                f"| {r['mode']} | {r['n']} | {r['recall@5']:.3f} {r['recall@5_ci']} | {r['recall@10']:.3f} | "
                f"{r['hit@5']:.3f} | {r['mrr']:.3f} {r['mrr_ci']} | {r['ndcg@10']:.3f} | {r['latency_p50_ms']:.1f} |"
            )
    if ablations:
        L += [
            "",
            "## Ablations (paired bootstrap vs. full agent)",
            "",
            "| Config | Accuracy | Full agent | Δ [95% CI] | Unsupported claims |",
            "|---|---|---|---|---|",
        ]
        for a in ablations:
            L.append(
                f"| {a['config']} | {a['accuracy']:.3f} | {a['baseline_accuracy']:.3f} | {a['delta']:+.3f} "
                f"[{a['delta_ci_low']:+.3f}, {a['delta_ci_high']:+.3f}] | {_fmt(a['unsupported_claim_rate'])} |"
            )
    if verifier:
        L += [
            "",
            "## Citation verifier: detection of injected errors",
            "",
            "| Perturbation | n | Flagged | Rate |",
            "|---|---|---|---|",
        ]
        for k, v in sorted(verifier.items()):
            L.append(f"| {k} | {v['n']} | {v['flagged']} | {_fmt(v['rate'])} |")
        L.append("")
        L.append("`control` = unmodified verified claims (the rate is the false-positive rate).")
    if plots:
        L += ["", "## Plots", ""] + [f"![{p}]({p})" for p in plots]
    (out / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def _git_state() -> dict:
    """Commit the results were produced from, and whether tracked source files had local changes."""
    import subprocess

    def run(*args: str) -> str:
        return subprocess.run(["git", *args], capture_output=True, text=True, timeout=10, check=True).stdout.strip()

    try:
        return {"commit": run("rev-parse", "--short", "HEAD"), "source_modified": bool(run("status", "--porcelain", "--", "src"))}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "source_modified": None}


def _versions() -> dict:
    out = {"python": platform.python_version()}
    for pkg in ("langgraph", "fastapi", "sqlalchemy", "fastembed", "numpy", "sqlglot", "anthropic"):
        with contextlib.suppress(importlib_metadata.PackageNotFoundError):
            out[pkg] = importlib_metadata.version(pkg)
    return out


def run_evaluation(
    runtime: Any,
    items: list[EvalItem],
    out: Path,
    *,
    run_name: str,
    llm: LLM | None,
    dataset_path: Path,
    include_ablations: bool = True,
    note: str | None = None,
    config_names: list[str] | None = None,
    include_retrieval: bool = True,
) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    configs = MAIN_CONFIGS + (ABLATION_CONFIGS if include_ablations else [])
    if config_names:
        unknown = set(config_names) - {c.name for c in MAIN_CONFIGS + ABLATION_CONFIGS}
        if unknown:
            raise ValueError(f"unknown configs {sorted(unknown)}")
        configs = [c for c in MAIN_CONFIGS + ABLATION_CONFIGS if c.name in config_names]
    rows, responses = run_answers(runtime, items, configs, llm)
    retrieval_rows = run_retrieval(runtime, items) if include_retrieval else []
    summary = summarize_answers(rows, configs)
    by_cat = summarize_by_category(rows)
    retrieval = summarize_retrieval(retrieval_rows)
    present = {c.name for c in configs}
    others = [c.name for c in ABLATION_CONFIGS] + ["E_rag_hybrid_rerank"]
    abl = ablation_deltas(rows, "F_agent", [o for o in others if o in present]) if "F_agent" in present else []
    verifier = verifier_benchmark(runtime, responses.get("F_agent", {}))
    plots = make_plots(out, summary, retrieval, abl)
    meta = {
        "run_name": run_name,
        "generated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "dataset": str(dataset_path).replace("\\", "/"),
        "n_items": len(items),
        "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest() if dataset_path.exists() else "",
        "llm": getattr(llm, "model", None) or "none (deterministic mode)",
        "embedding_model": runtime.retrieval.embedder.name,
        "reranker": runtime.retrieval.reranker.name,
        "corpus": runtime.repo.stats(),
        "code": _git_state(),
        "versions": _versions(),
        "seconds": round(time.perf_counter() - started, 1),
        "note": note,
    }
    (out / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    _write_csv(out / "summary.csv", summary)
    _write_csv(out / "by_category.csv", by_cat)
    _write_csv(out / "retrieval.csv", retrieval_rows)
    _write_csv(out / "retrieval_summary.csv", retrieval)
    _write_csv(out / "ablations.csv", abl)
    (out / "verifier_benchmark.json").write_text(json.dumps(verifier, indent=2), encoding="utf-8")
    (out / "summary.json").write_text(
        json.dumps(
            {"meta": meta, "systems": summary, "retrieval": retrieval, "ablations": abl, "verifier": verifier},
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    # Keep a few full answers for inspection.
    samples: dict[str, list[dict]] = {}
    for cfg in ("F_agent", "E_rag_hybrid_rerank"):
        for item in items[:: max(1, len(items) // 8)]:
            r = responses.get(cfg, {}).get(item.id)
            if r is not None:
                samples.setdefault(cfg, []).append(
                    {"question": item.question, "answer": normalize_whitespace(r.answer_markdown)[:1500]}
                )
    (out / "sample_answers.json").write_text(json.dumps(samples, indent=2), encoding="utf-8")
    write_report(out, meta, summary, by_cat, retrieval, abl, verifier, plots)
    return {"meta": meta, "summary": summary, "retrieval": retrieval, "ablations": abl, "verifier": verifier}


__all__ = ["ABLATION_CONFIGS", "MAIN_CONFIGS", "copy", "run_evaluation"]
