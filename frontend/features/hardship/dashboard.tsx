import Link from "next/link";
import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { Donut } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Status } from "@/components/workspace/status";
import { shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import { initialPlans, initialRequests } from "./data";

export function HardshipDashboard() {
  const requests = initialRequests();
  const plans = initialPlans();
  const open = requests.filter(
    (r) =>
      r.status === "New" ||
      r.status === "In review" ||
      r.status === "More info needed",
  );
  const statuses = ["On track", "At risk", "Completed", "Defaulted"] as const;
  return (
    <>
      <PageHeader
        eyebrow="HARDSHIP"
        title="Hardship overview"
        description="Review customer hardship requests, agree affordable repayment plans and track how they perform."
      />
      <KpiGrid>
        <Kpi
          label="Open requests"
          value={open.length}
          icon="clipboard"
          tone={open.length ? "warn" : "default"}
        />
        <Kpi
          label="New today"
          value={requests.filter((r) => r.status === "New").length}
          icon="alert"
        />
        <Kpi
          label="Active plans"
          value={
            plans.filter(
              (p) => p.status === "On track" || p.status === "At risk",
            ).length
          }
          icon="transfer"
        />
        <Kpi
          label="Plans at risk"
          value={plans.filter((p) => p.status === "At risk").length}
          tone="bad"
        />
        <Kpi label="Avg decision time" value="2.4 days" icon="history" />
      </KpiGrid>
      <div className="ws-grid-21">
        <Panel
          title="Requests to review"
          description="Oldest first"
          action={<ViewLink href="/hardship/requests">All requests</ViewLink>}
        >
          {[...open]
            .sort((a, b) => a.submittedOn.localeCompare(b.submittedOn))
            .slice(0, 5)
            .map((r) => (
              <div className="ws-list-row" key={r.id}>
                <div>
                  <Link
                    className="ws-link-button"
                    href={`/hardship/requests/${r.id}`}
                  >
                    {caseById(r.caseId)?.customer}
                  </Link>
                  <p>
                    {r.reason} · wants: {r.relief.toLowerCase()} ·{" "}
                    {shortDate(r.submittedOn)}
                  </p>
                </div>
                <Status
                  value={r.status}
                  tone={r.status === "New" ? "blue" : "amber"}
                />
              </div>
            ))}
        </Panel>
        <Panel title="Plan health" description="Restructured accounts">
          <div className="ws-pad">
            <Donut
              label="Restructuring plans by status"
              center={String(plans.length)}
              caption="plans"
              segments={statuses.map((s, i) => ({
                label: s,
                value: plans.filter((p) => p.status === s).length,
                color: ["var(--c1)", "var(--c2)", "var(--c4)", "var(--c3)"][i],
              }))}
            />
          </div>
        </Panel>
      </div>
    </>
  );
}
