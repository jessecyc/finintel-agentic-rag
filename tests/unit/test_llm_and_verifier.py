"""LLM code paths with a scripted model (no network) and the citation verifier."""

import json
from types import SimpleNamespace

import pytest

from finintel.agent.graph import AgentService
from finintel.agent.planner import AgentOptions
from finintel.agent.schemas import Citation, Claim
from finintel.agent.verifier import Verifier
from finintel.errors import BudgetExceeded, ConfigurationError, ProviderUnavailable
from finintel.llm.providers import AnthropicLLM, ScriptedLLM, SpendLedger, cost_usd, strict_json_schema


def _router(plan_steps, claims):
    def respond(system, prompt, schema):
        if schema.__name__ == "LLMPlan":
            return {"steps": plan_steps}
        if schema.__name__ == "LLMComposition":
            return {"claims": claims, "interpretations": ["LLM interpretation."], "unavailable": []}
        raise AssertionError(schema.__name__)

    return respond


def test_llm_plan_is_validated_and_malicious_steps_dropped(runtime):
    steps = [
        {
            "tool": "get_financial_metric",
            "args_json": json.dumps({"ticker": "ACME", "metric": "revenue", "fiscal_years": [2024]}),
            "purpose": "fetch",
        },
        {"tool": "drop_database", "args_json": "{}", "purpose": "evil"},
        {"tool": "run_sql", "args_json": json.dumps({"sql": "DELETE FROM v_filings"}), "purpose": "evil sql"},
        {"tool": "get_financial_metric", "args_json": "{not json", "purpose": "broken"},
    ]
    llm = ScriptedLLM(
        _router(
            steps,
            [{"text": "Acme reported revenue of $15.96B for FY2024.", "citation_ids": ["fact:PLACEHOLDER"], "kind": "fact"}],
        )
    )
    svc = AgentService(runtime.settings, runtime.tools, llm)
    r = svc.answer("What was Acme's revenue in fiscal 2024?")
    plan_ev = next(e for e in r.trace if e.node == "plan")
    assert plan_ev.detail["planner"] == "llm"
    assert any(x["tool"] == "drop_database" for x in plan_ev.detail["llm_rejected_steps"])
    sql = [t for t in r.tool_calls if t.tool == "run_sql"]
    assert sql and sql[0].status == "error"  # validated by the SQL guard, never executed
    assert runtime.repo.stats()["filings"] == 9


def test_llm_hallucinated_number_is_removed_by_verifier(runtime):
    def respond(system, prompt, schema):
        if schema.__name__ == "LLMPlan":
            return {"steps": []}  # empty -> deterministic plan fallback
        fact_id = prompt.split("id=")[1].split()[0]
        return {
            "claims": [
                {"text": "Acme reported revenue of $15.96B for FY2024.", "citation_ids": [fact_id], "kind": "fact"},
                {"text": "Acme reported revenue of $1.00B for FY2024.", "citation_ids": [fact_id], "kind": "fact"},
                {"text": "Acme's revenue was $16.20B.", "citation_ids": ["fact:424242"], "kind": "fact"},
            ],
            "interpretations": [],
            "unavailable": [],
        }

    svc = AgentService(runtime.settings, runtime.tools, ScriptedLLM(respond))
    r = svc.answer("What was Acme's revenue in fiscal 2024?")
    assert r.usage["composer"] == "llm" and r.usage["planner"] == "deterministic"
    assert [c.text for c in r.claims] == ["Acme reported revenue of $15.96B for FY2024."]
    assert len(r.verification["removed_claims"]) == 2 and not r.verification["passed"]
    # with verification disabled the bad claims stay (this is what the ablation measures)
    r2 = svc.answer("What was Acme's revenue in fiscal 2024?", AgentOptions(verify_citations=False))
    assert len(r2.claims) == 3 and len(r2.verification["unsupported"]) == 2


def test_llm_failure_falls_back_to_deterministic(runtime):
    llm = ScriptedLLM(lambda s, p, schema: ProviderUnavailable("down"))
    r = AgentService(runtime.settings, runtime.tools, llm).answer("What was Acme's revenue in fiscal 2024?")
    assert not r.abstained and r.usage["planner"] == "deterministic" and r.usage["composer"] == "deterministic"
    llm_bad = ScriptedLLM(lambda s, p, schema: '{"unexpected": true}')
    r2 = AgentService(runtime.settings, runtime.tools, llm_bad).answer("What was Acme's revenue in fiscal 2024?")
    assert not r2.abstained and r2.verification["passed"]


# ----------------------------------------------------------------------------- Anthropic provider
class _FakeMessages:
    def __init__(self, text, stop="end_turn"):
        self.text, self.stop, self.kwargs = text, stop, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=self.text)],
            stop_reason=self.stop,
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
            model=kwargs["model"],
        )


