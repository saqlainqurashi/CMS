import Link from "next/link";
import { CalendarDays } from "lucide-react";
import { PageHeader, Panel, ViewLink } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Donut, HBars, Progress } from "@/components/workspace/charts";
import { Status } from "@/components/workspace/status";
import { DEMO_TODAY, pkr, pkrCompact, shortDate } from "@/lib/demo/format";
import { BUCKETS } from "@/lib/demo/portfolio";
import { PRIORITY_RANK, myCases, myPromises, targets } from "./data";

export function AgentDashboard() {
  const cases = myCases();
  const promises = myPromises();
  const overdue = cases.reduce((s, c) => s + c.overdue, 0);
  const dueToday = cases.filter((c) => c.nextActionDate <= DEMO_TODAY);
  const ptpToday = promises.filter(
    (p) => p.status === "Due today" || p.status === "Open",
  );
  const priorities = [...cases]
    .sort(
      (a, b) =>
        PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] ||
        b.overdue - a.overdue,
    )
    .slice(0, 5);
  const progress = Math.round((targets.collected / targets.target) * 100);

  return (
    <>
      <PageHeader
        eyebrow="MY COLLECTION DESK"
        title="Good morning, Ayesha"
        description="Your assigned delinquent accounts, promises and follow-ups for today."
        actions={
          <span className="date-pill">
            <CalendarDays size={15} />
            {shortDate(DEMO_TODAY)}
          </span>
        }
      />
      <KpiGrid>
        <Kpi
          label="Assigned cases"
          value={cases.length}
          icon="briefcase"
          hint="Across all buckets"
        />
        <Kpi
          label="Total overdue"
          value={pkrCompact(overdue)}
          icon="wallet"
          tone="warn"
          hint={pkr(overdue)}
        />
        <Kpi
          label="Actions due today"
          value={dueToday.length}
          icon="tasks"
          tone={dueToday.length ? "warn" : "default"}
          hint="Calls, visits and reviews"
        />
        <Kpi
          label="Open promises"
          value={ptpToday.length}
          icon="handshake"
          hint="Due or upcoming"
        />
        <Kpi
          label="PTP kept rate"
          value={`${targets.ptpKeptRate}%`}
          icon="target"
          tone="good"
          trend={{ text: "4 pts", direction: "up", good: true }}
          hint="Last 30 days"
        />
      </KpiGrid>

      <div className="ws-grid-21">
        <Panel
          title="Today's priorities"
          description="Highest priority cases first"
          action={<ViewLink href="/agent/cases">All my cases</ViewLink>}
        >
          <div className="table-scroll">
            <table aria-label="Priority cases">
              <thead>
                <tr>
                  <th>CUSTOMER</th>
                  <th>DPD</th>
                  <th className="ws-right">OVERDUE</th>
                  <th>PRIORITY</th>
                  <th>NEXT ACTION</th>
                </tr>
              </thead>
              <tbody>
                {priorities.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <Link
                        className="ws-link-button"
                        href={`/agent/cases/${c.id}`}
                      >
                        {c.customer}
                      </Link>
                      <div className="ws-muted">{c.accountNumber}</div>
                    </td>
                    <td className="ws-num">{c.dpd}</td>
                    <td className="ws-right ws-num">{pkr(c.overdue)}</td>
                    <td>
                      <Status value={c.priority} />
                    </td>
                    <td>
                      {c.nextAction}
                      <div className="ws-muted">
                        {shortDate(c.nextActionDate)}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <div className="ws-stack">
          <Panel title="Monthly collection target" description="Month to date">
            <div className="ws-pad ws-stack">
              <div>
                <strong style={{ fontSize: 22 }}>
                  {pkrCompact(targets.collected)}
                </strong>
                <span className="ws-muted">
                  {" "}
                  of {pkrCompact(targets.target)}
                </span>
              </div>
              <Progress
                value={progress}
                label="Collection target progress"
                tone={progress >= 75 ? "good" : "warn"}
              />
              <span className="ws-muted">
                {progress}% achieved · {targets.contacts}/
                {targets.contactTarget} customer contacts
              </span>
            </div>
          </Panel>
          <Panel title="Portfolio mix" description="By delinquency bucket">
            <div className="ws-pad">
              <Donut
                label="My cases by delinquency bucket"
                center={String(cases.length)}
                caption="cases"
                segments={BUCKETS.map((b) => ({
                  label: `${b} DPD`,
                  value: cases.filter((c) => c.bucket === b).length,
                }))}
              />
            </div>
          </Panel>
        </div>
      </div>

      <Panel title="Overdue by product" description="Where your arrears sit">
        <div className="ws-pad">
          <HBars
            items={(
              ["Personal Loan", "Credit Card", "Asset Finance"] as const
            ).map((p) => {
              const v = cases
                .filter((c) => c.product === p)
                .reduce((s, c) => s + c.overdue, 0);
              return { label: p, value: v, display: pkrCompact(v) };
            })}
          />
        </div>
      </Panel>
    </>
  );
}
