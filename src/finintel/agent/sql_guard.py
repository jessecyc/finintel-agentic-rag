"""Validation and execution of model-written SQL.

Layers (any one of them is sufficient to block a mutation; together they are defense in depth):

1. **AST validation (sqlglot)** – exactly one statement; it must be a SELECT (CTEs and
   UNIONs of SELECTs allowed); no DDL/DML node anywhere in the tree; only allow-listed
   ``v_*`` views may be referenced; dangerous functions are rejected; a LIMIT is enforced.
2. **Parameter binding** – values are passed as bound parameters (``:ticker``), never
   string-interpolated.
3. **Read-only execution** – a separate engine whose transactions are READ ONLY with a
   statement timeout (PostgreSQL, optionally as a SELECT-only role) or a read-only SQLite
   connection with ``query_only``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlglot import exp

from finintel.errors import SQLValidationError
from finintel.storage.db import READONLY_VIEWS

FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = tuple(
    t
    for t in (
        getattr(exp, name, None)
        for name in (
            "Insert",
            "Update",
            "Delete",
            "Drop",
            "Create",
            "Alter",
            "AlterTable",
            "Merge",
            "Command",
            "Copy",
            "Grant",
            "Revoke",
            "TruncateTable",
            "Transaction",
            "Commit",
            "Rollback",
            "Set",
            "Pragma",
            "Attach",
            "Detach",
            "Into",
            "LoadData",
            "Use",
            "Analyze",
            "Describe",
        )
    )
    if t is not None
)

FORBIDDEN_FUNCTIONS = {
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "pg_stat_file",
    "lo_import",
    "lo_export",
    "dblink",
    "dblink_exec",
    "copy",
    "set_config",
    "current_setting",
    "pg_terminate_backend",
    "pg_cancel_backend",
    "load_extension",
    "readfile",
    "writefile",
    "randomblob",
    "zeroblob",
    "sqlite_version",
    "query_to_xml",
}
_PARAM_RE = re.compile(r"(?<!:):([a-zA-Z_][a-zA-Z0-9_]*)")


@dataclass
class ValidatedSQL:
    sql: str
    tables: list[str]
    limit: int
    params: dict


def validate_sql(
    sql: str,
    params: dict | None = None,
    *,
    dialect: str = "postgres",
    max_rows: int = 200,
    allowed_tables: tuple[str, ...] = READONLY_VIEWS,
) -> ValidatedSQL:
    if not sql or len(sql) > 4000:
        raise SQLValidationError("SQL empty or too long")
    if "--" in sql or "/*" in sql:
        raise SQLValidationError("SQL comments are not allowed")
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise SQLValidationError(f"SQL could not be parsed: {str(exc)[:200]}") from exc
    if len(statements) != 1:
        raise SQLValidationError("exactly one SQL statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Subquery)) and not (
        isinstance(tree, exp.Expression) and tree.find(exp.Select) is tree
    ):
        raise SQLValidationError(f"only SELECT statements are allowed (got {type(tree).__name__})")
    for node in tree.walk():
        if FORBIDDEN_NODES and isinstance(node, FORBIDDEN_NODES):
            raise SQLValidationError(f"forbidden SQL construct: {type(node).__name__}")
        if isinstance(node, (exp.Anonymous, exp.Func)):
            fname = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if fname in FORBIDDEN_FUNCTIONS:
                raise SQLValidationError(f"forbidden SQL function: {fname}")
    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    tables = sorted({t.name.lower() for t in tree.find_all(exp.Table)} - cte_names)
    if not tables:
        raise SQLValidationError("query must read from an allowed view")
    bad = [t for t in tables if t not in {a.lower() for a in allowed_tables}]
    if bad:
        raise SQLValidationError(f"access to {bad} is not allowed; use one of {list(allowed_tables)}")
    for t in tree.find_all(exp.Table):
        if t.args.get("db") or t.args.get("catalog"):
            raise SQLValidationError("schema-qualified table names are not allowed")

    # Enforce a row cap on the outermost query.
    limit_node = tree.args.get("limit")
    limit = max_rows
    if limit_node is not None:
        try:
            limit = min(int(limit_node.expression.name), max_rows)
        except (AttributeError, ValueError):
            limit = max_rows
    tree = tree.limit(limit) if isinstance(tree, exp.Select) else exp.select("*").from_(tree.subquery("q")).limit(limit)
    rendered = tree.sql(dialect=dialect)

    params = dict(params or {})
    used = set(_PARAM_RE.findall(sql))
    missing = used - set(params)
    if missing:
        raise SQLValidationError(f"missing bound parameters: {sorted(missing)}")
    for k, v in params.items():
        if not isinstance(v, (str, int, float, bool)) or (isinstance(v, str) and len(v) > 200):
            raise SQLValidationError(f"parameter {k!r} must be a short scalar")
    return ValidatedSQL(rendered, tables, limit, {k: params[k] for k in used})


def execute_readonly(engine: Engine, validated: ValidatedSQL) -> dict:
    with engine.connect() as conn:
        result = conn.execute(text(validated.sql), validated.params)
        cols = list(result.keys())
        rows = [list(r) for r in result.fetchmany(validated.limit)]
    return {"columns": cols, "rows": [[str(v) if v is not None else None for v in r] for r in rows], "row_count": len(rows)}
