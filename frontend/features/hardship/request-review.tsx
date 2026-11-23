"use client";
import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, Check, FileCheck2, FileX2 } from "lucide-react";
import { Field, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Progress } from "@/components/workspace/charts";
import { Status } from "@/components/workspace/status";
import { DetailList } from "@/components/workspace/timeline";
import { pkr, shortDate } from "@/lib/demo/format";
import { caseById } from "@/lib/demo/portfolio";
import { instalment, type HardshipRequest, type Relief } from "./data";

type Outcome = "Approved" | "Declined" | "More info needed";
const MESSAGES: Record<Outcome, string> = {
  Approved:
    "Plan approved and queued for the servicing system (demo only — nothing was sent).",
  Declined: "Request declined; the customer is notified (demo only).",
  "More info needed": "Information requested from the customer (demo only).",
};

export function RequestReview({ request }: { request: HardshipRequest }) {
  const c = caseById(request.caseId)!;
  const [relief, setRelief] = useState<Relief>(request.relief);
  const [tenor, setTenor] = useState(24);
  const [rate, setRate] = useState(relief === "Reduce instalment" ? 6 : 12);
  const [holiday, setHoliday] = useState(relief === "Payment holiday" ? 2 : 0);
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  const disposable = request.monthlyIncome - request.monthlyExpenses;
  // Arrears are capitalised into the restructured balance, as in the synthetic restructuring rules.
  const principal = c.outstanding;
  const proposed = instalment(principal, rate, Math.max(1, tenor - holiday));
  const burden = (x: number) => Math.round((x / Math.max(disposable, 1)) * 100);
  const currentBurden = burden(c.installment);
  const proposedBurden = burden(proposed);
  const tone = (b: number) => (b <= 60 ? "good" : b <= 100 ? "warn" : "bad");
  const locked = outcome !== null;

  return (
    <>
      <Link href="/hardship/requests" className="ws-back">
        <ArrowLeft size={14} /> Back to requests
      </Link>
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            {request.id} · {c.accountNumber}
          </div>
          <h1>{c.customer}</h1>
          <p>
            {request.reason} · submitted {shortDate(request.submittedOn)} ·{" "}
            {c.product}
          </p>
        </div>
        <Status
          value={outcome ?? request.status}
          tone={
            outcome === "Approved"
              ? "green"
              : outcome === "Declined"
                ? "red"
                : outcome
                  ? "amber"
                  : undefined
          }
        />
      </div>
      {outcome && (
        <div className="ws-callout" role="status">
          <Check size={16} />
          <div>{MESSAGES[outcome]}</div>
        </div>
      )}
      <div className="ws-callout ws-callout-warn">
        <div>
          <strong>Customer statement:</strong> {request.statement}
        </div>
      </div>

      <KpiGrid>
        <Kpi label="Monthly income" value={pkr(request.monthlyIncome)} />
        <Kpi label="Monthly expenses" value={pkr(request.monthlyExpenses)} />
        <Kpi
          label="Disposable income"
          value={pkr(disposable)}
          tone={disposable > 0 ? "good" : "bad"}
          hint={`${request.dependants} dependants`}
        />
        <Kpi
          label="Overdue"
          value={pkr(c.overdue)}
          tone="warn"
          hint={`${c.dpd} days past due`}
        />
      </KpiGrid>

      <div className="ws-grid-21">
        <Panel
          title="Plan builder"
          description="Adjust the terms to find an affordable instalment"
        >
          <div className="ws-pad ws-form">
            <div className="ws-form-2">
              <Field label="Relief type">
                <select
                  value={relief}
                  disabled={locked}
                  onChange={(e) => setRelief(e.target.value as Relief)}
                >
                  <option>Reduce instalment</option>
                  <option>Extend tenor</option>
                  <option>Payment holiday</option>
                </select>
              </Field>
              <Field label="New tenor (months)">
                <input
                  type="number"
                  min={6}
                  max={60}
                  value={tenor}
                  disabled={locked}
                  onChange={(e) => setTenor(Number(e.target.value))}
                />
              </Field>
              <Field label="Annual markup (%)">
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  max={30}
                  value={rate}
                  disabled={locked}
                  onChange={(e) => setRate(Number(e.target.value))}
                />
              </Field>
              <Field label="Payment holiday (months)">
                <input
                  type="number"
                  min={0}
                  max={6}
                  value={holiday}
                  disabled={locked}
                  onChange={(e) => setHoliday(Number(e.target.value))}
                />
              </Field>
            </div>
            <div className="table-scroll">
              <table aria-label="Current and proposed terms">
                <thead>
                  <tr>
                    <th>TERM</th>
                    <th className="ws-right">CURRENT</th>
                    <th className="ws-right">PROPOSED</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Monthly instalment</td>
                    <td className="ws-right ws-num">{pkr(c.installment)}</td>
                    <td className="ws-right ws-num">
                      <strong>{pkr(proposed)}</strong>
                    </td>
                  </tr>
                  <tr>
                    <td>Balance restructured</td>
                    <td className="ws-right ws-num">{pkr(c.outstanding)}</td>
                    <td className="ws-right ws-num">{pkr(principal)}</td>
                  </tr>
                  <tr>
                    <td>Share of disposable income</td>
                    <td className="ws-right ws-num">{currentBurden}%</td>
                    <td className="ws-right ws-num">
                      <strong>{proposedBurden}%</strong>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div>
              <div className="ws-muted" style={{ marginBottom: 6 }}>
                Affordability of the proposed instalment ({proposedBurden}% of
                disposable income)
              </div>
              <Progress
                value={Math.min(proposedBurden, 100)}
                label="Affordability"
                tone={tone(proposedBurden)}
              />
            </div>
          </div>
        </Panel>
        <div className="ws-stack">
          <Panel title="Supporting documents">
            {request.documents.map((d) => (
              <div className="ws-list-row" key={d.name}>
                <span className="ws-inline">
                  {d.verified ? (
                    <FileCheck2 size={16} aria-hidden />
                  ) : (
                    <FileX2 size={16} aria-hidden />
                  )}
                  {d.name}
                </span>
                <Status
                  value={d.verified ? "Verified" : "Unverified"}
                  tone={d.verified ? "green" : "amber"}
                />
              </div>
            ))}
          </Panel>
          <Panel title="Decision">
            <div className="ws-pad ws-form">
              <Field label="Officer note">
                <textarea
                  disabled={locked}
                  placeholder="Basis for the decision…"
                />
              </Field>
              <Button disabled={locked} onClick={() => setOutcome("Approved")}>
                Approve plan
              </Button>
              <Button
                variant="outline"
                disabled={locked}
                onClick={() => setOutcome("More info needed")}
              >
                Request more information
              </Button>
              <Button
                variant="destructive"
                disabled={locked}
                onClick={() => setOutcome("Declined")}
              >
                Decline
              </Button>
            </div>
          </Panel>
          <Panel title="Account">
            <div className="ws-pad">
              <DetailList
                items={[
                  { label: "Outstanding", value: pkr(c.outstanding) },
                  { label: "Instalment", value: pkr(c.installment) },
                  { label: "Last payment", value: shortDate(c.lastPayment) },
                  { label: "City", value: c.city },
                ]}
              />
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}
