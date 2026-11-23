"use client";
import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, Undo2 } from "lucide-react";
import { Notice, PageHeader, Panel, QueryState } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import {
  day,
  money,
  newKey,
  stamp,
  useAccount,
  useDelinquencyState,
  useFlows,
  useSimMutation,
} from "@/lib/simulator/api";
import { AdvanceDate } from "./advance-date";
import { SimulateOverdueDialog } from "./simulate-overdue";
import { CaseLink, DemoBanner, FlowStages, StatusChip } from "./common";
import { AccountTrail } from "./trail";
import { groupName } from "@/lib/products";

export function RepaymentSimulator({ id }: { id: string }) {
  const account = useAccount(id);
  const dq = useDelinquencyState(id);
  const flows = useFlows({ account_id: id, limit: 8, offset: 0 });
  const [overdueOpen, setOverdueOpen] = useState(false);
  const close = useSimMutation<void>(() => `accounts/${id}`, "DELETE");
  const a = account.data;
  const d = dq.data?.snapshot;
  const overdue = Number(a?.overdue_amount ?? 0);
  return (
    <>
      <PageHeader
        eyebrow="BANKING SIMULATOR"
        title={
          a
            ? `${a.account_number} · ${a.customer.full_name}`
            : "Repayment simulator"
        }
        description="Move simulated time and post payments. You never create delinquency or a case directly: the bank reports facts and the CMS reacts."
        actions={
          <>
            {a && !a.seeded && a.status === "ACTIVE" && (
              <Button variant="outline" onClick={() => setOverdueOpen(true)}>
                Simulate overdue
              </Button>
            )}
            {a && !a.seeded && a.status === "ACTIVE" && overdue === 0 && (
              <Button
                variant="outline"
                disabled={close.isPending}
                onClick={() => close.mutate()}
                title="Closes the account once every installment is settled"
              >
                Close account
              </Button>
            )}
            <Link href="/cbs/accounts">
              <Button variant="outline">
                <ArrowLeft size={15} /> All accounts
              </Button>
            </Link>
          </>
        }
      />
      <DemoBanner />
      {a?.product && (
        <p className="ws-muted" style={{ margin: "0 0 12px" }}>
          Product type:{" "}
          <strong>{a.product.family ?? a.product.product_name}</strong>
          {groupName(a.product.business_group)
            ? ` · ${groupName(a.product.business_group)}`
            : ""}{" "}
          <span className="mono">({a.product.product_code})</span>
        </p>
      )}
      {overdueOpen && a && (
        <SimulateOverdueDialog
          accountId={id}
          accountNumber={a.account_number}
          customerName={a.customer.full_name}
          onClose={() => setOverdueOpen(false)}
        />
      )}
      <Notice error={close.error} />
      <QueryState query={account}>
        {a && (
          <>
            <KpiGrid>
              <Kpi
                label="Simulated date"
                value={day(a.business_date)}
                icon="history"
              />
              <Kpi
                label="Outstanding principal"
                value={money(a.outstanding_balance)}
                icon="wallet"
              />
              <Kpi
                label="Overdue amount (bank)"
                value={money(a.overdue_amount)}
                icon="alert"
                tone={overdue ? "bad" : "good"}
                hint={`${a.overdue_installments} installment(s)`}
              />
              <Kpi
                label="DPD (Delinquency Service)"
                value={d ? d.dpd : dq.isPending ? "…" : "not evaluated"}
                icon="flag"
                tone={d && d.dpd > 0 ? "bad" : "default"}
                hint={
                  d
                    ? `${d.bucket.replaceAll("_", " ")} · ${d.is_collection_eligible ? "collection-eligible" : "not eligible"}`
                    : "derived downstream, never here"
                }
              />
            </KpiGrid>
            <div className="ws-grid-2">
              <Panel
                title="Controls"
                description="Time and payments are the only levers."
              >
                <div className="ws-pad" style={{ display: "grid", gap: 18 }}>
                  <AdvanceDate />
                  {a.status === "CLOSED" ? (
                    <p className="info-banner" role="status">
                      <strong>Loan completed and paid out.</strong> Fully repaid
                      {a.closed_date ? ` on ${day(a.closed_date)}` : ""}
                      {a.close_reason
                        ? ` (${a.close_reason.replaceAll("_", " ").toLowerCase()})`
                        : ""}
                      ; the account is closed and accepts no further payments.
                    </p>
                  ) : a.seeded ? (
                    <p className="info-banner" role="note">
                      This account was created by the data seeder, so it is
                      read-only here. Create a simulator account and loan to
                      miss installments and post payments.
                    </p>
                  ) : (
                    <>
                      <MissInstallment accountId={id} />
                      <PaymentControls
                        accountId={id}
                        overdue={overdue}
                        payoff={a.schedule.reduce(
                          (sum, r) => sum + Number(r.remaining),
                          0,
                        )}
                      />
                    </>
                  )}
                </div>
              </Panel>
              <Panel
                title="Integration journey"
                description="Latest events for this account, from backend-reported state."
              >
                <div className="ws-pad" style={{ display: "grid", gap: 12 }}>
                  {flows.data?.items.length ? (
                    flows.data.items.map((f) => (
                      <div
                        key={f.event_id}
                        style={{
                          borderBottom: "1px solid rgba(0,0,0,.06)",
                          paddingBottom: 8,
                        }}
                      >
                        <div
                          style={{
                            display: "flex",
                            gap: 8,
                            alignItems: "center",
                            flexWrap: "wrap",
                          }}
                        >
                          <strong>{f.event_type.replaceAll("_", " ")}</strong>{" "}
                          <small>#{f.account_sequence}</small>{" "}
                          <StatusChip value={f.status} />{" "}
                          <CaseLink id={f.case_id} />
                        </div>
                        <FlowStages flow={f} />
                      </div>
                    ))
                  ) : (
                    <p className="ws-muted">
                      No events have left the bank for this account yet.
                    </p>
                  )}
                  <Link
                    className="ws-link-button"
                    href={`/cbs/monitor?account=${id}`}
                  >
                    Open in integration monitor
                  </Link>
                </div>
              </Panel>
            </div>
            <Panel
              title="Transaction trail"
              description="Every fact on this loan as its own timestamped row, with overdue, paid, upcoming and outstanding as they stood after it."
            >
              <div className="ws-pad">
                <AccountTrail accountId={id} />
              </div>
            </Panel>
            <Panel title="Repayment schedule" description={a.assumptions}>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>DUE DATE</th>
                      <th>AMOUNT</th>
                      <th>PAID</th>
                      <th>REMAINING</th>
                      <th>LAST PAYMENT</th>
                      <th>STATUS</th>
                    </tr>
                  </thead>
                  <tbody>
                    {a.schedule.map((r) => (
                      <tr key={r.installment_no}>
                        <td>{r.installment_no}</td>
                        <td>
                          {day(r.effective_due_date)}
                          {r.effective_due_date !== r.due_date && (
                            <small className="ws-muted">
                              {" "}
                              (contract {day(r.due_date)})
                            </small>
                          )}
                        </td>
                        <td className="ws-num">{money(r.amount)}</td>
                        <td className="ws-num">{money(r.paid)}</td>
                        <td className="ws-num">{money(r.remaining)}</td>
                        <td>
                          {r.last_payment_date ? day(r.last_payment_date) : "—"}
                        </td>
                        <td>
                          <StatusChip value={r.status} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
            <Payments accountId={id} rows={a.payments} readOnly={!!a.seeded} />
          </>
        )}
      </QueryState>
    </>
  );
}

function MissInstallment({ accountId }: { accountId: string }) {
  const m = useSimMutation<
    { account_id: string; days_past_due: number },
    { business_date: string }
  >(() => "business-date/simulate-missed-installment");
  return (
    <div>
      <Button
        variant="outline"
        disabled={m.isPending}
        onClick={() => m.mutate({ account_id: accountId, days_past_due: 1 })}
      >
        Simulate missed installment
      </Button>
      <p className="field-help" style={{ marginTop: 6 }}>
        Moves the timeline to one day after the oldest unpaid due date. It does
        not mark anything delinquent: the date passing is the only cause.
      </p>
      <Notice
        error={m.error}
        message={
          m.data ? `Timeline moved to ${day(m.data.business_date)}` : undefined
        }
      />
    </div>
  );
}

function PaymentControls({
  accountId,
  overdue,
  payoff,
}: {
  accountId: string;
  overdue: number;
  payoff: number;
}) {
  const [amount, setAmount] = useState("");
  const [confirming, setConfirming] = useState(false);
  const pay = useSimMutation<
    { kind: string; amount?: string; idempotency_key: string },
    { amount: string; duplicate: boolean; completed?: boolean }
  >(() => `accounts/${accountId}/payments`);
  const send = (kind: string, amt?: string) =>
    pay.mutate({ kind, amount: amt, idempotency_key: newKey() });
  return (
    <div style={{ display: "grid", gap: 8 }}>
      <strong>Record payment</strong>
      <div
        style={{ display: "flex", gap: 8, alignItems: "end", flexWrap: "wrap" }}
      >
        <label className="field" style={{ maxWidth: 180 }}>
          <span>Partial amount (PKR)</span>
          <input
            type="number"
            min={1}
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
        </label>
        <Button
          variant="outline"
          disabled={!amount || pay.isPending}
          onClick={() => send("PARTIAL", amount)}
        >
          Record partial payment
        </Button>
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <Button
          variant="outline"
          disabled={pay.isPending}
          onClick={() => send("FULL_INSTALLMENT")}
        >
          Pay next installment in full
        </Button>
        <Button
          disabled={pay.isPending || overdue <= 0}
          onClick={() => send("OVERDUE_SETTLEMENT")}
        >
          Settle all overdue
        </Button>
      </div>
      <div
        style={{
          display: "flex",
          gap: 8,
          flexWrap: "wrap",
          alignItems: "center",
          borderTop: "1px solid #edf0f2",
          paddingTop: 10,
        }}
      >
        {confirming ? (
          <>
            <Button
              disabled={pay.isPending}
              onClick={() => {
                send("FULL_PAYOFF");
                setConfirming(false);
              }}
            >
              Confirm: pay out {money(payoff)}
            </Button>
            <Button variant="ghost" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </>
        ) : (
          <Button
            variant="outline"
            disabled={pay.isPending || payoff <= 0}
            onClick={() => setConfirming(true)}
            title="Pays every remaining installment and completes the loan"
          >
            Pay off entire loan
          </Button>
        )}
        <small className="ws-muted">
          Settles all {money(payoff)} still owed and completes the loan.
        </small>
      </div>
      <Notice
        error={pay.error}
        message={
          pay.data
            ? `Payment of ${money(pay.data.amount)} posted${pay.data.duplicate ? " (duplicate submission ignored)" : ""}${pay.data.completed ? ". The loan is now completed and paid out." : ""}`
            : undefined
        }
      />
    </div>
  );
}

function Payments({
  accountId,
  rows,
  readOnly = false,
}: {
  accountId: string;
  rows: import("@/lib/simulator/api").PaymentRow[];
  readOnly?: boolean;
}) {
  const reverse = useSimMutation<{
    txn: string;
    idempotency_key: string;
    reason: string;
  }>(
    (b) => `accounts/${accountId}/payments/${b.txn}/reverse`,
    "POST",
    ({ idempotency_key, reason }) => ({ idempotency_key, reason }),
  );
  return (
    <Panel
      title="Payment history"
      description="Each posting is a transaction with allocations; reversals are separate postings."
    >
      <Notice error={reverse.error} />
      {rows.length ? (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>INITIATED</th>
                <th>POSTED</th>
                <th>EFFECTIVE</th>
                <th>TYPE</th>
                <th>AMOUNT</th>
                <th>CONTEXT</th>
                <th>STATUS</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.transaction_id}>
                  <td>{stamp(p.initiated_at)}</td>
                  <td>{stamp(p.posted_at)}</td>
                  <td>{day(p.effective_date)}</td>
                  <td>{p.txn_type === "REVERSAL" ? "Reversal" : "Payment"}</td>
                  <td className="ws-num">{money(p.amount)}</td>
                  <td>
                    {p.payment_context.replaceAll("_", " ").toLowerCase()}
                  </td>
                  <td>
                    <StatusChip value={p.reversed ? "REVERSED" : p.status} />
                  </td>
                  <td style={{ textAlign: "right" }}>
                    {!readOnly && p.txn_type === "PAYMENT" && !p.reversed && (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={reverse.isPending}
                        onClick={() =>
                          reverse.mutate({
                            txn: p.transaction_id,
                            idempotency_key: newKey(),
                            reason: "RETURNED_CHEQUE",
                          })
                        }
                      >
                        <Undo2 size={14} /> Reverse
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="ws-pad ws-muted">No payments yet.</p>
      )}
    </Panel>
  );
}
