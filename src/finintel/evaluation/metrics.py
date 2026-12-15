"""Scoring functions for answers and retrieval."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence

from finintel.agent.schemas import AnswerResponse
from finintel.evaluation.dataset import EvalItem, ExpectedValue

USD_REL_TOL = 0.005  # 0.5% relative (display rounding of $X.XXB is < 0.05%)
RATIO_ABS_TOL = 0.0006  # 0.06 percentage points


def value_matches(pred: float, gold: float, unit: str) -> bool:
    if unit == "ratio":
        return abs(pred - gold) <= RATIO_ABS_TOL
    if gold == 0:
        return abs(pred) < 1e-9
    return abs(pred - gold) / abs(gold) <= USD_REL_TOL


def predicted_values(resp: AnswerResponse) -> dict[tuple[str, str, int, str], float]:
    out: dict[tuple[str, str, int, str], float] = {}
    for f in resp.facts:
        out.setdefault((f.ticker, f.metric, f.fiscal_year, f.fiscal_period), f.value)
    for c in resp.calculations:
        out[(c.ticker, c.metric, c.fiscal_year, c.fiscal_period)] = c.value
    return out


def score_values(resp: AnswerResponse, expected: Sequence[ExpectedValue]) -> tuple[int, int]:
    preds = predicted_values(resp)
    correct = 0
    for e in expected:
        p = preds.get((e.ticker, e.metric, e.fiscal_year, e.fiscal_period))
        if p is not None and value_matches(p, e.value, e.unit):
            correct += 1
    return correct, len(expected)


def answer_correct(item: EvalItem, resp: AnswerResponse, retrieved_grades: list[int] | None = None) -> bool:
    """Question-level correctness.

    * numeric categories – every expected value present and within tolerance
    * profitability – values correct and the margin-direction conclusion stated
    * narrative – not abstained and at least one cited/evidence chunk is relevant (proxy)
    * risk_change – the diff tool ran and produced at least one added/removed item
    * conflict – at least one expected restated concept is reported
    * unanswerable – the system abstained
    """
    if not item.answerable:
        return resp.abstained
    if resp.abstained:
        return False
    if item.expected_values:
        c, n = score_values(resp, item.expected_values)
        ok = c == n
        # If a system states a conclusion, it must have the right direction.
        if ok and item.category == "profitability" and "margin_expanded" in item.expected_text and resp.interpretations:
            text = " ".join(resp.interpretations).lower()
            if item.expected_text["margin_expanded"]:
                ok = "translated into higher" in text or "expanded" in text
            else:
                ok = "did not translate" in text or "contracted" in text or "declined" in text
        return ok
    if item.category == "narrative":
        return bool(retrieved_grades) and any(g > 0 for g in retrieved_grades)
    if item.category == "risk_change":
        return any(tc.tool == "compare_risk_factors" and tc.status == "ok" for tc in resp.tool_calls) and any(
            "risk factor:" in c.text.lower() for c in resp.claims
        )
    if item.category == "conflict":
        concepts = set(item.expected_text.get("concepts", []))
        return any(any(con in c.text for con in concepts) for c in resp.claims)
    return False


# ----------------------------------------------------------------------------- retrieval
def recall_at_k(grades: Sequence[int], n_relevant: int, k: int) -> float:
    if n_relevant <= 0:
        return 0.0
    return sum(1 for g in grades[:k] if g > 0) / n_relevant


def hit_at_k(grades: Sequence[int], k: int) -> float:
    return 1.0 if any(g > 0 for g in grades[:k]) else 0.0


def mrr(grades: Sequence[int]) -> float:
    for i, g in enumerate(grades, start=1):
        if g > 0:
            return 1.0 / i
    return 0.0


def ndcg_at_k(grades: Sequence[int], all_grades: Sequence[int], k: int) -> float:
    def dcg(gs: Sequence[int]) -> float:
        return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(gs[:k]))

    ideal = dcg(sorted(all_grades, reverse=True))
    return dcg(grades) / ideal if ideal > 0 else 0.0


# ----------------------------------------------------------------------------- statistics
def bootstrap_ci(
    values: Sequence[float],
    n_boot: int = 1000,
    alpha: float = 0.05,
    seed: int = 0,
    stat: Callable[[Sequence[float]], float] | None = None,
) -> tuple[float, float, float]:
    """Percentile bootstrap CI over questions. Returns (estimate, low, high)."""
    stat = stat or (lambda xs: sum(xs) / len(xs) if xs else float("nan"))
    if not values:
        return float("nan"), float("nan"), float("nan")
    rng = random.Random(seed)
    vals = list(values)
    est = stat(vals)
    boots = sorted(stat([vals[rng.randrange(len(vals))] for _ in vals]) for _ in range(n_boot))
    lo = boots[int((alpha / 2) * n_boot)]
    hi = boots[min(int((1 - alpha / 2) * n_boot), n_boot - 1)]
    return est, lo, hi


def paired_bootstrap_diff(
    a: Sequence[float], b: Sequence[float], n_boot: int = 1000, seed: int = 0
) -> tuple[float, float, float]:
    """CI for mean(a) - mean(b) on the same questions."""
    assert len(a) == len(b)
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    return bootstrap_ci(diffs, n_boot=n_boot, seed=seed)


def percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    idx = (len(s) - 1) * q
    lo, hi = math.floor(idx), math.ceil(idx)
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)
