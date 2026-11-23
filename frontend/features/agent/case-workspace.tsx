"use client";
import { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  CalendarClock,
  Handshake,
  MessageSquarePlus,
  Phone,
  Mail,
  MapPin,
} from "lucide-react";
import { Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/shared";
import { Kpi, KpiGrid } from "@/components/workspace/kpi";
import { Status } from "@/components/workspace/status";
import {
  DetailList,
  Timeline,
  type TimelineItem,
} from "@/components/workspace/timeline";
import { TabSet } from "@/components/workspace/tabs";
import { FormDialog, str } from "@/components/workspace/form-dialog";
import { useFlash } from "@/components/workspace/use-flash";
import { DEMO_TODAY, pkr, shortDate, shortDateTime } from "@/lib/demo/format";
import {
  interactionsFor,
  promises as allPromises,
  type CollectionCase,
  type Interaction,
  type PromiseToPay,
} from "@/lib/demo/portfolio";

type Dialogs = "interaction" | "ptp" | "followup" | null;

const CHANNELS = ["Call", "SMS", "Email", "Field visit"] as const;
const OUTCOMES = [
  "Promise to pay",
  "Reached – callback",
  "No answer",
  "Dispute raised",
  "Wrong number",
  "Refused to pay",
];

export function CaseWorkspace({ item }: { item: CollectionCase }) {
  const [dialog, setDialog] = useState<Dialogs>(null);
  const [interactions, setInteractions] = useState<Interaction[]>(() =>
    interactionsFor(item.id),
  );
  const [promises, setPromises] = useState<PromiseToPay[]>(() =>
    allPromises.filter((p) => p.caseId === item.id),
  );
  const [followUp, setFollowUp] = useState<string | null>(null);
  const { flash, node } = useFlash();

  const timeline: TimelineItem[] = interactions.map((i) => ({
    id: i.id,
    title: `${i.channel} · ${i.outcome}`,
    detail: i.note,
    when: shortDateTime(i.when),
    meta: i.by,
    tone:
      i.outcome === "Promise to pay"
        ? "good"
        : i.outcome === "Dispute raised" || i.outcome === "Refused to pay"
          ? "bad"
          : "info",
  }));

  const arrears = {
    principal: Math.round(item.overdue * 0.72),
    markup: Math.round(item.overdue * 0.22),
    fees:
      item.overdue -
      Math.round(item.overdue * 0.72) -
      Math.round(item.overdue * 0.22),
  };

  return (
    <>
      <Link href="/agent/cases" className="ws-back">
        <ArrowLeft size={14} /> Back to my cases
      </Link>
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            {item.id} · {item.accountNumber}
          </div>
          <h1>{item.customer}</h1>
          <p>
            {item.product} · {item.city} ·{" "}
            <span className="mono">{item.customerRef}</span>
          </p>
        </div>
        <div className="page-actions ws-actions">
          <Status value={item.status} />
          <Status value={item.priority} />
        </div>
      </div>
      {node}
      <div className="ws-actions" style={{ marginBottom: 20 }}>
        <Button onClick={() => setDialog("interaction")}>
          <MessageSquarePlus size={16} /> Record interaction
        </Button>
        <Button variant="outline" onClick={() => setDialog("ptp")}>
          <Handshake size={16} /> Register promise to pay
        </Button>
        <Button variant="outline" onClick={() => setDialog("followup")}>
          <CalendarClock size={16} /> Schedule follow-up
        </Button>
      </div>

      <KpiGrid>
        <Kpi
          label="Days past due"
          value={item.dpd}
          tone={item.dpd > 60 ? "bad" : item.dpd > 30 ? "warn" : "default"}
          hint={`${item.bucket} bucket`}
        />
        <Kpi
          label="Overdue amount"
          value={pkr(item.overdue)}
          icon="wallet"
          tone="warn"
        />
        <Kpi label="Outstanding" value={pkr(item.outstanding)} icon="bank" />
        <Kpi label="Instalment" value={pkr(item.installment)} hint="Monthly" />
        <Kpi
          label="Last payment"
          value={shortDate(item.lastPayment)}
          hint={`Last contact ${shortDate(item.lastContact)}`}
        />
      </KpiGrid>

      {followUp && (
        <div className="ws-callout" role="status">
          <CalendarClock size={16} /> Follow-up scheduled for {followUp}.
        </div>
      )}

      <div className="ws-grid-21">
        <TabSet
          label="Case details"
          tabs={[
            {
              id: "history",
              label: "Interactions",
              count: interactions.length,
              content: (
                <Panel title="Contact history" description="Newest first">
                  <div className="ws-pad">
                    <Timeline items={timeline} />
                  </div>
                </Panel>
              ),
            },
            {
              id: "ptp",
              label: "Promises",
              count: promises.length,
              content: (
                <Panel
                  title="Promises to pay"
                  description="Commitments made by this customer"
                >
                  {promises.length === 0 ? (
                    <div className="ws-pad ws-muted">
                      No promises registered yet.
                    </div>
                  ) : (
                    promises.map((p) => (
                      <div className="ws-list-row" key={p.id}>
                        <div>
                          <strong>{pkr(p.amount)}</strong>
                          <p>
                            Due {shortDate(p.dueDate)} · registered{" "}
                            {shortDate(p.createdOn)}
                          </p>
                        </div>
                        <Status value={p.status} />
                      </div>
                    ))
                  )}
                </Panel>
              ),
            },
            {
              id: "account",
              label: "Account & arrears",
              content: (
                <Panel
                  title="Arrears breakdown"
                  description="Components of the overdue amount"
                >
                  <div className="ws-pad ws-stack">
                    <DetailList
                      items={[
                        {
                          label: "Principal overdue",
                          value: pkr(arrears.principal),
                        },
                        { label: "Markup overdue", value: pkr(arrears.markup) },
                        { label: "Late fees", value: pkr(arrears.fees) },
                        { label: "Product", value: item.product },
                        {
                          label: "Account",
                          value: (
                            <span className="mono">{item.accountNumber}</span>
                          ),
                        },
                        { label: "As of", value: shortDate(DEMO_TODAY) },
                      ]}
                    />
                  </div>
                </Panel>
              ),
            },
          ]}
        />
        <Panel title="Customer contact" description="Fictional contact details">
          <div className="ws-pad ws-stack">
            <div className="ws-list-row" style={{ padding: 0, border: 0 }}>
              <span className="ws-inline">
                <Phone size={14} aria-hidden />{" "}
                <span className="mono">{item.phone}</span>
              </span>
            </div>
            <div className="ws-list-row" style={{ padding: 0, border: 0 }}>
              <span className="ws-inline">
                <Mail size={14} aria-hidden />{" "}
                <span className="mono">{item.email}</span>
              </span>
            </div>
            <div className="ws-list-row" style={{ padding: 0, border: 0 }}>
              <span className="ws-inline">
                <MapPin size={14} aria-hidden /> {item.city}, Punjab
              </span>
            </div>
            <div className="ws-callout">
              <div>
                Suggested next step: <strong>{item.nextAction}</strong> on{" "}
                {shortDate(item.nextActionDate)}.
              </div>
            </div>
          </div>
        </Panel>
      </div>

      <FormDialog
        open={dialog === "interaction"}
        onOpenChange={(o) => !o && setDialog(null)}
        title="Record interaction"
        description={`Log contact with ${item.customer}`}
        submitLabel="Save interaction"
        onSubmit={(d) => {
          setInteractions((list) => [
            {
              id: `new-${list.length}`,
              when: `${DEMO_TODAY}T10:30:00+05:00`,
              channel: str(d, "channel") as Interaction["channel"],
              outcome: str(d, "outcome"),
              note: str(d, "note") || "No notes added.",
              by: "You",
            },
            ...list,
          ]);
          flash("Interaction recorded (demo only — not saved).");
        }}
      >
        <div className="ws-form-2">
          <Field label="Channel">
            <select name="channel">
              {CHANNELS.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </Field>
          <Field label="Outcome">
            <select name="outcome">
              {OUTCOMES.map((o) => (
                <option key={o}>{o}</option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="Notes">
          <textarea name="note" placeholder="What was discussed?" />
        </Field>
      </FormDialog>

      <FormDialog
        open={dialog === "ptp"}
        onOpenChange={(o) => !o && setDialog(null)}
        title="Register promise to pay"
        description={`Customer commitment for ${item.accountNumber}`}
        submitLabel="Register promise"
        onSubmit={(d) => {
          setPromises((list) => [
            {
              id: `PTP-new-${list.length}`,
              caseId: item.id,
              amount: Number(str(d, "amount")) || item.overdue,
              dueDate: str(d, "date") || DEMO_TODAY,
              status: "Open",
              createdOn: DEMO_TODAY,
            },
            ...list,
          ]);
          flash("Promise to pay registered (demo only — not saved).");
        }}
      >
        <div className="ws-form-2">
          <Field label="Promised amount (PKR)">
            <input name="amount" type="number" defaultValue={item.overdue} />
          </Field>
          <Field label="Promise date">
            <input name="date" type="date" defaultValue={DEMO_TODAY} />
          </Field>
        </div>
        <Field label="Payment channel">
          <select name="mode">
            <option>Branch deposit</option>
            <option>Mobile banking</option>
            <option>Online transfer</option>
            <option>Salary deduction</option>
          </select>
        </Field>
        <Field label="Notes">
          <textarea name="note" />
        </Field>
      </FormDialog>

      <FormDialog
        open={dialog === "followup"}
        onOpenChange={(o) => !o && setDialog(null)}
        title="Schedule follow-up"
        description="Creates a task on your task list"
        submitLabel="Schedule"
        onSubmit={(d) => {
          setFollowUp(
            `${shortDate(str(d, "date") || DEMO_TODAY)} at ${str(d, "time") || "10:00"}`,
          );
          flash("Follow-up scheduled (demo only — not saved).");
        }}
      >
        <div className="ws-form-2">
          <Field label="Date">
            <input name="date" type="date" defaultValue={DEMO_TODAY} />
          </Field>
          <Field label="Time">
            <input name="time" type="time" defaultValue="10:00" />
          </Field>
        </div>
        <Field label="Follow-up type">
          <select name="type">
            <option>Call</option>
            <option>SMS</option>
            <option>Field visit</option>
            <option>Review</option>
          </select>
        </Field>
        <Field label="Notes">
          <textarea name="note" />
        </Field>
      </FormDialog>
    </>
  );
}
