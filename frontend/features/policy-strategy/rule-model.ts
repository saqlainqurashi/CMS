/** Mirrors the service's closed vocabulary (services/policy-strategy-service/app/domain/rules.py). The service validates everything again. */
export type Kind = "int" | "decimal" | "str" | "bool";
export const FIELD_KINDS: Record<string, Kind> = {
  dpd: "int",
  delinquency_bucket: "str",
  overdue_amount: "decimal",
  outstanding_balance: "decimal",
  product_category: "str",
  product_code: "str",
  account_status: "str",
  is_collection_eligible: "bool",
  risk_class: "str",
  contact_attempts: "int",
  failed_contact_attempts: "int",
  last_contact_outcome: "str",
  has_active_ptp: "bool",
  latest_ptp_status: "str",
  broken_ptp_count: "int",
  days_to_ptp_due: "int",
  hardship_indicator: "bool",
  escalation_status: "str",
  case_priority: "str",
  days_since_closure: "int",
  region_id: "str",
  branch_id: "str",
  portfolio_id: "str",
};
export const OPERATORS = [
  "eq",
  "ne",
  "gt",
  "gte",
  "lt",
  "lte",
  "in",
  "not_in",
  "between",
] as const;
export const ACTIONS = [
  "SEND_REMINDER",
  "AGENT_CALL",
  "SCHEDULE_FOLLOW_UP",
  "STRUCTURED_CONTACT_PLAN",
  "SUPERVISOR_REVIEW",
  "ESCALATE",
  "HARDSHIP_ASSESSMENT",
  "RESTRUCTURING_REFERRAL",
  "RECOVERY_LEGAL_REVIEW",
  "REASSESS_PTP",
  "REASSIGN",
  "CLOSURE_ASSESSMENT",
  "FIELD_VISIT",
  "NO_ACTION",
  "MANUAL_REVIEW",
] as const;
export const PRIORITIES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"] as const;
export const DESTINATIONS = [
  "COLLECTION_SUPERVISOR",
  "COLLECTION_MANAGER",
  "RECOVERY_LEGAL",
  "OTHER",
] as const;

export type Row = { field: string; op: string; value: string };
export type Rule = Record<string, unknown> & {
  rule_code: string;
  name: string;
  priority: number;
  condition: Record<string, unknown>;
  outcome: Record<string, unknown>;
};

export const emptyRule = (n: number): Rule => ({
  rule_code: `RULE_${n}`,
  name: `Rule ${n}`,
  priority: 10 * n,
  condition: { field: "dpd", op: "gte", value: 1 },
  outcome: {},
});

/** Convert the text typed for a leaf into the JSON value the service expects (numbers stay numbers; decimals stay strings). */
export function parseValue(field: string, op: string, raw: string): unknown {
  const kind = FIELD_KINDS[field] ?? "str";
  const one = (s: string): unknown => {
    const t = s.trim();
    if (kind === "bool") return t === "true";
    if (kind === "int")
      return t === "" || Number.isNaN(Number(t)) ? t : Number(t);
    return t; // decimals and strings are sent as text: no float ever reaches the service
  };
  return ["in", "not_in", "between"].includes(op)
    ? raw.split(",").map(one)
    : one(raw);
}

export const showValue = (v: unknown) =>
  Array.isArray(v) ? v.join(", ") : String(v ?? "");

/** A condition the structured builder can round-trip: a single leaf, or an `all` of leaves. */
export function toRows(cond: Record<string, unknown>): Row[] | null {
  const leaf = (n: Record<string, unknown>): Row | null =>
    typeof n.field === "string" &&
    typeof n.op === "string" &&
    !("all" in n) &&
    !("any" in n)
      ? { field: n.field, op: n.op, value: showValue(n.value) }
      : null;
  if (Array.isArray(cond.all)) {
    const rows = (cond.all as Record<string, unknown>[]).map(leaf);
    return rows.every(Boolean) ? (rows as Row[]) : null;
  }
  const single = leaf(cond);
  return single ? [single] : null;
}

export function fromRows(rows: Row[]): Record<string, unknown> {
  const leaves = rows.map((r) => ({
    field: r.field,
    op: r.op,
    value: parseValue(r.field, r.op, r.value),
  }));
  return leaves.length === 1 ? leaves[0] : { all: leaves };
}

export function cleanOutcome(
  o: Record<string, unknown>,
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(o)) {
    if (v === "" || v === undefined || v === null) continue;
    if (Array.isArray(v) && v.length === 0) continue;
    out[k] = v;
  }
  return out;
}
