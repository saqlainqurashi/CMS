import { PageHeader, Panel } from "@/components/ui/shared";
import { ColumnChart, HBars, LineChart } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";

const months = ["Jun", "Jul", "Aug", "Sep", "Oct", "Nov"];

export function OutcomesPage() {
  return (
    <>
      <PageHeader
        eyebrow="HARDSHIP"
        title="Outcomes"
        description="How restructuring performs after approval — cure, re-default and relief by type."
      />
      <KpiGrid>
        <Kpi
          label="Cured within 6 months"
          value="64%"
          icon="check"
          tone="good"
          trend={{ text: "3 pts", direction: "up", good: true }}
        />
        <Kpi
          label="Re-default rate"
          value="14%"
          icon="alert"
          trend={{ text: "1 pt", direction: "down", good: true }}
        />
        <Kpi label="Avg instalment reduction" value="31%" icon="wallet" />
        <Kpi label="Approval rate" value="72%" icon="fileCheck" />
      </KpiGrid>
      <div className="ws-grid-2">
        <Panel
          title="Success by relief type"
          description="Plans completed or still performing (%)"
        >
          <div className="ws-pad">
            <HBars
              max={100}
              items={[
                { label: "Extend tenor", value: 78, display: "78%" },
                { label: "Reduce instalment", value: 66, display: "66%" },
                { label: "Payment holiday", value: 51, display: "51%" },
              ]}
            />
          </div>
        </Panel>
        <Panel title="Decisions per month" description="Approved requests">
          <div className="ws-pad">
            <ColumnChart
              label="Approved requests per month"
              data={months.map((l, i) => ({
                label: l,
                value: [18, 22, 19, 25, 27, 21][i],
              }))}
              height={200}
            />
          </div>
        </Panel>
      </div>
      <Panel
        title="Performance over time"
        description="Share of plans cured vs re-defaulted (%)"
      >
        <div className="ws-pad">
          <LineChart
            label="Cure and re-default rate"
            labels={months}
            series={[
              { name: "Cured", values: [55, 57, 58, 60, 62, 64] },
              {
                name: "Re-defaulted",
                values: [19, 18, 17, 16, 15, 14],
                color: "var(--c3)",
              },
            ]}
            format={(v) => `${v.toFixed(0)}%`}
          />
        </div>
      </Panel>
    </>
  );
}
