"""Deterministic, sandboxed calculator.

The LLM never does arithmetic: it (or the deterministic planner) writes an expression such
as ``(operating_cash_flow - capex) / revenue`` with named, cited inputs and this module
evaluates it with ``Decimal`` precision. Only a whitelisted subset of Python's expression
grammar is accepted (numbers, names, + - * / ** %, unary minus, abs/min/max/round), so the
calculator cannot be used to execute code.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal, DivisionByZero, InvalidOperation, localcontext

from finintel.errors import ValidationError

MAX_EXPR_CHARS = 500
MAX_NODES = 200
MAX_EXPONENT = 12


@dataclass
class Calculation:
    expression: str
    inputs: dict[str, Decimal]
    result: Decimal
    steps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "expression": self.expression,
            "inputs": {k: str(v) for k, v in self.inputs.items()},
            "result": str(self.result),
            "steps": self.steps,
        }


_FUNCS = {"abs", "min", "max", "round"}


def _to_decimal(v: object) -> Decimal:
    if isinstance(v, Decimal):
        return v
    if isinstance(v, bool):
        raise ValidationError("booleans are not numbers")
    if isinstance(v, (int, str)):
        return Decimal(v)
    if isinstance(v, float):
        return Decimal(repr(v))
    raise ValidationError(f"unsupported value type {type(v).__name__}")


class _Evaluator:
    def __init__(self, variables: Mapping[str, Decimal]):
        self.vars = variables
        self.steps: list[str] = []
        self.used: dict[str, Decimal] = {}

    def eval(self, node: ast.AST) -> Decimal:
        if isinstance(node, ast.Expression):
            return self.eval(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValidationError("only numeric constants are allowed")
            return _to_decimal(node.value)
        if isinstance(node, ast.Name):
            if node.id not in self.vars:
                raise ValidationError(f"unknown variable '{node.id}'")
            self.used[node.id] = self.vars[node.id]
            return self.vars[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = self.eval(node.operand)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.BinOp):
            left, right = self.eval(node.left), self.eval(node.right)
            op = node.op
            try:
                if isinstance(op, ast.Add):
                    res = left + right
                elif isinstance(op, ast.Sub):
                    res = left - right
                elif isinstance(op, ast.Mult):
                    res = left * right
                elif isinstance(op, ast.Div):
                    if right == 0:
                        raise ValidationError("division by zero")
                    res = left / right
                elif isinstance(op, ast.Mod):
                    if right == 0:
                        raise ValidationError("modulo by zero")
                    res = left % right
                elif isinstance(op, ast.Pow):
                    if abs(right) > MAX_EXPONENT:
                        raise ValidationError("exponent too large")
                    res = left**right
                else:
                    raise ValidationError(f"operator {type(op).__name__} not allowed")
            except (DivisionByZero, InvalidOperation) as exc:
                raise ValidationError(f"arithmetic error: {exc}") from exc
            self.steps.append(f"{left} {_OPSYM[type(op)]} {right} = {res}")
            return res
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
            args = [self.eval(a) for a in node.args]
            if node.func.id == "abs" and len(args) == 1:
                return abs(args[0])
            if node.func.id in ("min", "max") and args:
                return min(args) if node.func.id == "min" else max(args)
            if node.func.id == "round" and 1 <= len(args) <= 2:
                places = int(args[1]) if len(args) == 2 else 0
                return args[0].quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
            raise ValidationError(f"bad arguments for {node.func.id}")
        raise ValidationError(f"expression element {type(node).__name__} not allowed")


_OPSYM = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Mod: "%", ast.Pow: "**"}


def evaluate(expression: str, variables: Mapping[str, object] | None = None) -> Calculation:
    if not expression or len(expression) > MAX_EXPR_CHARS:
        raise ValidationError("expression empty or too long")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValidationError(f"invalid expression: {exc.msg}") from exc
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise ValidationError("expression too complex")
    decimals = {k: _to_decimal(v) for k, v in (variables or {}).items()}
    for name in decimals:
        if not name.isidentifier():
            raise ValidationError(f"invalid variable name {name!r}")
    ev = _Evaluator(decimals)
    with localcontext() as ctx:
        ctx.prec = 34
        result = ev.eval(tree)
    return Calculation(expression, ev.used, result, ev.steps)
