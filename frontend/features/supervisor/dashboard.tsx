import Link from "next/link";
import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Donut, HBars, LineChart } from "@/components/workspace/charts";
import { Status } from "@/components/workspace/status";
import { pkr, pkrCompact, shortDate } from "@/lib/demo/format";
import { BUCKETS, caseById } from "@/lib/demo/portfolio";
import {
  agentPerformance,
  weekLabels,
  weeklyByTeam,
} from "@/lib/demo/performance";
import {
  APPROVAL_LIMIT,
  initialEscalations,
  initialExceptions,
  team,
  teamAgents,
  teamCases,
} from "./data";

export function SupervisorDashboard() {
  const escalations = initialEscalations().filter(
    (e) => e.status !== "Resolved",
  );
  const exceptions = initialExceptions().filter((e) => e.status === "Pending");
  const overdue = teamCases.reduce((s, c) => s + c.overdue, 0);
  const collected = teamAgents.reduce(
    (s, a) => s + agentPerformance[a.id].collected,
    0,
  );
  const target = teamAgents.reduce(
    (s, a) => s + agentPerformance[a.id].target,
    0,
  );
  const keptAvg = Math.round(
    teamAgents.reduce((s, a) => s + agentPerformance[a.id].ptpKeptRate, 0) /
      teamAgents.length,
  );

  return (
    <>
      <PageHeader
        eyebrow="TEAM WORKSPACE"
        title={team.name}
        description="How your team is doing today: workload, escalations waiting on you and approvals."
      />
      <KpiGrid>
        <Kpi
          label="Team cases"
          value={teamCases.length}
          icon="briefcase"
          hint={`${teamAgents.length} agents`}
        />
        <Kpi
          label="Team overdue"
          value={pkrCompact(overdue)}
          icon="wallet"
          tone="warn"
          hint={pkr(overdue)}
        />
        <Kpi
          label="Collected MTD"
          value={pkrCompact(collected)}
          icon="target"
          tone="good"
          trend={{
            text: `${Math.round((collected / target) * 100)}% of target`,
            direction: "up",
            good: true,
          }}
        />
        <Kpi
          label="Open escalations"
          value={escalations.length}
          icon="alert"
          tone={escalations.length ? "bad" : "default"}
          hint="Need your review"
        />
        <Kpi
          label="Pending approvals"
          value={exceptions.length}
          icon="fileCheck"
          tone={exceptions.length ? "warn" : "default"}
          hint={`Up to ${pkr(APPROVAL_LIMIT)} each`}
        />
        <Kpi label="PTP kept rate" value={`${keptAvg}%`} icon="handshake" />
      </KpiGrid>

      <div className="ws-grid-2">
        <Panel
          title="Agent workload"
          description="Assigned cases against capacity"
          action={<ViewLink href="/supervisor/workload">Manage</ViewLink>}
        >
          <div className="ws-pad">
            <HBars
              max={Math.max(...teamAgents.map((a) => a.capacity))}
              items={teamAgents.map((a) => {
                const n = teamCases.filter((c) => c.agentId === a.id).length;
                return {
                  label: a.name,
                  value: n,
                  display: `${n}/${a.capacity}`,
                  color: n >= a.capacity ? "var(--c3)" : "var(--c1)",
                };
              })}
            />
          </div>
        </Panel>
        <Panel title="Weekly collections" description="Team total, PKR">
          <div className="ws-pad">
            <LineChart
              label="Weekly collections for the team"
              labels={weekLabels}
              series={[{ name: team.name, values: weeklyByTeam[team.id] }]}
              format={(v) => `${(v / 1_000_000).toFixed(1)}M`}
              height={200}
            />
          </div>
        </Panel>
      </div>

      <div className="ws-grid-3">
        <Panel
          title="Needs your review"
          description="Open escalations"
          action={<ViewLink href="/supervisor/escalations">All</ViewLink>}
        >
          {escalations.slice(0, 4).map((e) => (
            <div className="ws-list-row" key={e.id}>
              <div>
                <strong>{caseById(e.caseId)?.customer}</strong>
                <p>
                  {e.type} · {shortDate(e.raisedOn)}
                </p>
              </div>
              <Status
                value={e.status}
                tone={e.status === "Open" ? "red" : "amber"}
              />
            </div>
          ))}
        </Panel>
        <Panel
          title="Awaiting approval"
          description="Exception requests"
          action={<ViewLink href="/supervisor/approvals">All</ViewLink>}
        >
          {exceptions.slice(0, 4).map((e) => (
            <div className="ws-list-row" key={e.id}>
              <div>
                <strong>{e.kind}</strong>
                <p>
                  {caseById(e.caseId)?.customer} · {e.requestedBy}
                </p>
              </div>
              <span className="ws-num">{e.amount ? pkr(e.amount) : "—"}</span>
            </div>
          ))}
        </Panel>
        <Panel title="Bucket mix" description="Team cases by DPD">
          <div className="ws-pad">
            <Donut
              label="Team cases by bucket"
              center={String(teamCases.length)}
              caption="cases"
              segments={BUCKETS.map((b) => ({
                label: `${b} DPD`,
                value: teamCases.filter((c) => c.bucket === b).length,
              }))}
            />
          </div>
        </Panel>
      </div>
      <p className="ws-muted">
        Need to move work?{" "}
        <Link className="ws-link-button" href="/supervisor/workload">
          Open workload & assignment
        </Link>
      </p>
    </>
  );
}
