import type { PolicyDecisionView, PolicyRecommendation } from "./types";

/** What the case page shows for "what should be done with this case?". Pure, so it is easy to test. */
export type Strategy =
  | { state: "unavailable"; message: string }
  | { state: "review"; message: string }
  | {
      state: "decided";
      headline: string;
      action: string;
      priority: string | null;
      followUp: string | null;
      escalation: string | null;
      allowed: string[];
      restricted: string[];
      why: string | null;
      policy: string;
    };

/** SEND_REMINDER -> "Send reminder". */
export const humanize = (code: string | null | undefined): string =>
  code ? code.charAt(0) + code.slice(1).toLowerCase().replace(/_/g, " ") : "";

export function followUpText(
  w: PolicyDecisionView["follow_up_window"],
): string | null {
  const lo = w?.min_days ?? null;
  const hi = w?.max_days ?? null;
  if (lo == null && hi == null) return null;
  if (lo != null && hi != null && lo !== hi)
    return `within ${lo} to ${hi} days`;
  const n = (hi ?? lo) as number;
  return n === 1 ? "within 1 day" : `within ${n} days`;
}

const clean = (v: string | null | undefined) =>
  v && v.trim() ? v.trim() : null;

export function summarize(
  rec: PolicyRecommendation | undefined,
): Strategy | undefined {
  if (!rec) return undefined;
  if (!rec.available)
    return {
      state: "unavailable",
      message: /off$/i.test(rec.reason)
        ? "Strategy recommendations are switched off."
        : "The strategy service is unavailable right now.",
    };
  const s = rec.decisions.STRATEGY_SELECTION;
  const e = rec.decisions.ESCALATION;
  const f = rec.decisions.FOLLOW_UP;
  if (!s || s.status !== "DECIDED")
    return {
      state: "review",
      message:
        clean(s?.explanation) ??
        "The policies could not decide this case automatically. A person decides.",
    };
  const escalation =
    e?.status === "DECIDED" && e.escalation
      ? e.escalation
      : s.escalation?.required
        ? s.escalation
        : null;
  const followUp =
    followUpText(s.follow_up_window) ??
    (f?.status === "DECIDED" ? followUpText(f.follow_up_window) : null);
  return {
    state: "decided",
    headline: clean(s.strategy_name) ?? humanize(s.recommended_action),
    action: humanize(s.recommended_action),
    priority: s.recommended_priority,
    followUp,
    escalation: escalation?.required
      ? `Escalate to ${humanize(escalation.destination ?? "the supervisor").toLowerCase()}`
      : null,
    allowed: s.allowed_actions.map(humanize),
    restricted: s.restricted_actions.map(humanize),
    why: clean(s.explanation),
    policy: s.policy_code ? `${s.policy_code} v${s.policy_version ?? "?"}` : "",
  };
}
