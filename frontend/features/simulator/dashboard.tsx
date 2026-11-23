"use client";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { PageHeader, Panel, QueryState } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Button } from "@/components/ui/button";
import { day, useIntegrationStatus, useSimState } from "@/lib/simulator/api";
import { DemoBanner } from "./common";
import { AdvanceDate } from "./advance-date";

export function SimDashboard() {
  const state = useSimState();
  const status = useIntegrationStatus();
  const s = state.data;
  return (
    <>
      <PageHeader
        eyebrow="BANKING SIMULATOR"
        title="Simulator dashboard"
        description="A minimal upstream bank that produces real banking facts. Everything the CMS learns arrives through the integration layer and Kafka."
        actions={
          <Link href="/cbs/scenario">
            <Button>
              End-to-end scenario <ArrowRight size={15} />
            </Button>
          </Link>
        }
      />
      <DemoBanner />
      <QueryState query={state}>
        {s && (
          <KpiGrid>
            <Kpi
              label="Simulated business date"
              value={day(s.business_date)}
              icon="history"
            />
            <Kpi label="Simulated accounts" value={s.customers} icon="users" />
            <Kpi
              label="Active loan accounts"
              value={s.active_accounts}
              icon="wallet"
            />
            <Kpi
              label="Upcoming installments"
              value={s.upcoming_installments}
              icon="clipboard"
              hint="next 30 days"
            />
            <Kpi
              label="Overdue accounts"
              value={s.overdue_accounts}
              icon="alert"
              tone={s.overdue_accounts ? "bad" : "good"}
            />
            <Kpi
              label="Events published"
              value={status.data ? published(status.data.by_status) : "—"}
              icon="transfer"
              hint={
                status.data
                  ? `${status.data.awaiting_publish} waiting in the outbox`
                  : undefined
              }
              tone={status.data?.kafka_reachable === false ? "bad" : "default"}
            />
          </KpiGrid>
        )}
      </QueryState>
      <div className="ws-grid-2">
        <Panel
          title="Move simulated time"
          description="Time is explicit. The server clock is never changed; every service follows this date."
        >
          <div className="ws-pad">
            <AdvanceDate />
          </div>
        </Panel>
        <Panel
          title="How a collection case is born"
          description="No case is ever inserted by hand."
        >
          <ol className="ws-pad" style={{ lineHeight: 1.9, paddingLeft: 22 }}>
            <li>
              Create an account and a loan (repayment schedule is generated).
            </li>
            <li>Advance the date past an unpaid due date.</li>
            <li>The bank commits an INSTALLMENT_DUE fact to its outbox.</li>
            <li>The integration layer publishes it to Kafka.</li>
            <li>
              Delinquency derives DPD and eligibility, and publishes the change.
            </li>
            <li>
              Collections opens the case and routes it to the right team. From 8
              days past due it is assigned to an agent automatically; at 1–7
              days it waits in the team’s unassigned queue (early follow-up).
            </li>
          </ol>
        </Panel>
      </div>
    </>
  );
}

const published = (by: Record<string, number>) =>
  Object.entries(by)
    .filter(([k]) => !["DEAD_LETTERED"].includes(k))
    .reduce((n, [, v]) => n + v, 0);
