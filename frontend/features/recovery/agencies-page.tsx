import { PageHeader, Panel } from "@/components/ui/shared";
import { ColumnChart } from "@/components/workspace/charts";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Status } from "@/components/workspace/status";
import { pct } from "@/lib/demo/format";
import { agencies } from "./data";

export function AgenciesPage() {
  const allocated = agencies.reduce((s, a) => s + a.allocated, 0);
  const recovered = agencies.reduce((s, a) => s + a.recovered, 0);
  return (
    <>
      <PageHeader
        eyebrow="RECOVERY"
        title="Recovery agencies"
        description="External agencies working authorized referrals, with allocation, recovery and SLA status."
      />
      <KpiGrid>
        <Kpi label="Agencies" value={agencies.length} icon="building" />
        <Kpi label="Accounts allocated" value={allocated} icon="briefcase" />
        <Kpi
          label="Recovered"
          value={`PKR ${recovered.toFixed(1)}M`}
          icon="wallet"
          tone="good"
        />
        <Kpi
          label="Blended fee"
          value={pct(
            agencies.reduce((s, a) => s + a.feePct * a.allocated, 0) /
              allocated,
          )}
        />
      </KpiGrid>
      <div className="ws-grid-21">
        <Panel title="Agency scorecard">
          <div className="table-scroll">
            <table aria-label="Agency scorecard">
              <thead>
                <tr>
                  <th>AGENCY</th>
                  <th className="ws-right">ALLOCATED</th>
                  <th className="ws-right">RECOVERED</th>
                  <th className="ws-right">FEE</th>
                  <th className="ws-right">SLA</th>
                  <th>STATUS</th>
                </tr>
              </thead>
              <tbody>
                {agencies.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <strong>{a.name}</strong>
                    </td>
                    <td className="ws-right ws-num">{a.allocated}</td>
                    <td className="ws-right ws-num">PKR {a.recovered}M</td>
                    <td className="ws-right ws-num">{a.feePct}%</td>
                    <td className="ws-right ws-num">{a.slaDays}d</td>
                    <td>
                      <Status
                        value={a.status}
                        tone={
                          a.status === "Active"
                            ? "green"
                            : a.status === "Suspended"
                              ? "red"
                              : "amber"
                        }
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
        <Panel title="Recovered (PKR M)">
          <div className="ws-pad">
            <ColumnChart
              label="Recovery by agency"
              data={agencies.map((a) => ({
                label: a.name.split(" ")[0],
                value: a.recovered,
              }))}
              format={(v) => `${v.toFixed(0)}`}
              height={200}
            />
          </div>
        </Panel>
      </div>
    </>
  );
}
