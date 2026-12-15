import json
import shutil

import pytest
from fastapi.testclient import TestClient

from finintel.api.app import create_app
from finintel.evaluation.dataset import DatasetBuilder, load_dataset, save_dataset
from finintel.evaluation.metrics import bootstrap_ci, hit_at_k, mrr, ndcg_at_k, recall_at_k, value_matches
from finintel.evaluation.runner import Config, run_answers, run_retrieval, summarize_answers, verifier_benchmark
from finintel.evaluation.systems import build_system
from finintel.observability import langfuse_otlp_config, setup_tracing, span
from finintel.runtime import ingest


# ----------------------------------------------------------------------------- API
@pytest.fixture(scope="module")
def client(runtime):
    s = runtime.settings.model_copy(update={"rate_limit_per_minute": 1000})
    with TestClient(create_app(s, runtime=runtime)) as c:
        yield c


def test_health_ready_config(client):
    assert client.get("/health").json()["status"] == "ok"
    ready = client.get("/ready")
    assert ready.status_code == 200 and ready.json()["stats"]["chunks"] > 0
    cfg = client.get("/v1/config").json()
    assert "agent" in cfg["systems"] and cfg["paid_apis_enabled"] is False


def test_query_endpoint_with_request_id_and_cache(client):
    payload = {"question": "What was Acme's revenue in fiscal 2024?"}
    r = client.post("/v1/query", json=payload, headers={"X-Request-ID": "req-123"})
    assert r.status_code == 200 and r.headers["X-Request-ID"] == "req-123"
    body = r.json()
    assert body["request_id"] == "req-123" and body["facts"][0]["display"] == "$15.96B"
    again = client.post("/v1/query", json=payload).json()
    assert again["config"].get("cache") == "hit"


def test_query_baseline_systems(client):
    for system in ("rag_bm25", "rag_hybrid_rerank", "direct_llm"):
        r = client.post(
            "/v1/query", json={"question": "What was Acme's revenue in fiscal 2024?", "system": system, "use_cache": False}
        )
        assert r.status_code == 200, r.text
    assert r.json()["abstained"] and r.json()["config"]["skipped"]


