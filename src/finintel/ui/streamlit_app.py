"""FinIntel Streamlit UI.

Run: ``python -m finintel ui`` (API at FININTEL_API_URL) or ``streamlit run src/finintel/ui/streamlit_app.py``.
If the API is unreachable the app can run the pipeline in-process (local development).
"""

from __future__ import annotations

import json
import os
import uuid

import altair as alt
import httpx
import pandas as pd
import streamlit as st

API_URL = os.environ.get("FININTEL_API_URL", "http://localhost:8000")
EXAMPLES = [
    "Compare NVIDIA and AMD's revenue growth and gross margins over the past three fiscal years.",
    "Identify the major changes in Microsoft's risk disclosures.",
    "Calculate Apple's free cash flow and explain the calculation.",
    "Compare operating margins across the semiconductor companies.",
    "Did NVIDIA's revenue growth translate into higher operating profitability?",
    "Identify conflicting information across Intel's financial disclosures.",
]

st.set_page_config(page_title="FinIntel", layout="wide")


@st.cache_resource(show_spinner="Loading in-process runtime…")
def _local_runtime():  # type: ignore[no-untyped-def]
    from finintel.config import get_settings
    from finintel.runtime import build_runtime

    return build_runtime(get_settings())


def api_get(path: str):  # type: ignore[no-untyped-def]
    r = httpx.get(f"{API_URL}{path}", timeout=10)
    r.raise_for_status()
    return r.json()


