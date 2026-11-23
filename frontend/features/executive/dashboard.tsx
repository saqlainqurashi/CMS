import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { Donut, HBars, LineChart } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { pkrCompact } from "@/lib/demo/format";
import {
  monthLabels,
  monthlyDelinquency,
  monthlyRecovery,
  productPerformance,
} from "@/lib/demo/performance";
import { bucketBook } from "./data";

const last = <T,>(a: readonly T[]) => a[a.length - 1];

export function ExecutiveDashboard() {
  const collected = last(monthlyRecovery.collected);
  const target = last(monthlyRecovery.target);
  const book = bucketBook();
  return (
    <>
      <PageHeader
        eyebrow="PORTFOLIO"
        title="Collections at a glance"
        description="The headline numbers on portfolio quality and recovery, month to date."
      />
      <KpiGrid>
        <Kpi
          label="Delinquent rate"
          value={`${last(monthlyDelinquency.delinquentRate)}%`}
          icon="alert"
          trend={{ text: "0.1 pt vs Oct", direction: "down", good: true }}
        />
        <Kpi
          label="90+ DPD rate"
          value={`${last(monthlyDelinquency.dpd90Rate)}%`}
          icon="flag"
          trend={{ text: "0.1 pt", direction: "down", good: true }}
        />
        <Kpi
          label="Collected MTD"
          value={pkrCompact(collected)}
          icon="wallet"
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
          trend={{ text: "1 pt", direction: "up", good: true }}
        />
        <Kpi
          label="Cost to collect"
          value="3.8%"
          icon="target"
          trend={{ text: "0.2 pt", direction: "down", good: true }}
          hint="of amount recovered"
        />
      </KpiGrid>
      <div className="ws-grid-2">
        <Panel
          title="Recovery vs target"
          description="Monthly collections, PKR millions"
          action={<ViewLink href="/executive/recovery">Trends</ViewLink>}
        >
          <div className="ws-pad">
            <LineChart
              label="Recovery against target"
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
          title="Where delinquency sits"
          description="Overdue balance by bucket"
          action={
            <ViewLink href="/executive/delinquency">Distribution</ViewLink>
          }
        >
          <div className="ws-pad">
            <Donut
              label="Overdue balance by bucket"
              center={pkrCompact(book.reduce((s, b) => s + b.overdue, 0))}
              caption="overdue"
              segments={book.map((b) => ({
                label: `${b.bucket} DPD`,
                value: Math.round(b.overdue / 1_000_000),
              }))}
            />
          </div>
        </Panel>
      </div>
      <div className="ws-grid-21">
        <Panel title="Highlights" description="What leadership should know">
          {[
            [
              "Delinquency continues to ease",
              "The delinquent rate has fallen for four of the last five months, led by early-stage cures.",
            ],
            [
              "November collections close to target",
              "Collections reached 95% of target with the Rawalpindi and Faisalabad teams strongest.",
            ],
            [
              "Watch 61–90 DPD balances",
              "This bucket is the largest source of roll-forward into 90+; hardship and arrangement focus is recommended.",
            ],
          ].map(([t, d]) => (
            <div className="ws-list-row" key={t}>
              <div>
                <strong>{t}</strong>
                <p>{d}</p>
              </div>
            </div>
          ))}
        </Panel>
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
      </div>
    </>
  );
}
