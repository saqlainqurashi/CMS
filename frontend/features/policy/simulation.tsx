import { ColumnChart } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Panel } from "@/components/ui/shared";
import { num } from "@/lib/demo/format";
import type { Policy } from "@/lib/demo/policies";

const sign = (v: number, unit = "%") => `${v > 0 ? "+" : ""}${v}${unit}`;

/** Static impact estimate shown to authors (simulation) and approvers (impact tab). Figures are fictional. */
export function ImpactSummary({ policy }: { policy: Policy }) {
  const { casesAffected, recoveryDelta, contactDelta, costDelta } =
    policy.impact;
  return (
    <>
      <KpiGrid>
        <Kpi
          label="Cases affected"
          value={num(casesAffected)}
          icon="briefcase"
          hint="Of the current book"
        />
        <Kpi
          label="Recovery rate"
          value={sign(recoveryDelta, " pts")}
          icon="trend"
          tone={recoveryDelta >= 0 ? "good" : "warn"}
          hint="Estimated change"
        />
        <Kpi
          label="Contact volume"
          value={sign(contactDelta)}
          icon="tasks"
          tone={contactDelta > 10 ? "warn" : "default"}
          hint="Calls, SMS and letters"
        />
        <Kpi
          label="Operating cost"
          value={sign(costDelta)}
          icon="wallet"
          tone={costDelta > 3 ? "warn" : "default"}
        />
      </KpiGrid>
      <Panel
        title="Estimated cases moved by bucket"
        description="Simulation against a copy of the current portfolio"
      >
        <div className="ws-pad">
          <ColumnChart
            label="Estimated cases moved by delinquency bucket"
            data={[
              { label: "1-30", value: Math.round(casesAffected * 0.12) },
              { label: "31-60", value: Math.round(casesAffected * 0.34) },
              { label: "61-90", value: Math.round(casesAffected * 0.38) },
              { label: "90+", value: Math.round(casesAffected * 0.16) },
            ]}
            format={(v) => String(Math.round(v))}
          />
        </div>
      </Panel>
    </>
  );
}
