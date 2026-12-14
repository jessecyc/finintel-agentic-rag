"""Latency / throughput micro-benchmarks against the configured database.

Measures (all on the local machine, CPU only):
* BM25 index build time and dense-matrix load time
* retrieval latency per mode (P50/P95 over repeated queries)
* agent end-to-end latency per question type (deterministic mode)
* embedding throughput of the configured embedder
* API latency for /v1/query with and without the response cache (in-process TestClient)

Usage: python benchmarks/run_benchmarks.py --name local [--repeats 5]
Writes results/benchmarks/<name>/benchmarks.json and .md
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from finintel.config import get_settings
from finintel.evaluation.metrics import percentile
from finintel.logging_utils import configure_logging

RETRIEVAL_QUERIES = [
    "revenue fiscal year 2024",
    "gross margin compared with prior year",
    "risk factors export controls",
    "cash provided by operating activities",
    "competition and pricing pressure",
]


def _stats(ms: list[float]) -> dict:
    return {
        "n": len(ms),
        "p50_ms": round(percentile(ms, 0.5), 2),
        "p95_ms": round(percentile(ms, 0.95), 2),
        "mean_ms": round(sum(ms) / len(ms), 2) if ms else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="local")
    ap.add_argument("--repeats", type=int, default=5)
    args = ap.parse_args()
    settings = get_settings()
    configure_logging("WARNING", json_logs=False)

    from fastapi.testclient import TestClient

    from finintel.api.app import create_app
    from finintel.retrieval.base import ChunkCorpus
    from finintel.retrieval.retrievers import BM25Retriever
    from finintel.runtime import build_runtime

    out: dict = {
        "settings": {
            "database": settings.database_url.split(":")[0],
            "embedding": settings.embedding_provider,
            "reranker": settings.reranker_provider,
        },
        "machine": {"python": platform.python_version(), "platform": platform.platform(), "processor": platform.processor()},
    }
    t0 = time.perf_counter()
    rt = build_runtime(settings, use_configured_llm=False)
    out["runtime_build_s"] = round(time.perf_counter() - t0, 3)
    out["corpus"] = rt.repo.stats()

    t0 = time.perf_counter()
    BM25Retriever(ChunkCorpus(rt.retrieval.corpus.chunks))
    out["bm25_build_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    companies = [c["name"].split()[0] for c in rt.repo.list_companies()] or ["Acme"]
    retrieval: dict = {}
    for mode in ("bm25", "dense", "hybrid", "hybrid_rerank"):
        rt.retrieval.search(f"{companies[0]} revenue", mode=mode, k=8)  # warm-up (model load)
        ms = []
        for _ in range(args.repeats):
            for q in RETRIEVAL_QUERIES:
                for c in companies[:3]:
                    t0 = time.perf_counter()
                    rt.retrieval.search(f"{c} {q}", mode=mode, k=8)
                    ms.append((time.perf_counter() - t0) * 1000)
        retrieval[mode] = _stats(ms)
    out["retrieval_latency"] = retrieval

    c0 = companies[0]
    agent_qs = {
        "metric_lookup": f"What was {c0}'s revenue in its latest fiscal year?",
        "calculation": f"Calculate {c0}'s free cash flow and explain the calculation.",
        "comparison": f"Compare {' and '.join(companies[:2])} gross margins over the past three fiscal years.",
        "narrative": f"What does {c0} say about competition in its risk factors?",
        "risk_change": f"Identify the major changes in {c0}'s risk disclosures.",
    }
    agent: dict = {}
    for intent, q in agent_qs.items():
        ms = []
        for _ in range(args.repeats):
            t0 = time.perf_counter()
            rt.agent.answer(q)
            ms.append((time.perf_counter() - t0) * 1000)
        agent[intent] = _stats(ms)
    out["agent_latency"] = agent

    chunks = rt.retrieval.corpus.chunks[:128]
    if chunks:
        t0 = time.perf_counter()
        rt.retrieval.embedder.embed_documents([c.indexed_text for c in chunks])
        dt = time.perf_counter() - t0
        out["embedding_throughput_chunks_per_s"] = round(len(chunks) / dt, 1)

    s = settings.model_copy(update={"rate_limit_per_minute": 10_000})
    with TestClient(create_app(s, runtime=rt)) as client:
        payload = {"question": agent_qs["calculation"], "use_cache": False}
        miss, hit = [], []
        for _ in range(args.repeats):
            t0 = time.perf_counter()
            client.post("/v1/query", json=payload)
            miss.append((time.perf_counter() - t0) * 1000)
        cached = {"question": agent_qs["calculation"], "use_cache": True}
        client.post("/v1/query", json=cached)
        for _ in range(args.repeats):
            t0 = time.perf_counter()
            client.post("/v1/query", json=cached)
            hit.append((time.perf_counter() - t0) * 1000)
        out["api_latency"] = {"uncached": _stats(miss), "cached": _stats(hit)}

    dest = Path("results/benchmarks") / args.name
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "benchmarks.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    lines = [
        f"# Benchmarks — {args.name}",
        "",
        f"Corpus: {out['corpus']}",
        f"Settings: {out['settings']}",
        f"Machine: {out['machine']}",
        "",
        "| Measure | P50 ms | P95 ms | n |",
        "|---|---|---|---|",
    ]
    for mode, st in retrieval.items():
        lines.append(f"| retrieval:{mode} | {st['p50_ms']} | {st['p95_ms']} | {st['n']} |")
    for intent, st in agent.items():
        lines.append(f"| agent:{intent} | {st['p50_ms']} | {st['p95_ms']} | {st['n']} |")
    for k, st in out.get("api_latency", {}).items():
        lines.append(f"| api:/v1/query {k} | {st['p50_ms']} | {st['p95_ms']} | {st['n']} |")
    lines += [
        "",
        f"BM25 build: {out['bm25_build_ms']} ms; embedding throughput: "
        f"{out.get('embedding_throughput_chunks_per_s')} chunks/s; runtime build: {out['runtime_build_s']} s",
    ]
    (dest / "benchmarks.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