def _fake_client(text, stop="end_turn"):
    m = _FakeMessages(text, stop)
    return SimpleNamespace(messages=m, beta=SimpleNamespace(messages=m)), m


def test_anthropic_provider_requires_opt_in(fresh_settings):
    with pytest.raises(ConfigurationError):
        AnthropicLLM(fresh_settings, SpendLedger(1.0), client=object())


def test_anthropic_provider_structured_output_cost_and_fallback(fresh_settings):
    from finintel.agent.planner import LLMPlan

    s = fresh_settings.model_copy(update={"allow_paid_apis": True, "llm_model": "claude-opus-5-5"})
    client, m = _fake_client(json.dumps({"steps": []}))
    ledger = SpendLedger(1.0)
    llm = AnthropicLLM(s, ledger, client=client)
    plan, usage = llm.complete_json(system="sys", prompt="hi", schema=LLMPlan, max_tokens=500)
    assert plan.steps == [] and usage.cost_usd == pytest.approx(cost_usd("claude-opus-5-5", 1000, 200))
    assert ledger.spent_usd == pytest.approx(usage.cost_usd)
    assert m.kwargs["output_config"]["format"]["type"] == "json_schema"
    assert m.kwargs["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in m.kwargs["betas"]
    assert m.kwargs["output_config"]["effort"] == s.llm_effort


def test_anthropic_provider_budget_and_refusal(fresh_settings):
    from finintel.agent.planner import LLMPlan

    s = fresh_settings.model_copy(update={"allow_paid_apis": True})
    client, _ = _fake_client("{}", stop="refusal")
    with pytest.raises(ProviderUnavailable):
        AnthropicLLM(s, SpendLedger(1.0), client=client).complete_json(system="s", prompt="p", schema=LLMPlan)
    with pytest.raises(BudgetExceeded):
        AnthropicLLM(s, SpendLedger(0.0), client=client).complete_json(system="s", prompt="p", schema=LLMPlan)
    with pytest.raises(BudgetExceeded):
        AnthropicLLM(s, SpendLedger(1.0), client=client).complete_json(
            system="s", prompt="p" * 1000, schema=LLMPlan, budget_usd=1e-6
        )


def test_strict_schema_is_closed():
    from finintel.agent.composer import LLMComposition

    sch = strict_json_schema(LLMComposition)
    assert sch["additionalProperties"] is False and set(sch["required"]) == {"claims", "interpretations", "unavailable"}
    item = sch["properties"]["claims"]["items"]
    assert item["additionalProperties"] is False and "$ref" not in json.dumps(sch)


# ----------------------------------------------------------------------------- verifier unit tests
def test_verifier_flags_each_error_type(runtime):
    fact = runtime.facts.get_metric("ACME", "revenue", [2024]).values[2024]
    cits = [
        Citation(id=fact.citation_id, number=1, kind="xbrl_fact", label="rev", value=str(fact.value)),
        Citation(id="fact:999999", number=2, kind="xbrl_fact", label="tampered", value="1"),
        Citation(id="doc:c1", number=3, kind="document", label="doc", quote="Revenue was $15.96 billion."),
    ]
    claims = [
        Claim(text="Revenue was $15.96B in FY2024.", citation_ids=[fact.citation_id], kind="fact"),
        Claim(text="Revenue was $14.00B in FY2024.", citation_ids=[fact.citation_id], kind="fact"),
        Claim(text="Revenue was $15.96B.", citation_ids=["fact:does-not-exist"], kind="fact"),
        Claim(text="Revenue was $15.96B.", citation_ids=[], kind="fact"),
        Claim(text="Revenue was $15.96 billion.", citation_ids=["doc:c1"], kind="document"),
    ]
    kept, rep = Verifier(runtime.repo).verify(claims, cits, [], {"doc:c1": "Revenue was $15.96 billion."})
    assert [c.text for c in kept] == ["Revenue was $15.96B in FY2024.", "Revenue was $15.96 billion."]
    assert len(rep.unsupported) == 3
    assert any(f["citation"] == "fact:999999" for f in rep.integrity_failures)


def test_verbatim_quote_with_numbers_is_checked_exactly(runtime):
    src = "Revenue for fiscal year 2024 was $15.96 billion, up 47% from a year ago."
    cits = [Citation(id="doc:c1", number=1, kind="document", label="doc", quote=src)]
    altered = src.replace("up", "never")
    claims = [
        Claim(text=src, citation_ids=["doc:c1"], kind="document", quote=src),
        Claim(text=altered, citation_ids=["doc:c1"], kind="document", quote=src),
    ]
    kept, rep = Verifier(runtime.repo).verify(claims, cits, [], {"doc:c1": src})
    assert [c.text for c in kept] == [src] and len(rep.unsupported) == 1
