type BadgeTone = "green" | "amber" | "red" | "gray" | "blue";

const TONES: Record<string, BadgeTone> = {
  // positive
  Active: "green",
  Approved: "green",
  Kept: "green",
  Completed: "green",
  Compliant: "green",
  Resolved: "green",
  Done: "green",
  Recovered: "green",
  Cured: "green",
  Published: "green",
  Current: "green",
  Delivered: "green",
  // attention
  Pending: "amber",
  Open: "amber",
  "Due today": "amber",
  Medium: "amber",
  "In review": "amber",
  "Pending approval": "amber",
  Warning: "amber",
  "Due soon": "amber",
  Draft: "gray",
  Scheduled: "blue",
  "In progress": "blue",
  Working: "blue",
  New: "blue",
  "PTP active": "blue",
  Low: "gray",
  // negative
  Broken: "red",
  Rejected: "red",
  Critical: "red",
  High: "red",
  Breached: "red",
  Overdue: "red",
  Escalated: "red",
  "Legal referral": "red",
  Failed: "red",
  Declined: "red",
  Violation: "red",
};

/** Status chip whose colour is derived from the label, so the same word always looks the same across roles. */
export function Status({ value, tone }: { value: string; tone?: BadgeTone }) {
  return (
    <span className={`badge badge-${tone ?? TONES[value] ?? "gray"}`}>
      <span className="status-dot" aria-hidden />
      {value}
    </span>
  );
}
