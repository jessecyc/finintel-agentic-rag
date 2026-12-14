"""Download the FinanceBench open-source sample (150 questions) for evaluation.

Source: https://github.com/patronus-ai/financebench (Islam et al., 2023, arXiv:2311.11944).
The dataset is distributed under CC BY-NC 4.0 (non-commercial). It is downloaded on demand
into ``evaluations/external/`` (git-ignored) and is NOT redistributed with this repository.

Usage:  python scripts/download_financebench.py [--out evaluations/external/financebench_open_source.jsonl]
Then:   python -m finintel evaluate --financebench evaluations/external/financebench_open_source.jsonl
Only questions about companies present in the local database are evaluated, and their filings
must be ingested for the right fiscal years (FinanceBench documents are mostly FY2015-FY2023).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from finintel.evaluation.dataset import FINANCEBENCH_URL


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evaluations/external/financebench_open_source.jsonl")
    ap.add_argument("--url", default=FINANCEBENCH_URL)
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    resp = httpx.get(args.url, timeout=60, follow_redirects=True)
    resp.raise_for_status()
    lines = [ln for ln in resp.text.splitlines() if ln.strip()]
    for ln in lines[:3]:
        json.loads(ln)  # fail fast if the format changed
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    meta = {
        "source": args.url,
        "rows": len(lines),
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "license": "CC BY-NC 4.0 (see https://github.com/patronus-ai/financebench)",
    }
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
