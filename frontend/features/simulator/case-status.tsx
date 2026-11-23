"use client";
import { useCmsActivity, type CmsCase } from "@/lib/simulator/api";

/** The case the collections team holds for an account: the open one if there is, else the most recent. */
function currentCase(cases: CmsCase[]): CmsCase | undefined {
  return cases.find((c) => c.status !== "CLOSED") ?? cases[cases.length - 1];
}

/** One plain sentence for "who has this now". */
function headline(c: CmsCase): string {
  const team = c.assigned_team_id ?? "the collections team";
  if (c.status === "CLOSED") return "Case closed";
  if (c.assigned_to) return `Assigned to ${c.assigned_to} (${team})`;
  if (c.assigned_user_id) return `Assigned to a collection agent (${team})`;
  if (c.assigned_user_id === undefined) return `Transferred to ${team}`; // older Collections build: assignment not reported
  return `Transferred to supervisor${c.supervisor ? ` ${c.supervisor}` : ""} (${team})`;
}

/**
 * What the collections team has done with an overdue account: who it was passed to and what happens next. Read-only (the bank never
 * touches the case). `compact` fits a table cell; `full` is for the result dialog.
 */
export function CaseStatus({
  accountId,
  variant = "compact",
}: {
  accountId: string;
  variant?: "compact" | "full";
}) {
  const activity = useCmsActivity(accountId);
  if (activity.isError) return null; // the collections side is optional: never break the bank screen over it
  if (!activity.data)
    return <small className="acct-since">Checking with collections…</small>;
  const c = currentCase(activity.data.cases ?? []);
  if (!c)
    return <small className="acct-since">Transferring to supervisor…</small>;

  if (variant === "full")
    return (
      <div className="info-banner" role="note">
        <strong>{headline(c)}</strong>
        <div>Case {c.case_number}</div>
        {c.next_step && <div>What happens next: {c.next_step}</div>}
      </div>
    );
  return (
    <small className="acct-since" title={c.next_step}>
      {headline(c)}
    </small>
  );
}
