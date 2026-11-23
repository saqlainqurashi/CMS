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
  monthLabels,
  monthlyDelinquency,
  monthlyRecovery,
  productPerformance,
  rollRates,
} from "@/lib/demo/performance";
import { agents } from "@/lib/demo/portfolio";

const cols = ["Current", "1-30", "31-60", "61-90", "90+"] as const;
const heat = (v: number) =>
  `color-mix(in srgb, var(--c3) ${Math.round(v * 0.9)}%, white)`;

export function RecoveryPage() {
  const ranked = agents
    .map((a) => ({ a, p: agentPerformance[a.id] }))
    .sort((x, y) => y.p.collected / y.p.target - x.p.collected / x.p.target);
  const collected = monthlyRecovery.collected.at(-1)!;
  return (
    <>
      <PageHeader
        eyebrow="OPERATIONS WORKSPACE"
        title="Recovery performance"
        description="How well delinquent balances are being recovered, by period, product and bucket movement."
      />
      <KpiGrid>
        <Kpi
          label="Collected (Nov MTD)"
          value={pkrCompact(collected)}
          icon="wallet"
          tone="good"
        />
        <Kpi
          label="Recovery rate"
          value="77%"
          icon="trend"
          hint="Collected ÷ due"
        />
        <Kpi
          label="Cure rate"
          value={`${monthlyDelinquency.cureRate.at(-1)}%`}
          icon="check"
        />
        <Kpi
          label="Delinquent rate"
          value={`${monthlyDelinquency.delinquentRate.at(-1)}%`}
          icon="alert"
          hint="Of the loan book"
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
        <Panel title="Delinquency trend" description="% of loan book">
          <div className="ws-pad">
            <LineChart
              label="Delinquency trend"
              labels={monthLabels}
              series={[
                {
                  name: "Delinquent",
                  values: monthlyDelinquency.delinquentRate,
                },
                {
                  name: "90+ DPD",
                  values: monthlyDelinquency.dpd90Rate,
                  color: "var(--c3)",
                },
              ]}
              format={(v) => `${v.toFixed(1)}%`}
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
          title="Roll rates"
          description="Monthly bucket movement (% of accounts)"
        >
          <div className="table-scroll">
            <table aria-label="Roll rate matrix">
              <thead>
                <tr>
                  <th>FROM \ TO</th>
                  {cols.map((c) => (
                    <th key={c} className="ws-right">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rollRates.map((r) => (
                  <tr key={r.from}>
                    <td>
                      <strong>{r.from}</strong>
                    </td>
                    {cols.map((c) => {
                      const v = r.to[c];
                      return (
                        <td
                          key={c}
                          className="ws-right ws-num"
                          style={{
                            background: v
                              ? heat(c === "Current" ? 0 : v)
                              : undefined,
                          }}
                        >
                          {v ? `${v.toFixed(1)}%` : "–"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
      <Panel
        title="Agent attainment"
        description="Highest to lowest, month to date"
      >
        <div className="ws-pad ws-stack">
          {ranked.map(({ a, p }) => {
            const pc = Math.round((p.collected / p.target) * 100);
            return (
              <div
                key={a.id}
                style={{
                  display: "grid",
                  gridTemplateColumns: "minmax(110px,170px) 1fr 48px",
                  gap: 12,
                  alignItems: "center",
                }}
              >
                <span>{a.name}</span>
                <Progress
                  value={pc}
                  label={`${a.name} attainment`}
                  tone={pc >= 90 ? "good" : pc >= 65 ? "warn" : "bad"}
                />
                <span className="ws-num ws-right">{pc}%</span>
              </div>
            );
          })}
        </div>
      </Panel>
    </>
  );
}
