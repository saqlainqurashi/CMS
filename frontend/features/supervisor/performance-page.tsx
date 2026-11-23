import { PageHeader, Panel } from "@/components/ui/shared";
import {
  ColumnChart,
  HBars,
  LineChart,
  Progress,
} from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { pkrCompact } from "@/lib/demo/format";
import {
  agentPerformance,
  weekLabels,
  weeklyByTeam,
} from "@/lib/demo/performance";
import { team, teamAgents } from "./data";

export function PerformancePage() {
  const rows = teamAgents.map((a) => ({ agent: a, ...agentPerformance[a.id] }));
  const collected = rows.reduce((s, r) => s + r.collected, 0);
  const target = rows.reduce((s, r) => s + r.target, 0);
  const avg = (k: "contactRate" | "ptpKeptRate" | "callsPerDay") =>
    Math.round(rows.reduce((s, r) => s + r[k], 0) / rows.length);
  const ranked = [...rows].sort(
    (a, b) => b.collected / b.target - a.collected / a.target,
  );

  return (
    <>
      <PageHeader
        eyebrow="TEAM WORKSPACE"
        title="Team performance"
        description={`Month-to-date results for ${team.name}.`}
      />
      <KpiGrid>
        <Kpi
          label="Collected MTD"
          value={pkrCompact(collected)}
          icon="wallet"
          tone="good"
        />
        <Kpi
          label="Target attainment"
          value={`${Math.round((collected / target) * 100)}%`}
          icon="target"
          hint={`of ${pkrCompact(target)}`}
        />
        <Kpi
          label="Contact rate"
          value={`${avg("contactRate")}%`}
          icon="users"
        />
        <Kpi
          label="PTP kept rate"
          value={`${avg("ptpKeptRate")}%`}
          icon="handshake"
        />
        <Kpi
          label="Calls per agent / day"
          value={avg("callsPerDay")}
          icon="tasks"
        />
      </KpiGrid>
      <div className="ws-grid-2">
        <Panel
          title="Collections by agent"
          description="Collected vs target (PKR millions)"
        >
          <div className="ws-pad">
            <ColumnChart
              label="Collections by agent"
              data={rows.map((r) => ({
                label: r.agent.name.split(" ")[0],
                value: r.collected,
              }))}
              format={(v) => `${(v / 1_000_000).toFixed(1)}M`}
            />
          </div>
        </Panel>
        <Panel title="Weekly trend" description="Team collections">
          <div className="ws-pad">
            <LineChart
              label="Weekly collections"
              labels={weekLabels}
              series={[{ name: team.name, values: weeklyByTeam[team.id] }]}
              format={(v) => `${(v / 1_000_000).toFixed(1)}M`}
            />
          </div>
        </Panel>
      </div>
      <div className="ws-grid-2">
        <Panel title="Target attainment" description="Ranked">
          <div className="ws-pad ws-stack">
            {ranked.map((r) => {
              const p = Math.round((r.collected / r.target) * 100);
              return (
                <div key={r.agent.id}>
                  <div
                    className="ws-list-row"
                    style={{ padding: "0 0 6px", border: 0 }}
                  >
                    <strong>{r.agent.name}</strong>
                    <span className="ws-num">{p}%</span>
                  </div>
                  <Progress
                    value={p}
                    max={100}
                    label={`${r.agent.name} target attainment`}
                    tone={p >= 90 ? "good" : p >= 65 ? "warn" : "bad"}
                  />
                </div>
              );
            })}
          </div>
        </Panel>
        <Panel title="Contact rate" description="Customers reached ÷ attempts">
          <div className="ws-pad">
            <HBars
              max={100}
              items={rows.map((r) => ({
                label: r.agent.name,
                value: r.contactRate,
                display: `${r.contactRate}%`,
              }))}
            />
          </div>
        </Panel>
      </div>
    </>
  );
}
