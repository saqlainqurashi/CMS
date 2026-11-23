"""Static analysis of a rule set before activation: duplicate/ambiguous/overlapping rules.

Each rule's condition is expanded into alternative "boxes" (a conjunction of per-field constraints). Two rules CONFLICT when they have
equal precedence (priority AND specificity), overlapping effective windows, different outcomes, and some box pair is jointly satisfiable.
Conditions too large to expand (> MAX_BOXES alternatives) are reported as warnings: the runtime engine still refuses to guess
(it answers AMBIGUOUS), so analysis is a safety net, not the only line of defence.
"""
from __future__ import annotations

import itertools
import json
from dataclasses import dataclass
from decimal import Decimal

from app.domain.rules import DEC, FIELDS, INT, CompiledRule, coerce_value

MAX_BOXES = 64


@dataclass
class Constraint:
    kind: str                                  # "num" | "set"
    lo: Decimal | None = None
    lo_incl: bool = True
    hi: Decimal | None = None
    hi_incl: bool = True
    ne: frozenset = frozenset()
    allowed: frozenset | None = None           # set kind: None = any value
    integer: bool = False

    def feasible(self) -> bool:
        if self.kind == "set":
            return self.allowed is None or bool(self.allowed - self.ne)
        if self.lo is not None and self.hi is not None:
            if self.lo > self.hi or (self.lo == self.hi and not (self.lo_incl and self.hi_incl)):
                return False
            if self.lo == self.hi and self.lo in self.ne:
                return False
            if self.integer and self.lo_incl and self.hi_incl and self.hi - self.lo < 8:  # tiny integer range: check holes
                return any(Decimal(i) not in self.ne for i in range(int(self.lo), int(self.hi) + 1))
        return True

    def meet(self, o: Constraint) -> Constraint:
        if self.kind == "set":
            allowed = o.allowed if self.allowed is None else (self.allowed if o.allowed is None else self.allowed & o.allowed)
            return Constraint("set", ne=self.ne | o.ne, allowed=allowed)
        lo, lo_i, hi, hi_i = self.lo, self.lo_incl, self.hi, self.hi_incl
        if o.lo is not None and (lo is None or o.lo > lo or (o.lo == lo and not o.lo_incl)):
            lo, lo_i = o.lo, o.lo_incl
        if o.hi is not None and (hi is None or o.hi < hi or (o.hi == hi and not o.hi_incl)):
            hi, hi_i = o.hi, o.hi_incl
        return Constraint("num", lo, lo_i, hi, hi_i, self.ne | o.ne, integer=self.integer)


def _leaf(node: dict) -> tuple[str, Constraint]:
    f, op, v = node["field"], node["op"], node["value"]
    spec = FIELDS[f]
    if spec.kind in (INT, DEC):
        integer = spec.kind == INT
        vals = [coerce_value(f, x) for x in v] if isinstance(v, list) else coerce_value(f, v)

        def d(x):
            return Decimal(x)
        if op == "eq":
            return f, Constraint("num", d(vals), True, d(vals), True, integer=integer)
        if op == "ne":
            return f, Constraint("num", ne=frozenset({d(vals)}), integer=integer)
        if op == "gt":
            if integer:
                return f, Constraint("num", d(vals) + 1, True, integer=True)
            return f, Constraint("num", d(vals), False)
        if op == "gte":
            return f, Constraint("num", d(vals), True, integer=integer)
        if op == "lt":
            if integer:
                return f, Constraint("num", hi=d(vals) - 1, hi_incl=True, integer=True)
            return f, Constraint("num", hi=d(vals), hi_incl=False)
        if op == "lte":
            return f, Constraint("num", hi=d(vals), hi_incl=True, integer=integer)
        if op == "between":
            return f, Constraint("num", d(vals[0]), True, d(vals[1]), True, integer=integer)
        if op == "in":  # conservative over-approximation: the covering interval (flags possible overlap, never misses one)
            return f, Constraint("num", min(map(d, vals)), True, max(map(d, vals)), True, integer=integer)
        return f, Constraint("num", integer=integer)  # not_in: unconstrained approximation
    # categorical / boolean
    vals = list(v) if isinstance(v, list) else [v]
    if op in ("eq", "in"):
        return f, Constraint("set", allowed=frozenset(vals))
    return f, Constraint("set", ne=frozenset(vals))


def boxes(node: dict) -> list[dict[str, Constraint]] | None:
    """Alternatives (disjunction) of conjunctions; None when too large to enumerate."""
    if "all" in node:
        parts = [boxes(k) for k in node["all"]]
        if any(p is None for p in parts):
            return None
        out: list[dict[str, Constraint]] = []
        for combo in itertools.product(*[p for p in parts if p is not None]):
            merged: dict[str, Constraint] = {}
            for b in combo:
                for fld, c in b.items():
                    merged[fld] = merged[fld].meet(c) if fld in merged else c
            if all(c.feasible() for c in merged.values()):
                out.append(merged)
            if len(out) > MAX_BOXES:
                return None
        return out
    if "any" in node:
        alternatives: list[dict[str, Constraint]] = []
        for k in node["any"]:
            sub = boxes(k)
            if sub is None:
                return None
            alternatives += sub
            if len(alternatives) > MAX_BOXES:
                return None
        return alternatives
    fld, c = _leaf(node)
    return [{fld: c}]


def _joint(a: dict[str, Constraint], b: dict[str, Constraint]) -> bool:
    for fld in set(a) | set(b):
        if fld in a and fld in b:
            if not a[fld].meet(b[fld]).feasible():
                return False
    return True


def _windows_overlap(a: CompiledRule, b: CompiledRule) -> bool:
    lo = max(x for x in (a.effective_from, b.effective_from) if x) if (a.effective_from or b.effective_from) else None
    hi = min(x for x in (a.effective_to, b.effective_to) if x) if (a.effective_to or b.effective_to) else None
    return lo is None or hi is None or lo <= hi


def _same_outcome(a: CompiledRule, b: CompiledRule) -> bool:
    return json.dumps(a.outcome, sort_keys=True) == json.dumps(b.outcome, sort_keys=True)


def analyse(rules: list[CompiledRule]) -> dict[str, list[dict]]:
    """Return {"errors": [...], "warnings": [...]}. Errors block submission/activation."""
    errors: list[dict] = []
    warnings: list[dict] = []
    live = [r for r in rules if r.enabled]
    cache = {r.rule_code: boxes(r.condition) for r in live}
    for r in live:
        if cache[r.rule_code] == []:
            warnings.append({"code": "UNSATISFIABLE_RULE", "rules": [r.rule_code], "message": f"{r.rule_code} can never match"})
        if cache[r.rule_code] is None:
            warnings.append({"code": "UNANALYSABLE_RULE", "rules": [r.rule_code],
                             "message": f"{r.rule_code} is too complex for overlap analysis; the engine answers AMBIGUOUS if it ties"})
    for a, b in itertools.combinations(live, 2):
        if (a.priority, a.specificity) != (b.priority, b.specificity) or _same_outcome(a, b) or not _windows_overlap(a, b):
            continue
        ba, bb = cache[a.rule_code], cache[b.rule_code]
        if ba is None or bb is None:
            continue
        if any(_joint(x, y) for x in ba for y in bb):
            errors.append({"code": "CONFLICTING_RULES", "rules": [a.rule_code, b.rule_code],
                           "message": f"{a.rule_code} and {b.rule_code} can match the same case with equal precedence "
                                      f"(priority {a.priority}, specificity {a.specificity}) but recommend different outcomes"})
    return {"errors": errors, "warnings": warnings}
