import Link from "next/link";
import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Status } from "@/components/workspace/status";
import { daysAgo, shortDate } from "@/lib/demo/format";
import { decisionHistory } from "@/lib/demo/policies";
import { isOwnPolicy, pendingPolicies } from "./data";

export function ApproverDashboard() {
  const pending = pendingPolicies();
  const approved = decisionHistory.filter(
    (d) => d.decision === "Approved",
  ).length;
  const returned = decisionHistory.length - approved;
  return (
    <>
      <PageHeader
        eyebrow="INDEPENDENT REVIEW"
        title="Policy review overview"
        description="Review proposed policies independently before they can be activated."
      />
      <KpiGrid>
        <Kpi
          label="Awaiting your review"
          value={pending.length}
          icon="fileCheck"
          tone={pending.length ? "warn" : "default"}
        />
        <Kpi
          label="High-risk pending"
          value={pending.filter((p) => p.risk === "High").length}
          icon="alert"
          tone="bad"
        />
        <Kpi
          label="Approved (90 days)"
          value={approved}
          icon="check"
          tone="good"
        />
        <Kpi label="Rejected / returned" value={returned} />
        <Kpi label="Avg turnaround" value="1.8 days" icon="history" />
      </KpiGrid>
      <div className="ws-grid-21">
        <Panel
          title="Review queue"
          description="Oldest submissions first"
          action={
            <ViewLink href="/policy-approver/reviews">Open queue</ViewLink>
          }
        >
          {[...pending]
            .sort((a, b) =>
              (a.submittedOn ?? "").localeCompare(b.submittedOn ?? ""),
            )
            .map((p) => (
              <div className="ws-list-row" key={p.id}>
                <div>
                  <Link
                    className="ws-link-button"
                    href={`/policy-approver/reviews/${p.id}`}
                  >
                    {p.name}
                  </Link>
                  <p>
                    {p.id} · by {p.author} · submitted{" "}
                    {shortDate(p.submittedOn!)} ({daysAgo(p.submittedOn!)}d ago)
                    {isOwnPolicy(p) && " · you authored this"}
                  </p>
                </div>
                <Status value={p.risk} />
              </div>
            ))}
        </Panel>
        <Panel title="Review principles" description="Maker–checker">
          <div className="ws-pad ws-stack">
            <div className="ws-callout">
              <div>
                You review policies written by others. You cannot approve a
                policy you authored.
              </div>
            </div>
            <div className="ws-callout">
              <div>
                Approve only when the change, its impact and customer-treatment
                effects are clear. Reject with a reason the author can act on.
              </div>
            </div>
          </div>
        </Panel>
      </div>
    </>
  );
}
