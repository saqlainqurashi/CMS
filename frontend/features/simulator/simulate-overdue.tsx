"use client";
import { useState } from "react";
import Link from "next/link";
import { TriangleAlert } from "lucide-react";
import { Notice, QueryState } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { CaseStatus } from "./case-status";
import {
  day,
  money,
  useOverdueScenarios,
  useSimMutation,
  type OverdueScenario,
  type SimulateOverdueResult,
} from "@/lib/simulator/api";

/**
 * Demo control: make ONE customer's loan realistically late. The bank only reports facts (installments that fell due, an optional part
 * payment); Delinquency derives DPD and Collections decides whether a case opens. The dialog explains that before anything happens.
 */
export function SimulateOverdueDialog({
  accountId,
  accountNumber,
  customerName,
  onClose,
}: {
  accountId: string;
  accountNumber: string;
  customerName?: string;
  onClose: () => void;
}) {
  const [dueDate, setDueDate] = useState("");
  const preview = useOverdueScenarios(accountId, dueDate || undefined);
  const run = useSimMutation<
    { scenario: string; due_date?: string },
    SimulateOverdueResult
  >(() => `accounts/${accountId}/simulate-overdue`);
  const [picked, setPicked] = useState<string | null>(null);
  const all = preview.data?.scenarios ?? [];
  const list = all.filter((s) => s.scenario !== "CUSTOM");
  const custom = all.find((s) => s.scenario === "CUSTOM");
  const today = preview.data?.business_date;
  const daysBack = (n: number) => {
    if (!today) return "";
    const d = new Date(`${today}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() - n);
    return d.toISOString().slice(0, 10);
  };
  const chosen: OverdueScenario | undefined =
    all.find((s) => s.scenario === picked) ?? list.find((s) => s.feasible);
  const done = run.data;

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Simulate overdue"
      description={`${accountNumber}${customerName ? ` · ${customerName}` : ""}`}
      wide
    >
      {done ? (
        <>
          <div className="dialog-body" style={{ display: "grid", gap: 14 }}>
            <Notice
              message={`${done.plan.label}: ${done.installment_due_events} installment(s) reported overdue${
                done.payment
                  ? ` and a part payment of ${money(done.payment.amount)} posted`
                  : ""
              }. Overdue now ${money(done.account.overdue_amount)}.`}
            />
            <p className="ws-muted">
              The facts are committed in the bank and travel through Kafka to
              Delinquency and Collections. Watch the stages in the integration
              monitor.{" "}
              {done.plan.expected_case
                ? `A case should appear for the ${done.plan.team_name} supervisor under Incoming cases.`
                : "This stays below the collection threshold, so no case is expected."}
            </p>
            {done.plan.expected_case && (
              <CaseStatus accountId={accountId} variant="full" />
            )}
          </div>
          <div className="dialog-footer">
            <Link
              className="ws-link-button"
              href={`/cbs/monitor?account=${accountId}`}
              onClick={onClose}
            >
              Open integration monitor
            </Link>
            <Link
              className="ws-link-button"
              href={`/cbs/accounts/${accountId}`}
              onClick={onClose}
            >
              Open loan
            </Link>
            <Button onClick={onClose}>Done</Button>
          </div>
        </>
      ) : (
        <QueryState query={preview}>
          <div className="dialog-body" style={{ display: "grid", gap: 16 }}>
            <p className="ws-muted" style={{ margin: 0 }}>
              Pick how this account stops paying. Only this loan changes: its
              schedule moves earlier, so each outcome is computed from its real
              installments. The simulated date and every other account stay
              untouched.
            </p>
            <div
              role="radiogroup"
              aria-label="Overdue scenario"
              className="scn-list"
            >
              {list.map((s) => (
                <label
                  key={s.scenario}
                  className={`scn-card${chosen?.scenario === s.scenario ? " is-selected" : ""}${s.feasible ? "" : " is-disabled"}`}
                >
                  <input
                    type="radio"
                    name="scenario"
                    disabled={!s.feasible}
                    checked={chosen?.scenario === s.scenario}
                    onChange={() => setPicked(s.scenario)}
                  />
                  <span className="scn-main">
                    <span className="scn-title">
                      <strong>{s.label}</strong>
                      {s.feasible && (
                        <span className="scn-pill">{s.bucket}</span>
                      )}
                    </span>
                    <small className="scn-story">{s.story}</small>
                    {s.feasible ? (
                      <span className="scn-metrics">
                        <span>
                          <b>{s.dpd}</b> days late
                        </span>
                        <span>
                          <b>{s.missed?.length}</b> installment(s)
                        </span>
                        <span>
                          <b>{money(s.overdue_amount)}</b> overdue
                        </span>
                      </span>
                    ) : (
                      <small className="scn-why">Unavailable: {s.reason}</small>
                    )}
                  </span>
                </label>
              ))}
            </div>
            <div
              className={`scn-card scn-custom${chosen?.scenario === "CUSTOM" ? " is-selected" : ""}`}
            >
              <input
                type="radio"
                name="scenario"
                aria-label="Custom date"
                disabled={!custom?.feasible}
                checked={chosen?.scenario === "CUSTOM"}
                onChange={() => setPicked("CUSTOM")}
              />
              <span className="scn-main">
                <span className="scn-title">
                  <strong>Custom date</strong>
                  {custom?.feasible && (
                    <span className="scn-pill">{custom.bucket}</span>
                  )}
                </span>
                <small className="scn-story">
                  Choose the date the oldest unpaid installment fell due; days
                  past due follow from the simulated date
                  {today ? ` (${day(today)})` : ""}. Use it to test thresholds
                  such as automatic agent assignment.
                </small>
                <span className="scn-custom-controls">
                  <label className="scn-date">
                    <span>Installment fell due on</span>
                    <input
                      type="date"
                      value={dueDate}
                      max={daysBack(1)}
                      onChange={(e) => {
                        setDueDate(e.target.value);
                        setPicked("CUSTOM");
                      }}
                    />
                  </label>
                  <span
                    className="scn-quick"
                    role="group"
                    aria-label="Quick picks"
                  >
                    <span>Quick pick:</span>
                    {[
                      [5, "early follow-up"],
                      [8, "agent assigned"],
                      [15, "agent assigned"],
                    ].map(([n, note]) => (
                      <button
                        key={n}
                        type="button"
                        className="scn-quick-btn"
                        onClick={() => {
                          setDueDate(daysBack(Number(n)));
                          setPicked("CUSTOM");
                        }}
                      >
                        {n} days <small>{note}</small>
                      </button>
                    ))}
                  </span>
                </span>
                {custom?.feasible ? (
                  <span className="scn-metrics">
                    <span>
                      <b>{custom.dpd}</b> days past due
                    </span>
                    <span>
                      <b>{custom.missed?.length}</b> installment(s)
                    </span>
                    <span>
                      <b>{money(custom.overdue_amount)}</b> overdue
                    </span>
                  </span>
                ) : (
                  dueDate &&
                  custom && (
                    <small className="scn-why">
                      Unavailable: {custom.reason}
                    </small>
                  )
                )}
                {custom?.feasible && (
                  <small className="scn-assign">
                    {custom.assign_note} A due date on a weekend or holiday
                    moves to the next business day, so the real count can be a
                    day less.
                  </small>
                )}
              </span>
            </div>
            {chosen?.feasible && (
              <div className="scn-explain" role="note">
                <strong>What will happen</strong>
                <ol>
                  <li>
                    {accountNumber}&apos;s schedule moves earlier so installment{" "}
                    {chosen.missed?.join(", ")} fell due before{" "}
                    {day(preview.data?.business_date)} and is unpaid.
                  </li>
                  {chosen.partial_payment &&
                    Number(chosen.partial_payment) > 0 && (
                      <li>
                        The account pays {money(chosen.partial_payment)} against
                        the oldest installment.
                      </li>
                    )}
                  <li>
                    The bank records {chosen.missed?.length} installment-due
                    event(s). Overdue: {money(chosen.overdue_amount)}, about{" "}
                    {chosen.dpd} days past due ({chosen.bucket}).
                  </li>
                  <li>
                    Delinquency calculates DPD and eligibility; Collections
                    decides about a case. {chosen.case_note}
                  </li>
                  {chosen.assign_note && <li>{chosen.assign_note}</li>}
                </ol>
              </div>
            )}
            <p className="scn-warn">
              <TriangleAlert size={15} aria-hidden /> This cannot be undone: the
              simulated bank only moves forward. Use Data seeding to start over.
            </p>
            <Notice error={run.error} />
          </div>
          <div className="dialog-footer">
            <Button variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button
              disabled={!chosen?.feasible || run.isPending}
              onClick={() =>
                chosen &&
                run.mutate(
                  chosen.scenario === "CUSTOM"
                    ? { scenario: "CUSTOM", due_date: dueDate }
                    : { scenario: chosen.scenario },
                )
              }
            >
              Confirm and create overdue
            </Button>
          </div>
        </QueryState>
      )}
    </Dialog>
  );
}
