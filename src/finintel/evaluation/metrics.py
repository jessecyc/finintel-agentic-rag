"""Scoring functions for answers and retrieval."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence

from finintel.agent.schemas import AnswerResponse
from finintel.evaluation.dataset import EvalItem, ExpectedValue
from finintel.processing.text import SCALE_WORDS, extract_numbers, lexical_tokens

USD_REL_TOL = 0.005  # 0.5% relative (display rounding of $X.XXB is < 0.05%)
RATIO_ABS_TOL = 0.0006  # 0.06 percentage points
RESTATED_REL_TOL = 0.003  # display rounding of $1.86B is up to 0.27%
RISK_OVERLAP = 0.6  # share of content words a claim must have in common with a changed risk factor
RISK_MIN_SHARED = 4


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


def values_stated(resp: AnswerResponse, expected: Sequence[ExpectedValue]) -> int:
    """How many expected values appear in the *written* answer.

    ``score_values`` reads structured output, which for the agent comes straight from its tools.
    This check reads the prose, so a figure an LLM omits or misstates is not credited. Only the
    agent's claims count, not the tables and calculation listing that code appends to them.
    """
    parts = [c.text for c in resp.claims]
    if resp.system != "agent":
        parts.append(resp.answer_markdown)
    money: list[float] = []
    ratios: list[float] = []
    for value, unit, _ in extract_numbers("\n".join(parts)):
        if unit == "%":
            ratios.append(abs(float(value)) / 100)
        else:
            money.append(abs(float(value)) * float(SCALE_WORDS.get(unit or "", 1)))
    return sum(any(value_matches(n, abs(e.value), e.unit) for n in (ratios if e.unit == "ratio" else money)) for e in expected)


def states_restatement(text: str, restatement: dict) -> bool:
    """Whether ``text`` gives both the originally reported and the revised value.

    Scored on the figures, not on wording, so every system (and an LLM's own phrasing) is judged
    alike. The two figures must be distinct numbers: printing the same rounded value twice fails.
    """
    first, last = float(restatement["first"]), float(restatement["last"])
    nums = {abs(float(v)) * float(SCALE_WORDS.get(unit or "", 1)) for v, unit, _ in extract_numbers(text)}

    def near(n: float, target: float, other: float) -> bool:
        t = abs(target)
        return t > 0 and abs(n - t) / t <= RESTATED_REL_TOL and abs(n - t) <= abs(n - abs(other))

    old = {n for n in nums if near(n, first, last)}
    new = {n for n in nums if near(n, last, first)}
    return any(a != b for a in old for b in new)


def names_changed_risk(text: str, changed: Sequence[str]) -> bool:
    """Whether ``text`` describes one of the added/removed risk factors (content-word overlap)."""
    words = set(lexical_tokens(text))
    for risk in changed:
        target = set(lexical_tokens(risk))
        shared = len(words & target)
        if shared >= RISK_MIN_SHARED and shared / min(len(words), len(target)) >= RISK_OVERLAP:
            return True
    return False


def answer_correct(item: EvalItem, resp: AnswerResponse, retrieved_grades: list[int] | None = None) -> bool:
    """Question-level correctness.

    * numeric categories – every expected value present and within tolerance
    * profitability – values correct and the margin-direction conclusion stated
    * narrative – not abstained and at least one cited/evidence chunk is relevant (proxy)
    * risk_change – a claim describes a risk factor that was actually added or removed
    * conflict – a claim states both the original and the revised value of a real restatement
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
        return any(g > 0 for g in retrieved_grades or [])
    if item.category == "risk_change":
        return any(names_changed_risk(c.text, item.expected_text.get("changed_risks", [])) for c in resp.claims)
    if item.category == "conflict":
        expected = item.expected_text.get("restatements", [])
        return any(states_restatement(c.text, r) for c in resp.claims for r in expected)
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
