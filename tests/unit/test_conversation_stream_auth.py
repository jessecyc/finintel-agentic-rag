"""Follow-up questions, SSE streaming, API-key authentication."""

import json

import pytest
from fastapi.testclient import TestClient

from finintel.api.app import create_app
from finintel.demo_data import expected_value


def test_followup_inherits_metrics_and_period(runtime):
    svc = runtime.agent
    first = svc.answer("What was Acme's gross margin in fiscal 2023?", conversation_id="c1")
    assert any(c.metric == "gross_margin" for c in first.calculations)
    follow = svc.answer("What about Initech?", conversation_id="c1")
    gm = next(c for c in follow.calculations if c.metric == "gross_margin")
    assert gm.ticker == "INIT" and gm.fiscal_year == 2023
    assert gm.value == pytest.approx(expected_value("INIT", "gross_profit", 2023) / expected_value("INIT", "revenue", 2023))
    assert set(follow.config["inherited_from_previous_turn"]) >= {"metrics", "period"}
    year = svc.answer("And in fiscal 2024?", conversation_id="c1")
    assert any(c.ticker == "INIT" and c.fiscal_year == 2024 and c.metric == "gross_margin" for c in year.calculations)
    # A different conversation has no memory: the same follow-up is out of scope.
    assert svc.answer("And in fiscal 2024?", conversation_id="other").abstained


def test_followup_keeps_task_type_for_risk_questions(runtime):
    runtime.agent.answer("Identify the major changes in Acme's risk disclosures.", conversation_id="r1")
    r = runtime.agent.answer("What about Globex?", conversation_id="r1")
    assert r.intent == "risk_change" and any("risk factor" in c.text.lower() for c in r.claims)


def test_followup_with_unknown_company_does_not_inherit(runtime):
    runtime.agent.answer("What was Acme's revenue in fiscal 2024?", conversation_id="u1")
    r = runtime.agent.answer("What about Tesla?", conversation_id="u1")
    assert r.abstained and r.intent == "out_of_scope"


@pytest.fixture()
def client(runtime):
    s = runtime.settings.model_copy(update={"rate_limit_per_minute": 1000})
    with TestClient(create_app(s, runtime=runtime)) as c:
        yield c


def test_sse_stream_emits_nodes_then_answer(client):
    with client.stream("POST", "/v1/query/stream", json={"question": "What was Acme's revenue in fiscal 2024?"}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    events = [blk.split("\n", 1) for blk in body.strip().split("\n\n")]
    names = [e[0].removeprefix("event: ") for e in events]
    assert names[0] == "node" and names[-1] == "answer"
    nodes = [json.loads(e[1].removeprefix("data: "))["node"] for e in events if e[0] == "event: node"]
    assert nodes[:3] == ["understand", "plan", "execute"] and nodes[-1] == "finalize"
    answer = json.loads(events[-1][1].removeprefix("data: "))
    assert answer["facts"][0]["display"] == "$15.96B"


def test_api_conversation_via_http(client):
    client.post("/v1/query", json={"question": "What was Acme's revenue in fiscal 2024?", "conversation_id": "h1"})
    r = client.post("/v1/query", json={"question": "What about Globex?", "conversation_id": "h1"}).json()
    assert r["facts"][0]["ticker"] == "GLBX" and r["config"]["conversation_id"] == "h1"
    bad = client.post("/v1/query", json={"question": "What about Globex?", "conversation_id": "no spaces allowed"})
    assert bad.status_code == 422


def test_api_key_authentication(runtime):
    s = runtime.settings.model_copy(update={"api_keys": ["k-123"], "rate_limit_per_minute": 1000})
    with TestClient(create_app(s, runtime=runtime)) as c:
        assert c.get("/health").status_code == 200  # health stays public
        assert c.get("/v1/companies").status_code == 401
        assert c.get("/v1/companies", headers={"X-API-Key": "wrong"}).status_code == 401
        assert c.get("/v1/companies", headers={"X-API-Key": "k-123"}).status_code == 200
