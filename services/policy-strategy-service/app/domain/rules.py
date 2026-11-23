"""Rule definition schema (versioned), validation and the safe evaluator.

Rules are DATA, never code. A condition is a tree of `all` / `any` nodes over leaf comparisons `{field, op, value}`, where `field` and
`op` come from fixed allow-lists. Nothing is ever passed to eval/exec/SQL. Evaluation is three-valued (True / False / None = a needed fact
was not supplied) and fully deterministic: the same immutable rule set and the same facts always give the same trace.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import BUCKETS, Action, ContactOutcome, EscalationDestination, Priority, PtpStatus

RULES_SCHEMA_VERSION = 1
MAX_DEPTH = 4
MAX_NODES = 40
MAX_IN_VALUES = 50

INT, DEC, STR, BOOL = "int", "decimal", "str", "bool"


@dataclass(frozen=True)
class FieldSpec:
    kind: str
    values: frozenset[str] | None = None  # closed vocabulary for STR fields (None = free identifier-like text)


def _vals(it) -> frozenset[str]:
    return frozenset(v.value if hasattr(v, "value") else v for v in it)


# The ONLY facts a rule may reference. Adding a field is a code change reviewed with its data source and ownership in mind.
FIELDS: dict[str, FieldSpec] = {
    "dpd": FieldSpec(INT),
    "delinquency_bucket": FieldSpec(STR, _vals(BUCKETS)),
    "overdue_amount": FieldSpec(DEC),
    "outstanding_balance": FieldSpec(DEC),
    "product_category": FieldSpec(STR),
    "product_code": FieldSpec(STR),
    "account_status": FieldSpec(STR),
    "is_collection_eligible": FieldSpec(BOOL),
    "risk_class": FieldSpec(STR),                      # only when supplied by an authoritative source
    "contact_attempts": FieldSpec(INT),
    "failed_contact_attempts": FieldSpec(INT),
    "last_contact_outcome": FieldSpec(STR, _vals(ContactOutcome)),
    "has_active_ptp": FieldSpec(BOOL),
    "latest_ptp_status": FieldSpec(STR, _vals(PtpStatus)),
    "broken_ptp_count": FieldSpec(INT),
    "days_to_ptp_due": FieldSpec(INT),
    "hardship_indicator": FieldSpec(BOOL),             # never inferred: caller supplies it or it is unknown
    "escalation_status": FieldSpec(STR),
    "case_priority": FieldSpec(STR, _vals(Priority)),
    "days_since_closure": FieldSpec(INT),
    "region_id": FieldSpec(STR),
    "branch_id": FieldSpec(STR),
    "portfolio_id": FieldSpec(STR),
}

OPERATORS = ("eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in", "between")
_NUMERIC_OPS = {"gt", "gte", "lt", "lte", "between"}
_TOKEN = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")

# Parameters a policy outcome may carry for the owning services (typed allow-list; Collections maps them to its own settings).
PARAMETERS: dict[str, tuple[str, Any, Any]] = {
    "min_dpd": (INT, 0, 3650),
    "min_overdue": (DEC, 0, 10**12),
    "ptp_creation_allowed": (BOOL, None, None),
    "ptp_max_horizon_days": (INT, 1, 365),
    "ptp_grace_days": (INT, 0, 14),
    "ptp_tolerance_amount": (DEC, 0, 10**9),
    "ptp_tolerance_pct": (DEC, 0, 20),
    "ptp_max_broken_before_review": (INT, 1, 50),
    "reopen_window_days": (INT, 0, 365),
    "auto_close_on_cure": (BOOL, None, None),
}

# What an outcome in a given category must state, so a matched rule always yields something usable.
CATEGORY_REQUIRES: dict[str, tuple[str, ...]] = {
    "ELIGIBILITY": ("eligible",),
    "CASE_PRIORITY": ("recommended_priority",),
    "STRATEGY_SELECTION": ("strategy_code", "recommended_action"),
    "DPD_SEGMENTATION": ("strategy_code",),
    "FOLLOW_UP": ("recommended_action",),
    "ESCALATION": ("escalation",),
    "REASSIGNMENT": ("recommended_action",),
    "HARDSHIP_REVIEW": ("recommended_action",),
    "RESTRUCTURING_REFERRAL": ("recommended_action",),
    "RECOVERY_LEGAL_REFERRAL": ("recommended_action",),
    "PTP_RULES": (),
    "CLOSURE_REOPEN": (),
    "CONTACT_RESTRICTION": ("restricted_actions",),
}


class RuleValidationError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


# --------------------------------------------------------------------------------------------------------- value coercion
def _num(v: Any, kind: str, ctx: str) -> int | Decimal:
    if isinstance(v, bool) or v is None:
        raise ValueError(f"{ctx}: a number is required")
    try:
        if kind == INT:
            if isinstance(v, float) and not v.is_integer():
                raise ValueError
            return int(v) if not isinstance(v, str) else int(v.strip())
        d = Decimal(str(v).strip())
        if not d.is_finite():
            raise ValueError
        return d
    except (ValueError, InvalidOperation, TypeError, OverflowError):
        raise ValueError(f"{ctx}: '{str(v)[:30]}' is not a valid {'integer' if kind == INT else 'decimal'}") from None


def coerce_value(field: str, v: Any, ctx: str = "") -> Any:
    """Normalise a literal for a field to its canonical Python type (int / Decimal / str / bool)."""
    spec = FIELDS[field]
    ctx = ctx or field
    if spec.kind in (INT, DEC):
        return _num(v, spec.kind, ctx)
    if spec.kind == BOOL:
        if not isinstance(v, bool):
            raise ValueError(f"{ctx}: true or false is required")
        return v
    if not isinstance(v, str) or not _TOKEN.match(v):
        raise ValueError(f"{ctx}: a simple token is required")
    if spec.values is not None and v not in spec.values:
        raise ValueError(f"{ctx}: '{v}' is not one of {sorted(spec.values)}")
    return v


def _canon(v: Any) -> Any:
    """JSON-safe canonical form (Decimals as strings, so there is never a float in storage)."""
    if isinstance(v, Decimal):
        return format(v.normalize(), "f") if v == v.to_integral_value() else str(v)
    if isinstance(v, list):
        return [_canon(x) for x in v]
    return v


# ------------------------------------------------------------------------------------------------------- condition checking
def validate_condition(node: Any, problems: list[str], path: str = "condition", depth: int = 1, counter: list[int] | None = None) -> Any:
    """Return the canonical form of a condition tree, appending every problem found (not just the first)."""
    counter = counter if counter is not None else [0]
    counter[0] += 1
    if counter[0] > MAX_NODES:
        if counter[0] == MAX_NODES + 1:
            problems.append(f"{path}: more than {MAX_NODES} condition nodes")
        return None
    if depth > MAX_DEPTH:
        problems.append(f"{path}: nested deeper than {MAX_DEPTH} levels")
        return None
    if not isinstance(node, dict):
        problems.append(f"{path}: must be an object")
        return None
    keys = set(node)
    if keys & {"all", "any"}:
        if len(keys) != 1:
            problems.append(f"{path}: 'all'/'any' must be the only key")
            return None
        op = "all" if "all" in keys else "any"
        kids = node[op]
        if not isinstance(kids, list) or not kids:
            problems.append(f"{path}.{op}: a non-empty list is required")
            return None
        out = [validate_condition(k, problems, f"{path}.{op}[{i}]", depth + 1, counter) for i, k in enumerate(kids)]
        return None if any(o is None for o in out) else {op: out}
    if keys != {"field", "op", "value"}:
        problems.append(f"{path}: a leaf must have exactly 'field', 'op' and 'value' (or use 'all'/'any')")
        return None
    field, op, value = node["field"], node["op"], node["value"]
    if not isinstance(field, str) or field not in FIELDS:
        problems.append(f"{path}.field: '{str(field)[:40]}' is not an allowed field")
        return None
    if not isinstance(op, str) or op not in OPERATORS:
        problems.append(f"{path}.op: '{str(op)[:20]}' is not an allowed operator")
        return None
    spec = FIELDS[field]
    if op in _NUMERIC_OPS and spec.kind not in (INT, DEC):
        problems.append(f"{path}: operator '{op}' needs a numeric field ('{field}' is {spec.kind})")
        return None
    if spec.kind == BOOL and op not in ("eq", "ne"):
        problems.append(f"{path}: boolean field '{field}' supports only eq / ne")
        return None
    try:
        if op in ("in", "not_in"):
            if not isinstance(value, list) or not value or len(value) > MAX_IN_VALUES:
                raise ValueError(f"{path}.value: a list of 1-{MAX_IN_VALUES} values is required")
            canon = [coerce_value(field, x, f"{path}.value") for x in value]
        elif op == "between":
            if not isinstance(value, list) or len(value) != 2:
                raise ValueError(f"{path}.value: [low, high] is required")
            canon = [coerce_value(field, x, f"{path}.value") for x in value]
            if canon[0] > canon[1]:
                raise ValueError(f"{path}.value: low must not exceed high")
        else:
            canon = coerce_value(field, value, f"{path}.value")
    except ValueError as exc:
        problems.append(str(exc))
        return None
    return {"field": field, "op": op, "value": _canon(canon)}


def condition_specificity(node: dict) -> int:
    """How narrowly a condition targets facts: leaves count 1; `all` adds its children; `any` is as specific as its least specific branch."""
    if "all" in node:
        return sum(condition_specificity(k) for k in node["all"])
    if "any" in node:
        return min(condition_specificity(k) for k in node["any"])
    return 1


def condition_fields(node: dict) -> set[str]:
    if "all" in node or "any" in node:
        return set().union(*(condition_fields(k) for k in node.get("all", node.get("any", []))))
    return {node["field"]}


# ------------------------------------------------------------------------------------------------------------ rule model
class Escalation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    required: bool = True
    destination: EscalationDestination | None = None


class Outcome(BaseModel):
    """What a matched rule recommends. All fields are recommendations; this service executes none of them."""

    model_config = ConfigDict(extra="forbid")
    eligible: bool | None = None
    strategy_code: str | None = None
    strategy_name: str | None = Field(None, max_length=120)
    recommended_action: Action | None = None
    recommended_priority: Priority | None = None
    follow_up_min_days: int | None = Field(None, ge=0, le=365)
    follow_up_max_days: int | None = Field(None, ge=0, le=365)
    escalation: Escalation | None = None
    allowed_actions: list[Action] = Field(default_factory=list, max_length=20)
    restricted_actions: list[Action] = Field(default_factory=list, max_length=20)
    manual_review: bool = False
    reason_codes: list[str] = Field(default_factory=list, max_length=10)
    explanation: str | None = Field(None, max_length=500)
    parameters: dict[str, Any] = Field(default_factory=dict)

    @field_validator("strategy_code")
    @classmethod
    def _sc(cls, v):
        if v is not None and not CODE.match(v):
            raise ValueError("strategy_code must be UPPER_SNAKE_CASE")
        return v

    @field_validator("reason_codes")
    @classmethod
    def _rc(cls, v):
        for c in v:
            if not CODE.match(c):
                raise ValueError("reason codes must be UPPER_SNAKE_CASE")
        return v

    @field_validator("parameters")
    @classmethod
    def _params(cls, v):
        out = {}
        for k, raw in v.items():
            if k not in PARAMETERS:
                raise ValueError(f"parameter '{k}' is not allowed (allowed: {sorted(PARAMETERS)})")
            kind, lo, hi = PARAMETERS[k]
            if kind == BOOL:
                if not isinstance(raw, bool):
                    raise ValueError(f"parameter '{k}' must be true/false")
                out[k] = raw
            else:
                n = _num(raw, kind, f"parameter '{k}'")
                if not (lo <= n <= hi):
                    raise ValueError(f"parameter '{k}' must be between {lo} and {hi}")
                out[k] = _canon(n)
        return out

    def model_post_init(self, _ctx) -> None:
        if self.follow_up_min_days is not None and self.follow_up_max_days is not None and self.follow_up_min_days > self.follow_up_max_days:
            raise ValueError("follow_up_min_days must not exceed follow_up_max_days")
        overlap = set(self.allowed_actions) & set(self.restricted_actions)
        if overlap:
            raise ValueError(f"actions cannot be both allowed and restricted: {sorted(a.value for a in overlap)}")

    def canonical(self) -> dict:
        """Stable stored form: explicit values are kept (even when equal to a default); empty lists/dicts and manual_review=False are dropped."""
        d = self.model_dump(mode="json", exclude_none=True)
        for k in ("allowed_actions", "restricted_actions", "reason_codes", "parameters"):
            if not d.get(k):
                d.pop(k, None)
        if not d.get("manual_review"):
            d.pop("manual_review", None)
        return d


class RuleDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_code: str
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(None, max_length=500)
    priority: int = Field(0, ge=0, le=10_000)  # higher wins
    condition: dict
    outcome: Outcome
    effective_from: date | None = None
    effective_to: date | None = None
    enabled: bool = True

    @field_validator("rule_code")
    @classmethod
    def _code(cls, v):
        if not CODE.match(v):
            raise ValueError("rule_code must be UPPER_SNAKE_CASE (2-64 characters)")
        return v

    def model_post_init(self, _ctx) -> None:
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not precede effective_from")


@dataclass(frozen=True)
class CompiledRule:
    rule_code: str
    name: str
    priority: int
    specificity: int
    condition: dict
    outcome: dict
    effective_from: date | None
    effective_to: date | None
    enabled: bool = True

    def active_on(self, d: date) -> bool:
        return self.enabled and (self.effective_from is None or self.effective_from <= d) and (self.effective_to is None or d <= self.effective_to)


def compile_rule(raw: dict | RuleDefinition, category: str | None = None) -> CompiledRule:
    """Validate one rule definition (raising RuleValidationError listing every problem) and return its canonical form."""
    problems: list[str] = []
    try:
        rd = raw if isinstance(raw, RuleDefinition) else RuleDefinition.model_validate(raw)
    except Exception as exc:
        errs = getattr(exc, "errors", None)
        msgs = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in errs()] if errs else [str(exc)]
        raise RuleValidationError(msgs) from None
    cond = validate_condition(rd.condition, problems)
    out = rd.outcome.canonical()
    if category:
        for need in CATEGORY_REQUIRES.get(category, ()):
            present = out.get(need)
            if present in (None, [], {}):
                problems.append(f"rule {rd.rule_code}: a {category} rule must state '{need}'")
    if not out and not rd.outcome.manual_review:
        problems.append(f"rule {rd.rule_code}: the outcome is empty")
    if problems:
        raise RuleValidationError(problems)
    assert cond is not None
    return CompiledRule(rd.rule_code, rd.name, rd.priority, condition_specificity(cond), cond, out, rd.effective_from, rd.effective_to,
                        rd.enabled)


def compile_rules(raws: list[dict], category: str | None = None, *, limit: int = 200) -> list[CompiledRule]:
    problems: list[str] = []
    seen: set[str] = set()
    out: list[CompiledRule] = []
    if len(raws) > limit:
        raise RuleValidationError([f"a version may hold at most {limit} rules"])
    for i, raw in enumerate(raws):
        try:
            cr = compile_rule(raw, category)
        except RuleValidationError as exc:
            problems += [f"rule[{i}]: {p}" for p in exc.problems]
            continue
        if cr.rule_code in seen:
            problems.append(f"rule[{i}]: duplicate rule_code {cr.rule_code}")
        seen.add(cr.rule_code)
        out.append(cr)
    if problems:
        raise RuleValidationError(problems)
    return out


# ------------------------------------------------------------------------------------------------------------ evaluation
def _cmp(op: str, actual: Any, expected: Any) -> bool:
    if op == "eq":
        return actual == expected
    if op == "ne":
        return actual != expected
    if op == "gt":
        return actual > expected
    if op == "gte":
        return actual >= expected
    if op == "lt":
        return actual < expected
    if op == "lte":
        return actual <= expected
    if op == "in":
        return actual in expected
    if op == "not_in":
        return actual not in expected
    if op == "between":
        return expected[0] <= actual <= expected[1]
    raise ValueError(op)  # unreachable: operators are validated when a rule is compiled


def _expected(field: str, op: str, value: Any) -> Any:
    if op in ("in", "not_in", "between"):
        return [coerce_value(field, x) for x in value]
    return coerce_value(field, value)


def eval_condition(node: dict, facts: dict[str, Any], trace: list[dict], missing: set[str]) -> bool | None:
    if "all" in node or "any" in node:
        is_all = "all" in node
        results = [eval_condition(k, facts, trace, missing) for k in node["all" if is_all else "any"]]
        if is_all:
            return False if any(r is False for r in results) else (None if any(r is None for r in results) else True)
        return True if any(r is True for r in results) else (None if any(r is None for r in results) else False)
    field, op = node["field"], node["op"]
    actual = facts.get(field)
    if actual is None:
        missing.add(field)
        trace.append({"field": field, "op": op, "expected": node["value"], "actual": None, "result": "UNKNOWN"})
        return None
    res = _cmp(op, actual, _expected(field, op, node["value"]))
    trace.append({"field": field, "op": op, "expected": node["value"], "actual": _canon(actual), "result": "PASS" if res else "FAIL"})
    return res


@dataclass
class RuleEvaluation:
    rule_code: str
    name: str
    priority: int
    specificity: int
    result: str  # MATCHED | NOT_MATCHED | UNKNOWN | INACTIVE
    conditions: list[dict]
    missing_fields: list[str]

    def as_dict(self) -> dict:
        return {"rule_code": self.rule_code, "name": self.name, "priority": self.priority, "specificity": self.specificity,
                "result": self.result, "conditions": self.conditions, "missing_fields": self.missing_fields}


def normalise_facts(facts: dict[str, Any]) -> dict[str, Any]:
    """Coerce supplied facts to canonical types. Unknown keys are rejected; None means 'not supplied'."""
    out: dict[str, Any] = {}
    for k, v in facts.items():
        if k not in FIELDS:
            raise ValueError(f"'{k}' is not a recognised fact")
        if v is not None:
            out[k] = coerce_value(k, v, k)
    return out


def evaluate_rules(rules: list[CompiledRule], facts: dict[str, Any], business_date: date) -> list[RuleEvaluation]:
    evals: list[RuleEvaluation] = []
    for r in sorted(rules, key=lambda x: (-x.priority, -x.specificity, x.rule_code)):
        if not r.active_on(business_date):
            evals.append(RuleEvaluation(r.rule_code, r.name, r.priority, r.specificity, "INACTIVE", [], []))
            continue
        trace: list[dict] = []
        missing: set[str] = set()
        res = eval_condition(r.condition, facts, trace, missing)
        evals.append(RuleEvaluation(r.rule_code, r.name, r.priority, r.specificity,
                                    "MATCHED" if res else ("UNKNOWN" if res is None else "NOT_MATCHED"), trace, sorted(missing)))
    return evals
