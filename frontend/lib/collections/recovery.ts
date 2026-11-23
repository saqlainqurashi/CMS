/** Recovery / legal referrals: pure helpers (no React), unit-tested. The backend decides; the web app reads and records decisions. */
import type { CaseDetail, CaseStatus, Escalation } from "./types";

export type ReferralState = "AWAITING" | "ACCEPTED";
export const STATE_LABEL: Record<ReferralState, string> = {
  AWAITING: "Awaiting review",
  ACCEPTED: "Accepted",
};

/** ESCALATED = referred and waiting; IN_PROGRESS = the officer accepted it. Anything else is not a referral to review. */
export function referralState(
  status: CaseStatus | string,
): ReferralState | null {
  return status === "ESCALATED"
    ? "AWAITING"
    : status === "IN_PROGRESS"
      ? "ACCEPTED"
      : null;
}

/** The most recent escalation to Recovery / Legal (a case can be escalated several times in its life). */
export function latestRecoveryEscalation(
  list: readonly Escalation[] | undefined,
): Escalation | undefined {
  return [...(list ?? [])]
    .filter((e) => e.destination_type === "RECOVERY_LEGAL")
    .sort((a, b) => b.escalated_at.localeCompare(a.escalated_at))[0];
}

export type Decision = "ACCEPT" | "RETURN";
export function validateDecision(note: string): string | undefined {
  const t = note.trim();
  if (t.length < 3) return "Add a short note explaining your decision.";
  if (t.length > 400) return "Keep the note under 400 characters.";
}
export const decisionBody = (decision: Decision, note: string) => ({
  decision,
  note: note.trim(),
});

export const DECISION_DONE: Record<Decision, string> = {
  ACCEPT: "Referral accepted. The case stays with you.",
  RETURN: "Returned to the collections team.",
};

export type Referral = { detail: CaseDetail | null; state: ReferralState };

/** "DPD_1_30" -> "1–30 days", "DPD_90_PLUS" -> "90+ days", "CURRENT" -> "Current". */
export function bucketLabel(bucket: string): string {
  if (bucket === "CURRENT") return "Current";
  const m = /^DPD_(\d+)_PLUS$/.exec(bucket);
  if (m) return `${m[1]}+ days`;
  const r = /^DPD_(\d+)_(\d+)$/.exec(bucket);
  return r ? `${r[1]}–${r[2]} days` : bucket;
}
