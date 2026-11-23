"use client";
import Link from "next/link";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { DemoBanner } from "./common";

const STEPS = [
  {
    who: "Demo operator · Simulator",
    title: "Create an account",
    body: "Use a Lahore address so the case routes to the Lahore collection team.",
    href: "/cbs/customers",
    cta: "Accounts",
  },
  {
    who: "Demo operator · Simulator",
    title: "Create a personal loan",
    body: "For example PKR 120,000 over 6 months with the first installment due in 4 days. The repayment schedule is generated.",
    href: "/cbs/accounts",
    cta: "Loans & accounts",
  },
  {
    who: "Demo operator · Simulator",
    title: "Simulate a missed installment",
    body: "Open the account and press “Simulate missed installment”. Only the date moves: the bank commits an INSTALLMENT_DUE fact.",
    href: "/cbs/accounts",
    cta: "Open an account",
  },
  {
    who: "Integration layer",
    title: "Watch the event travel",
    body: "Outbox → Kafka → Delinquency (DPD 1, overdue amount, bucket) → Kafka → Collections.",
    href: "/cbs/monitor",
    cta: "Integration monitor",
  },
  {
    who: "Supervisor (supervisor002)",
    title: "See the case arrive in the live queue",
    body: "Sign in as the Lahore team supervisor. The case is OPEN and unassigned. Assign it to an agent.",
    href: "/supervisor/queue",
    cta: "Supervisor queue",
  },
  {
    who: "Agent (agent003)",
    title: "Work the case",
    body: "Call, record an interaction, create a promise to pay using the normal collections workflow.",
    href: "/collections/cases",
    cta: "Collections",
  },
  {
    who: "Demo operator · Simulator",
    title: "Account pays",
    body: "Partial payment keeps the case open with a smaller overdue amount. Settling all overdue triggers the cure and the policy-governed auto-close.",
    href: "/cbs/accounts",
    cta: "Repayment simulator",
  },
  {
    who: "Demo operator · Simulator",
    title: "Miss the next installment",
    body: "Advance past the next due date: the existing reopen rules decide whether the same case reopens or a new one opens. Never two active cases.",
    href: "/cbs/accounts",
    cta: "Repayment simulator",
  },
];

export function ScenarioPage() {
  return (
    <>
      <PageHeader
        eyebrow="INTEGRATION"
        title="End-to-end scenario"
        description="A step-by-step demonstration of account → loan → missed payment → case → collection → payment → resolution."
      />
      <DemoBanner />
      <Panel
        title="Demonstration script"
        description="Sign in as the demo administrator for the simulator steps, and as the named collection users for the CMS steps (a private window helps)."
      >
        <ol
          className="ws-pad"
          style={{ display: "grid", gap: 14, paddingLeft: 22 }}
        >
          {STEPS.map((s) => (
            <li key={s.title}>
              <strong>{s.title}</strong>{" "}
              <small className="ws-muted">· {s.who}</small>
              <p style={{ margin: "4px 0 6px" }}>{s.body}</p>
              <Link href={s.href}>
                <Button size="sm" variant="outline">
                  {s.cta}
                </Button>
              </Link>
            </li>
          ))}
        </ol>
      </Panel>
    </>
  );
}
