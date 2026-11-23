import { PageHeader, Panel } from "@/components/ui/shared";
import { ColumnChart, HBars, LineChart } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { pkrCompact } from "@/lib/demo/format";
import {
  monthLabels,
  monthlyDelinquency,
  monthlyRecovery,
  productPerformance,
} from "@/lib/demo/performance";
import { channelEffectiveness } from "./data";

export function RecoveryTrendsPage() {
  const total = monthlyRecovery.collected.reduce((s, v) => s + v, 0);
  const targetTotal = monthlyRecovery.target.reduce((s, v) => s + v, 0);
  return (
    <>
      <PageHeader
        eyebrow="PORTFOLIO"
        title="Recovery trends"
        description="Six-month view of collections, attainment and cure rates."
      />
      <KpiGrid>
        <Kpi
          label="Collected (6 months)"
          value={pkrCompact(total)}
          icon="wallet"
          tone="good"
        />
        <Kpi
          label="Attainment"
          value={`${Math.round((total / targetTotal) * 100)}%`}
          icon="target"
          hint="Versus target"
        />
        <Kpi
          label="Best month"
          value="Oct"
          icon="trend"
          hint={pkrCompact(Math.max(...monthlyRecovery.collected))}
        />
        <Kpi
          label="Cure rate (Nov)"
          value={`${monthlyDelinquency.cureRate.at(-1)}%`}
          icon="check"
        />
      </KpiGrid>
      <div className="ws-grid-2">
        <Panel title="Collections by month" description="PKR millions">
          <div className="ws-pad">
            <ColumnChart
              label="Collections by month"
              data={monthLabels.map((l, i) => ({
                label: l,
                value: monthlyRecovery.collected[i],
              }))}
              format={(v) => `${(v / 1_000_000).toFixed(0)}M`}
            />
          </div>
        </Panel>
        <Panel
          title="Cure rate"
          description="% of delinquent accounts returning to current"
        >
          <div className="ws-pad">
            <LineChart
              label="Cure rate by month"
              labels={monthLabels}
              series={[
                { name: "Cure rate", values: monthlyDelinquency.cureRate },
              ]}
              format={(v) => `${v.toFixed(0)}%`}
            />
          </div>
        </Panel>
      </div>
      <div className="ws-grid-2">
        <Panel title="Recovery by product" description="Recovery rate (%)">
          <div className="ws-pad">
            <HBars
              max={100}
              items={productPerformance.map((p) => ({
                label: p.product,
                value: p.recovery,
                display: `${p.recovery}%`,
              }))}
            />
          </div>
        </Panel>
        <Panel
          title="Contact channel effectiveness"
          description="Contacts that led to a payment (%)"
        >
          <div className="ws-pad">
            <HBars
              max={60}
              items={channelEffectiveness.map((c) => ({
                label: c.label,
                value: c.value,
                display: `${c.value}%`,
                color: "var(--c4)",
              }))}
            />
          </div>
        </Panel>
      </div>
    </>
  );
}
