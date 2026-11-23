import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { ColumnChart, HBars, LineChart } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { num, pkrCompact } from "@/lib/demo/format";
import {
  monthLabels,
  monthlyDelinquency,
  monthlyRecovery,
} from "@/lib/demo/performance";
import { bucketTotals, cases } from "@/lib/demo/portfolio";
import { teamSummaries } from "./data";

const last = <T,>(a: readonly T[]) => a[a.length - 1];
const prev = <T,>(a: readonly T[]) => a[a.length - 2];

export function ManagerDashboard() {
  const teams = teamSummaries();
  const buckets = bucketTotals();
  const overdue = cases.reduce((s, c) => s + c.overdue, 0);
  const collected = last(monthlyRecovery.collected);
  const target = last(monthlyRecovery.target);

  const alerts = [
    ...teams
      .filter((t) => t.attainment < 80)
      .map((t) => ({
        tone: "warn" as const,
        text: `${t.name} is at ${t.attainment}% of its collection target.`,
      })),
    {
      tone: "bad" as const,
      text: "61–90 DPD balances are the main source of new 90+ roll-forward this month.",
    },
    {
      tone: "info" as const,
      text: "Credit-card cure rate is the strongest across products (31%).",
    },
  ];

  return (
    <>
      <PageHeader
        eyebrow="OPERATIONS WORKSPACE"
        title="Portfolio overview"
        description="Overdue portfolio health, recovery against target and team performance across Punjab."
      />
      <KpiGrid>
        <Kpi
          label="Delinquent accounts"
          value={num(cases.length * 31)}
          icon="briefcase"
          hint="Scaled to the full book"
        />
        <Kpi
          label="Overdue balance"
          value={pkrCompact(overdue * 31)}
          icon="wallet"
          tone="warn"
          trend={{ text: "0.1 pt delinquency", direction: "down", good: true }}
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
          label="Cure rate"
          value={`${last(monthlyDelinquency.cureRate)}%`}
          icon="check"
          trend={{
            text: `${last(monthlyDelinquency.cureRate) - prev(monthlyDelinquency.cureRate)} pt vs Oct`,
            direction: "up",
            good: true,
          }}
        />
        <Kpi
          label="90+ DPD rate"
          value={`${last(monthlyDelinquency.dpd90Rate)}%`}
          icon="alert"
          trend={{ text: "0.1 pt", direction: "down", good: true }}
        />
      </KpiGrid>
      <div className="ws-grid-2">
        <Panel
          title="Recovery vs target"
          description="Monthly collections, PKR millions"
          action={<ViewLink href="/manager/recovery">Details</ViewLink>}
        >
          <div className="ws-pad">
            <LineChart
              label="Monthly collections against target"
              labels={monthLabels}
              series={[
                { name: "Collected", values: monthlyRecovery.collected },
                {
                  name: "Target",
                  values: monthlyRecovery.target,
                  color: "var(--c2)",
                },
              ]}
              format={(v) => `${(v / 1_000_000).toFixed(0)}M`}
            />
          </div>
        </Panel>
        <Panel
          title="Overdue by bucket"
          description="Sample portfolio, PKR"
          action={<ViewLink href="/manager/portfolio">Portfolio</ViewLink>}
        >
          <div className="ws-pad">
            <ColumnChart
              label="Overdue balance by delinquency bucket"
              data={buckets.map((b, i) => ({
                label: `${b.bucket} DPD`,
                value: b.overdue,
                color: ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c5)"][i],
              }))}
              format={(v) => `${(v / 1_000_000).toFixed(1)}M`}
            />
          </div>
        </Panel>
      </div>
      <div className="ws-grid-21">
        <Panel
          title="Team attainment"
          description="Collected ÷ target, month to date"
          action={<ViewLink href="/manager/teams">Teams</ViewLink>}
        >
          <div className="ws-pad">
            <HBars
              max={100}
              items={teams.map((t) => ({
                label: t.name,
                value: t.attainment,
                display: `${t.attainment}%`,
                color:
                  t.attainment >= 90
                    ? "var(--c1)"
                    : t.attainment >= 75
                      ? "var(--c2)"
                      : "var(--c3)",
              }))}
            />
          </div>
        </Panel>
        <Panel
          title="What needs attention"
          description="Signals from this month"
        >
          {alerts.map((a, i) => (
            <div className="ws-list-row" key={i}>
              <p style={{ color: "var(--foreground)" }}>{a.text}</p>
            </div>
          ))}
        </Panel>
      </div>
    </>
  );
}
