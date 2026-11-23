import { Panel } from "@/components/ui/shared";
import { pkr } from "@/lib/demo/format";
import type { Policy } from "@/lib/demo/policies";

/** Read-only rendering of a full policy; used by the approver and by the authoring tabs for locked policies. */
export function PolicyView({ policy }: { policy: Policy }) {
  return (
    <div className="ws-stack">
      <Panel title="DPD conditions" description="When each rule applies">
        <div className="table-scroll">
          <table aria-label="DPD conditions">
            <thead>
              <tr>
                <th>RULE</th>
                <th>DPD RANGE</th>
                <th>SCOPE</th>
                <th>ACTION</th>
              </tr>
            </thead>
            <tbody>
              {policy.conditions.map((c) => (
                <tr key={c.id}>
                  <td>
                    <strong>{c.name}</strong>
                  </td>
                  <td className="ws-num">
                    {c.minDpd}–{c.maxDpd === 999 ? "∞" : c.maxDpd}
                  </td>
                  <td>{c.scope}</td>
                  <td>{c.action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="Collection strategies" description="Approach by bucket">
        <div className="table-scroll">
          <table aria-label="Collection strategies">
            <thead>
              <tr>
                <th>BUCKET</th>
                <th>APPROACH</th>
                <th>CHANNELS</th>
                <th>FREQUENCY</th>
                <th>TEAM</th>
              </tr>
            </thead>
            <tbody>
              {policy.strategies.map((s) => (
                <tr key={s.id}>
                  <td>{s.bucket} DPD</td>
                  <td>
                    <strong>{s.approach}</strong>
                  </td>
                  <td>{s.channels.join(", ")}</td>
                  <td>{s.frequency}</td>
                  <td>{s.team}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel
        title="Communication rules"
        description="Triggers, channels and limits"
      >
        <div className="table-scroll">
          <table aria-label="Communication rules">
            <thead>
              <tr>
                <th>TRIGGER</th>
                <th>CHANNEL</th>
                <th>TEMPLATE</th>
                <th>QUIET HOURS</th>
                <th className="ws-right">MAX / WEEK</th>
              </tr>
            </thead>
            <tbody>
              {policy.comms.map((m) => (
                <tr key={m.id}>
                  <td className="ws-num">{m.trigger}</td>
                  <td>{m.channel}</td>
                  <td>{m.template}</td>
                  <td>{m.quietHours}</td>
                  <td className="ws-right ws-num">{m.maxPerWeek}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel
        title="Escalation thresholds"
        description="Limits that trigger escalation"
      >
        <div className="table-scroll">
          <table aria-label="Escalation thresholds">
            <thead>
              <tr>
                <th>THRESHOLD</th>
                <th className="ws-right">VALUE</th>
                <th>ACTION</th>
              </tr>
            </thead>
            <tbody>
              {policy.thresholds.map((t) => (
                <tr key={t.id}>
                  <td>
                    <strong>{t.label}</strong>
                  </td>
                  <td className="ws-right ws-num">
                    {t.unit === "PKR"
                      ? pkr(t.value)
                      : `${t.value} ${t.unit === "count" ? "" : t.unit}`.trim()}
                  </td>
                  <td>{t.action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
