"""Prepare PGlite (PostgreSQL 17 + pgvector compiled to WASM) for local integration tests.

PGlite lets the PostgreSQL code paths (pgvector HNSW search, read-only role, NUMERIC types)
run on machines without Docker or a PostgreSQL install. Requires Node.js >= 18.

py-pglite writes a small Node project; its own installer calls ``npm`` directly, which fails
on Windows (``npm.cmd``), so this script runs the install portably. Usage:

    python scripts/setup_pglite.py [--dir .pglite]
    pytest tests/integration      # picks up .pglite automatically
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".pglite")
    work = Path(ap.parse_args().dir).resolve()
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm or not shutil.which("node"):
        print("Node.js/npm not found: install Node.js >= 18 or use Docker / FININTEL_TEST_PG_URL instead.")
        return 1
    from py_pglite import PGliteConfig, PGliteManager

    work.mkdir(parents=True, exist_ok=True)
    cfg = PGliteConfig(use_tcp=True, tcp_port=54329, extensions=["pgvector"], work_dir=work, auto_install_deps=False)
    # Writes package.json + pglite_manager.js (private helper, present in py-pglite 0.5.x).
    work = PGliteManager(cfg)._setup_work_dir()
    subprocess.check_call([npm, "install", "--no-audit", "--no-fund"], cwd=work)
    print(f"PGlite ready in {work}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
