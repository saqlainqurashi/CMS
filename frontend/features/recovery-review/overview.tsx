"use client";
import Link from "next/link";
import { PageHeader, Panel, QueryState } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { useReferrals } from "@/lib/collections/recovery-hooks";
import { latestRecoveryEscalation } from "@/lib/collections/recovery";
import { Chip, dateTime, money } from "@/features/collections/common";

/** Landing page for recovery / legal officers: what is waiting for their review. */
export function RecoveryOverview() {
  const query = useReferrals();
  const rows = query.data ?? [];
  const waiting = rows.filter((r) => r.state === "AWAITING");
  const accepted = rows.filter((r) => r.state === "ACCEPTED");
  const exposure = rows.reduce(
    (s, r) => s + Number(r.summary.financial.overdue_amount),
    0,
  );
  return (
    <>
      <PageHeader
        eyebrow="RECOVERY & LEGAL"
        title="Referrals"
        description="Cases collections has handed to you for review. Recording a decision never starts a legal or recovery action."
      />
      <QueryState query={query}>
        <KpiGrid>
          <Kpi
            label="Awaiting review"
            value={waiting.length}
            icon="flag"
            tone={waiting.length ? "warn" : "default"}
          />
          <Kpi label="Accepted" value={accepted.length} icon="check" />
          <Kpi
            label="Overdue in referrals"
            value={money(String(exposure))}
            icon="wallet"
          />
          <Kpi label="Total referrals" value={rows.length} icon="briefcase" />
        </KpiGrid>
        <Panel
          title="Waiting for your review"
          description="Oldest priority first"
          action={
            <Link className="ws-link-button" href="/recovery-review/referrals">
              All referrals
            </Link>
          }
        >
          {waiting.length === 0 ? (
            <div className="ws-pad ws-muted">
              Nothing is waiting. New referrals from collections appear here.
            </div>
          ) : (
            waiting.slice(0, 5).map((r) => {
              const esc = latestRecoveryEscalation(r.detail?.escalations);
              return (
                <div className="ws-list-row" key={r.summary.case_id}>
                  <div>
                    <Link
                      className="ws-link-button"
                      href={`/recovery-review/referrals/${r.summary.case_id}`}
                    >
                      {r.summary.customer.display_name}
                    </Link>
                    <p>
                      {r.summary.case_number} ·{" "}
                      {money(r.summary.financial.overdue_amount)} ·{" "}
                      {r.summary.financial.dpd} DPD
                      {esc ? ` · referred ${dateTime(esc.escalated_at)}` : ""}
                    </p>
                    {esc && <p className="ws-muted">{esc.reason}</p>}
                  </div>
                  <Chip value={r.summary.priority} />
                </div>
              );
            })
          )}
        </Panel>
      </QueryState>
    </>
  );
}
