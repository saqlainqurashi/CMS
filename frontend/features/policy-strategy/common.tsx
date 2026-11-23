"use client";
import { useSession } from "@/app/providers";
import { Badge } from "@/components/ui/shared";
import { PolicyApiError } from "@/lib/policy-strategy/client";
import type {
  PolicyStatus,
  VersionDetail,
  VersionSummary,
} from "@/lib/policy-strategy/types";

/** UI affordances follow IAM permissions; the service re-checks every one of them (the UI is never the control). */
export function usePerms() {
  const session = useSession();
  const has = (p: string) => session.permissions.includes(p);
  return { has, userId: session.id };
}

const TONE: Record<PolicyStatus, string> = {
  DRAFT: "gray",
  SUBMITTED: "amber",
  APPROVED: "blue",
  ACTIVE: "green",
  REJECTED: "red",
  RETIRED: "gray",
};
export const StatusBadge = ({ status }: { status: PolicyStatus }) => (
  <Badge tone={TONE[status]}>{status}</Badge>
);

export const CATEGORIES = [
  "ELIGIBILITY",
  "DPD_SEGMENTATION",
  "CASE_PRIORITY",
  "STRATEGY_SELECTION",
  "FOLLOW_UP",
  "PTP_RULES",
  "ESCALATION",
  "REASSIGNMENT",
  "HARDSHIP_REVIEW",
  "RESTRUCTURING_REFERRAL",
  "RECOVERY_LEGAL_REFERRAL",
  "CLOSURE_REOPEN",
  "CONTACT_RESTRICTION",
] as const;

export const label = (v: string) =>
  v
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^\w/, (c) => c.toUpperCase());

const fmt = new Intl.DateTimeFormat("en-PK", {
  timeZone: "Asia/Karachi",
  day: "2-digit",
  month: "short",
  year: "numeric",
});
const fmtTime = new Intl.DateTimeFormat("en-PK", {
  timeZone: "Asia/Karachi",
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
export const day = (iso?: string | null) =>
  iso
    ? fmt.format(new Date(iso.length === 10 ? `${iso}T00:00:00+05:00` : iso))
    : "—";
export const dayTime = (iso?: string | null) =>
  iso ? fmtTime.format(new Date(iso)) : "—";
export const shortId = (id?: string | null) => (id ? id.slice(0, 8) : "—");

/**
 * Maker-checker, as the UI can know it: the people who authored, edited or submitted this version. The service decides for real;
 * this only avoids offering actions that will certainly be refused.
 */
export function isMaker(
  v: Pick<VersionDetail | VersionSummary, "created_by" | "submitted_by"> & {
    last_modified_by?: string;
  },
  userId: string,
) {
  return [v.created_by, v.last_modified_by, v.submitted_by].some(
    (id) => id === userId,
  );
}

/** Shows what the service said, including per-problem validation details (rule errors, conflicting rules ...). */
export function ErrorDetails({ error }: { error: Error | null }) {
  if (!error) return null;
  const details =
    error instanceof PolicyApiError
      ? (error.details as Record<string, unknown> | undefined)
      : undefined;
  const problems = (details?.problems as string[] | undefined) ?? [];
  const report = details?.report as
    { errors?: { message: string }[] } | undefined;
  const items = [...problems, ...(report?.errors?.map((e) => e.message) ?? [])];
  return (
    <div className="notice notice-error" role="alert">
      <div>
        <strong>{error.message}</strong>
        {items.length > 0 && (
          <ul>
            {items.slice(0, 12).map((p, i) => (
              <li key={i}>{p}</li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

export function Json({ value }: { value: unknown }) {
  return (
    <pre
      className="mono"
      style={{ margin: 0, whiteSpace: "pre-wrap", fontSize: 12 }}
    >
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

export function describeCondition(node: Record<string, unknown>): string {
  if (Array.isArray(node.all))
    return (node.all as Record<string, unknown>[])
      .map(describeCondition)
      .join(" AND ");
  if (Array.isArray(node.any))
    return `(${(node.any as Record<string, unknown>[]).map(describeCondition).join(" OR ")})`;
  const v = node.value;
  return `${node.field} ${String(node.op)} ${Array.isArray(v) ? `[${v.join(", ")}]` : String(v)}`;
}