def api_available() -> bool:
    try:
        return httpx.get(f"{API_URL}/health", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


def _headers() -> dict:
    key = os.environ.get("FININTEL_UI_API_KEY")
    return {"X-API-Key": key} if key else {}


def run_query(payload: dict, use_api: bool, on_step=None) -> dict:  # type: ignore[no-untyped-def]
    """Run a question. For the agent, progress events are passed to ``on_step`` as they happen."""
    if use_api:
        if payload["system"] == "agent":
            with httpx.stream("POST", f"{API_URL}/v1/query/stream", json=payload, headers=_headers(), timeout=180) as r:
                if r.status_code >= 400:
                    raise RuntimeError(r.read().decode())
                event = None
                for line in r.iter_lines():
                    if line.startswith("event: "):
                        event = line.removeprefix("event: ")
                    elif line.startswith("data: "):
                        data = json.loads(line.removeprefix("data: "))
                        if event == "node" and on_step:
                            on_step(data)
                        elif event == "answer":
                            return data
                        elif event == "error":
                            raise RuntimeError(json.dumps(data))
            raise RuntimeError("stream ended without an answer")
        r = httpx.post(f"{API_URL}/v1/query", json=payload, headers=_headers(), timeout=180)
        if r.status_code >= 400:
            raise RuntimeError(json.dumps(r.json().get("error", r.text)))
        return r.json()
    from finintel.agent.planner import AgentOptions
    from finintel.evaluation.systems import build_system
    from finintel.retrieval.base import RetrievalFilters

    rt = _local_runtime()
    opts = AgentOptions(
        use_sql_tools=payload["use_sql_tools"],
        use_calculator=payload["use_calculator"],
        verify_citations=payload["verify_citations"],
        retrieval_mode=payload["retrieval_mode"],
    )
    system = build_system(payload["system"], rt, llm=rt.llm, options=opts)
    if payload["system"] == "agent":
        for event in system.stream(payload["question"], conversation_id=payload.get("conversation_id")):
            if event["type"] == "node" and on_step:
                on_step(event)
            elif event["type"] == "answer":
                return event["response"].model_dump(mode="json")
    filters = RetrievalFilters(tickers=payload.get("tickers") or None, fiscal_years=payload.get("fiscal_years") or None)
    return system.answer(payload["question"], filters=filters).model_dump(mode="json")


# ----------------------------------------------------------------------------- sidebar
use_api = api_available()
st.sidebar.title("FinIntel")
st.sidebar.caption(f"API: {API_URL} — {'connected' if use_api else 'unreachable (in-process mode)'}")
if use_api:
    cfg = api_get("/v1/config")
    companies = api_get("/v1/companies")
else:
    rt = _local_runtime()
    from finintel.evaluation.systems import SYSTEMS

    cfg = {
        "systems": list(SYSTEMS),
        "retrieval_modes": ["dense", "bm25", "hybrid", "hybrid_rerank"],
        "llm_providers": ["mock"],
        "default_model": rt.settings.llm_model,
        "paid_apis_enabled": rt.settings.allow_paid_apis,
    }
    companies = rt.repo.list_companies()

system = st.sidebar.selectbox("System", cfg["systems"], index=cfg["systems"].index("agent"))
mode = st.sidebar.selectbox("Retrieval mode", cfg["retrieval_modes"], index=len(cfg["retrieval_modes"]) - 1)
c1, c2, c3 = st.sidebar.columns(3)
use_sql = c1.checkbox("SQL", value=True, help="Structured XBRL / SQL tools")
use_calc = c2.checkbox("Calc", value=True, help="Deterministic calculator")
verify = c3.checkbox("Verify", value=True, help="Citation verification")
provider = st.sidebar.selectbox(
    "LLM provider", cfg.get("llm_providers", ["mock"]), help="Paid providers appear only when FININTEL_ALLOW_PAID_APIS=true"
)
model = st.sidebar.text_input("Model", value=cfg.get("default_model", "")) if provider != "mock" else None
tickers = st.sidebar.multiselect("Companies", [c["ticker"] for c in companies])
years_txt = st.sidebar.text_input("Fiscal years (comma-separated)", "")
fiscal_years = [int(y) for y in years_txt.split(",") if y.strip().isdigit()]

# ----------------------------------------------------------------------------- main
st.title("Financial question answering over SEC filings")
ex = st.selectbox("Examples", ["—", *EXAMPLES])
question = st.text_area("Question", value="" if ex == "—" else ex, height=80)
if "conversation_id" not in st.session_state:
    st.session_state["conversation_id"] = uuid.uuid4().hex[:16]
b1, b2 = st.columns([1, 5])
go = b1.button("Ask", type="primary", disabled=not question.strip())
if b2.button("New conversation", help="Follow-ups such as 'What about AMD?' reuse the previous question's metrics and years"):
    st.session_state["conversation_id"] = uuid.uuid4().hex[:16]
    st.session_state.pop("resp", None)
st.caption(f"Conversation `{st.session_state['conversation_id']}` — the agent remembers the previous question for follow-ups.")

if go:
    payload = {
        "question": question,
        "system": system,
        "retrieval_mode": mode,
        "use_sql_tools": use_sql,
        "use_calculator": use_calc,
        "verify_citations": verify,
        "tickers": tickers or None,
        "fiscal_years": fiscal_years or None,
        "llm_provider": provider if provider != "mock" else None,
        "llm_model": model,
        "conversation_id": st.session_state["conversation_id"] if system == "agent" else None,
    }
    with st.status("Running…", expanded=system == "agent") as status:

        def on_step(ev: dict) -> None:
            detail = ev.get("detail") or {}
            extra = ""
            if ev["node"] == "understand":
                extra = f" — intent **{detail.get('intent')}**" + (
                    f", inherited {detail.get('inherited')}" if detail.get("inherited") else ""
                )
            elif ev["node"] == "plan":
                extra = f" — {len(detail.get('steps', []))} tool call(s) planned ({detail.get('planner')})"
            elif ev["node"] == "execute":
                extra = f" — {detail.get('executed')} executed"
            elif ev["node"] == "reflect" and detail.get("follow_ups"):
                extra = f" — follow-ups: {', '.join(detail['follow_ups'][:4])}"
            elif ev["node"] == "verify":
                extra = f" — passed={detail.get('passed')}, removed={detail.get('removed')}"
            status.write(f"`{ev['node']}` ({ev['latency_ms']:.0f} ms){extra}")

        try:
            st.session_state["resp"] = run_query(payload, use_api, on_step)
            status.update(label="Done", state="complete", expanded=False)
        except Exception as exc:  # show the classified error instead of a stack trace
            status.update(label="Failed", state="error")
            st.error(f"Request failed: {exc}")

resp = st.session_state.get("resp")
if resp:
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Latency", f"{resp['latency_ms']:.0f} ms")
    m2.metric("Est. LLM cost", f"${resp['cost_usd']:.4f}")
    m3.metric("Context tokens", f"{resp['estimated_context_tokens']:,}")
    v = resp.get("verification") or {}
    m4.metric("Verification", "passed" if v.get("passed") else ("n/a" if not v else "issues"))
    m5.metric("Intent", resp["intent"])
    if resp["abstained"]:
        st.warning(f"Abstained: {resp.get('abstain_reason')}")
    st.markdown(resp["answer_markdown"])

    tabs = st.tabs(["Comparison & trends", "Facts", "Calculations", "Citations", "Evidence", "Agent trace", "JSON"])
    with tabs[0]:
        for t in resp.get("tables", []):
            st.subheader(t["title"])
            st.dataframe(pd.DataFrame(t["rows"], columns=t["columns"]), use_container_width=True, hide_index=True)
        series = pd.DataFrame(resp.get("chart_series", []))
        if not series.empty:
            for metric, df in series.groupby("label"):
                unit = df["unit"].iloc[0]
                df = df.copy()
                df["display"] = df["value"] * (100 if unit == "ratio" else 1e-9 if unit == "USD" else 1)
                y_title = {"ratio": "%", "USD": "USD billions"}.get(unit, unit)
                chart = (
                    alt.Chart(df)
                    .mark_line(point=True)
                    .encode(
                        x=alt.X("fiscal_year:O", title="Fiscal year"),
                        y=alt.Y("display:Q", title=y_title),
                        color="ticker:N",
                        tooltip=["ticker", "fiscal_year", "display"],
                    )
                    .properties(title=metric, height=260)
                )
                st.altair_chart(chart, use_container_width=True)
    with tabs[1]:
        if resp.get("facts"):
            st.dataframe(
                pd.DataFrame(resp["facts"])[
                    ["ticker", "label", "fiscal_year", "display", "concept", "source", "restated", "citation_id"]
                ],
                use_container_width=True,
                hide_index=True,
            )
        if resp.get("unavailable"):
            st.markdown("**Unavailable**\n" + "\n".join(f"- {u}" for u in resp["unavailable"]))
    with tabs[2]:
        for c in resp.get("calculations", []):
            with st.expander(f"{c['ticker']} {c['label']} FY{c['fiscal_year']} = {c['display']}"):
                st.code(c["expression"])
                st.json({"inputs": c["inputs"], "input_citations": c["input_citations"], "steps": c["steps"]})
        for i in resp.get("interpretations", []):
            st.info(i)
    with tabs[3]:
        for c in resp.get("citations", []):
            with st.expander(f"[{c['number']}] {c['label']}"):
                if c.get("quote"):
                    st.markdown(f"> {c['quote']}")
                st.json(
                    {k: c[k] for k in ("kind", "accession", "form", "fiscal_year", "concept", "value", "period_end") if c.get(k)}
                )
                if c.get("source_url"):
                    st.markdown(f"[Open filing on SEC EDGAR]({c['source_url']})")
    with tabs[4]:
        for e in resp.get("evidence", []):
            flag = " ⚠️ injection pattern" if e.get("injection_flags") else ""
            with st.expander(f"{e['ticker']} {e['form']} FY{e['fiscal_year']} · {e['section']} · score {e['score']:.4f}{flag}"):
                st.caption(f"stage ranks: {e.get('stage_ranks')} · stage scores: {e.get('stage_scores')}")
                st.text(e["text"])
    with tabs[5]:
        if resp.get("tool_calls"):
            st.dataframe(pd.DataFrame(resp["tool_calls"]), use_container_width=True, hide_index=True)
        for ev in resp.get("trace", []):
            with st.expander(f"{ev['node']} — {ev['latency_ms']:.1f} ms"):
                st.json(ev.get("detail", {}))
        st.json({"verification": v, "usage": resp.get("usage"), "config": resp.get("config")})
    with tabs[6]:
        st.json(resp)