def test_error_contract_and_validation(client):
    r = client.post("/v1/query", json={"question": "What was Acme's revenue?", "system": "nope"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert client.get("/v1/metrics/NOPE").status_code == 404
    assert client.post("/v1/query", json={"question": "x"}).status_code == 422  # pydantic min_length


def test_search_and_metrics_endpoints(client):
    s = client.post("/v1/search", json={"query": "Globex free cash flow", "mode": "hybrid_rerank", "k": 3}).json()
    assert s["results"] and {r["ticker"] for r in s["results"]} == {"GLBX"}
    m = client.get("/v1/metrics/GLBX", params={"metric": "revenue", "years": "2023", "policy": "original"}).json()
    assert m["values"][0]["value"].startswith("61800000000")
    d = client.get("/v1/metrics/INIT", params={"metric": "gross_margin", "years": "2024"}).json()
    assert d["values"][0]["calculation"]["expression"] == "gross_profit / revenue"
    assert len(client.get("/v1/filings", params={"ticker": "ACME"}).json()) == 3


def test_rate_limiting(runtime):
    s = runtime.settings.model_copy(update={"rate_limit_per_minute": 2})
    with TestClient(create_app(s, runtime=runtime)) as c:
        codes = [c.get("/v1/companies").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


# ----------------------------------------------------------------------------- evaluation
def test_metric_functions():
    grades = [0, 2, 0, 1]
    assert recall_at_k(grades, 3, 2) == pytest.approx(1 / 3) and hit_at_k(grades, 1) == 0 and hit_at_k(grades, 2) == 1
    assert mrr(grades) == 0.5
    assert 0 < ndcg_at_k(grades, [2, 1, 1, 0], 10) < 1 and ndcg_at_k([2, 1, 1], [2, 1, 1], 10) == pytest.approx(1)
    est, lo, hi = bootstrap_ci([1, 1, 0, 1, 0, 1, 1, 1])
    assert lo <= est <= hi and est == 0.75
    assert value_matches(0.6610, 0.66103, "ratio") and not value_matches(0.67, 0.661, "ratio")
    assert value_matches(15.96e9, 15.96e9 * 1.004, "USD") and not value_matches(15e9, 15.96e9, "USD")


def test_dataset_builder_and_mini_evaluation(runtime, tmp_path):
    items = DatasetBuilder(runtime.repo, runtime.facts, seed=1).build(max_per_category=3)
    cats = {i.category for i in items}
    assert {
        "metric_lookup",
        "calculation",
        "comparison",
        "trend",
        "quarterly",
        "narrative",
        "risk_change",
        "conflict",
        "unanswerable",
    } <= cats
    path = tmp_path / "ds.jsonl"
    save_dataset(items, path)
    loaded = load_dataset(path)
    assert [i.id for i in loaded] == [i.id for i in items]
    configs = [Config("E", "rag_hybrid_rerank", "E"), Config("F", "agent", "F")]
    rows, responses = run_answers(runtime, loaded, configs, None, progress=False)
    summary = {s["config"]: s for s in summarize_answers(rows, configs)}
    assert summary["F"]["accuracy"] >= summary["E"]["accuracy"]
    assert summary["F"]["appropriate_abstention_rate"] >= 0.5
    retrieval = run_retrieval(runtime, loaded)
    assert retrieval and all(0 <= r["recall@10"] <= 1 for r in retrieval)
    vb = verifier_benchmark(runtime, responses["F"])
    assert vb["numeric_change"]["rate"] >= 0.9 and vb["fabricated_citation"]["rate"] == 1.0 and vb["control"]["rate"] == 0.0


def test_rag_system_extractive_reader(runtime):
    r = build_system("rag_hybrid_rerank", runtime).answer("What was Acme's revenue in fiscal 2024?")
    assert r.facts and r.facts[0].value == 15_960_000_000 and r.facts[0].source == "document"


# ----------------------------------------------------------------------------- ingestion
def test_incremental_ingestion_duplicates_and_malformed(tmp_path, fixture_root):
    from tests.conftest import make_settings

    root = tmp_path / "fx"
    shutil.copytree(fixture_root, root, ignore=shutil.ignore_patterns(".http_cache"))
    s = make_settings(tmp_path)
    first = ingest(s, tickers=["ACME"], fixture_root=root)
    assert first.filings_parsed == 3 and first.chunks_flagged_injection == 1
    second = ingest(s, tickers=["ACME"], fixture_root=root)
    assert second.filings_parsed == 0 and second.filings_skipped_unchanged == 3

    # Malformed filing + duplicate content under a new accession for another company.
    sub_path = root / "submissions" / "CIK0009000002.json"
    sub = json.loads(sub_path.read_text())
    recent = sub["filings"]["recent"]
    acc_dir = root / "archives" / "9000002" / recent["accessionNumber"][0].replace("-", "")
    (acc_dir / recent["primaryDocument"][0]).write_text("<html><body><div style='display:none'>x</div></body></html>")
    # INIT's FY2024 document replaced by a byte-identical copy of ACME's FY2024 document.
    acme_sub = json.loads((root / "submissions" / "CIK0009000001.json").read_text())["filings"]["recent"]
    acme_doc = root / "archives" / "9000001" / acme_sub["accessionNumber"][0].replace("-", "") / acme_sub["primaryDocument"][0]
    init_sub = json.loads((root / "submissions" / "CIK0009000003.json").read_text())["filings"]["recent"]
    init_doc = root / "archives" / "9000003" / init_sub["accessionNumber"][0].replace("-", "") / init_sub["primaryDocument"][0]
    init_doc.write_bytes(acme_doc.read_bytes())
    s2 = make_settings(tmp_path / "second")
    stats = ingest(s2, tickers=["GLBX", "ACME", "INIT"], fixture_root=root)
    assert stats.filings_failed == 1 and stats.filings_duplicate == 1 and stats.filings_parsed == 7
    assert any(e.get("code") == "parsing_error" for e in stats.errors)


# ----------------------------------------------------------------------------- observability
def test_tracing_and_langfuse_config(fresh_settings):
    from opentelemetry import trace

    s = fresh_settings.model_copy(update={"otel_enabled": True, "otel_exporter": "console"})
    assert setup_tracing(s)
    with span("unit-test", {"k": 1}) as sp:
        assert sp is not None and trace.get_current_span().get_span_context().is_valid
    setup_tracing(fresh_settings)  # disable again
    with span("noop") as sp:
        assert sp is None
    from pydantic import SecretStr

    lf = langfuse_otlp_config(
        fresh_settings.model_copy(
            update={"langfuse_public_key": "pk", "langfuse_secret_key": SecretStr("sk"), "langfuse_host": "https://lf.example"}
        )
    )
    assert lf[0] == "https://lf.example/api/public/otel/v1/traces" and lf[1]["Authorization"].startswith("Basic ")
