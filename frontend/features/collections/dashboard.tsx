"use client";
import Link from "next/link";
import { PageHeader, Panel, QueryState } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { HBars } from "@/components/workspace/charts";
import { useSummary } from "@/lib/collections/hooks";
import type { Summary } from "@/lib/collections/types";
import { day, label, money } from "./common";

const bars = (group: Summary["by_bucket"]) =>
  Object.entries(group)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([k, v]) => ({
      label: label(k),
      value: v.cases,
      display: `${v.cases} · ${money(v.overdue_amount)}`,
    }));

export function CollectionsDashboard() {
  const query = useSummary();
  const s = query.data;
  return (
    <>
      <PageHeader
        eyebrow="COLLECTIONS"
        title="Collections overview"
        description="Cases you are allowed to see. Figures come from the Collections Service, which mirrors the bank's delinquency state."
        actions={s && <span className="date-pill">As of {day(s.as_of)}</span>}
      />
      <QueryState query={query}>
        {s && (
          <>
            <KpiGrid>
              <Kpi
                label="Active cases"
                value={s.active_cases}
                icon="briefcase"
                hint={`${s.closed_cases} closed`}
              />
              <Kpi
                label="Overdue amount"
                value={money(s.overdue_amount)}
                icon="wallet"
                tone="warn"
              />
              <Kpi label="My cases" value={s.my_cases} icon="users" />
              <Kpi
                label="Unassigned"
                value={s.unassigned_cases}
                icon="flag"
                tone={s.unassigned_cases ? "warn" : "default"}
              />
              <Kpi
                label="Escalated"
                value={s.escalated_cases}
                icon="alert"
                tone={s.escalated_cases ? "bad" : "default"}
              />
              <Kpi
                label="Follow-ups due"
                value={s.followups_due}
                icon="tasks"
                tone={s.followups_due ? "warn" : "default"}
                hint={`${s.overdue_tasks} overdue tasks`}
              />
            </KpiGrid>
            <div className="ws-grid-2">
              <Panel
                title="By delinquency bucket"
                description="Active cases and overdue amount"
              >
                <div className="ws-pad">
                  {Object.keys(s.by_bucket).length ? (
                    <HBars items={bars(s.by_bucket)} />
                  ) : (
                    <p className="ws-muted">No active cases.</p>
                  )}
                </div>
              </Panel>
              <Panel
                title="By product"
                description="Active cases and overdue amount"
              >
                <div className="ws-pad">
                  {Object.keys(s.by_product).length ? (
                    <HBars items={bars(s.by_product)} color="var(--c2)" />
                  ) : (
                    <p className="ws-muted">No active cases.</p>
                  )}
                </div>
              </Panel>
            </div>
            <div className="ws-grid-2">
              <Panel title="By priority">
                <div className="ws-pad">
                  {Object.keys(s.by_priority).length ? (
                    <HBars items={bars(s.by_priority)} color="var(--c4)" />
                  ) : (
                    <p className="ws-muted">No active cases.</p>
                  )}
                </div>
              </Panel>
              <Panel
                title="Promises to pay"
                description="Outcomes come from posted payments"
              >
                <div className="ws-pad ws-stack">
                  {Object.keys(s.ptp_by_status).length === 0 && (
                    <p className="ws-muted">No promises recorded yet.</p>
                  )}
                  {Object.entries(s.ptp_by_status).map(([k, v]) => (
                    <div
                      className="ws-list-row"
                      key={k}
                      style={{ padding: 0, border: 0 }}
                    >
                      <span>{label(k)}</span>
                      <strong className="ws-num">{v}</strong>
                    </div>
                  ))}
                </div>
              </Panel>
            </div>
            <p className="ws-muted">
              Go to the{" "}
              <Link className="ws-link-button" href="/collections/cases">
                case work queues
              </Link>{" "}
              to start working.
            </p>
          </>
        )}
      </QueryState>
    </>
  );
}
