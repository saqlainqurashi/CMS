"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Chip } from "@/features/collections/common";
import { Dialog } from "@/components/ui/dialog";
import { groupShort } from "@/lib/products";
import {
  day,
  money,
  stamp,
  useAccountTrail,
  useCmsActivity,
  type CmsItem,
  type CmsKind,
  type TrailRow,
} from "@/lib/simulator/api";

type Group = "bank" | "promise" | "case" | "refresh";
type Balances = {
  paid: number;
  overdue: number;
  /** Everything still unpaid and not yet overdue (what "Total" is built from). */
  upcoming: number;
  /** Just the next installment to be paid: what the Upcoming column shows. */
  next: number;
  outstanding: number;
};
/** One line of the merged history: a bank fact (balances are exact) or a CMS fact (balances are carried forward from the latest bank row). */
type Line = {
  key: string;
  at: string;
  group: Group;
  badge: string;
  tone: string;
  title: string;
  detail: string | null;
  amount: string;
  bal: Balances;
  carried: boolean;
  business_date?: string;
};

const BANK: Record<TrailRow["kind"], [string, string]> = {
  DISBURSED: ["Disbursed", "blue"],
  INSTALLMENT_DUE: ["Due", "amber"],
  BECAME_OVERDUE: ["Overdue", "red"],
  PAYMENT: ["Payment", "green"],
  PAYMENT_REVERSED: ["Reversal", "amber"],
  PAYMENT_FAILED: ["Failed", "red"],
  PAYMENT_PENDING: ["Pending", "gray"],
  LOAN_COMPLETED: ["Completed", "green"],
};
const CMS: Record<CmsKind, [string, string, Group]> = {
  CASE_OPENED: ["Case", "blue", "case"],
  ASSIGNMENT: ["Assignment", "gray", "case"],
  STATUS: ["Case", "gray", "case"],
  CONTACT: ["Contact", "blue", "case"],
  PROMISE_MADE: ["Promise", "blue", "promise"],
  PROMISE_KEPT: ["Kept", "green", "promise"],
  PROMISE_PARTIALLY_KEPT: ["Part-kept", "amber", "promise"],
  PROMISE_BROKEN: ["Broken", "red", "promise"],
  PROMISE_CANCELLED: ["Cancelled", "gray", "promise"],
  REFRESH: ["Refresh", "gray", "refresh"],
};
const FILTERS: { id: "all" | Group; label: string }[] = [
  { id: "all", label: "Everything" },
  { id: "bank", label: "Bank & payments" },
  { id: "promise", label: "Promises" },
  { id: "case", label: "Case & team" },
  { id: "refresh", label: "Refreshes" },
];

const n = (v: string | null | undefined) => Number(v ?? 0);
const bankAmount = (r: TrailRow) =>
  r.amount === null || r.kind === "LOAN_COMPLETED"
    ? "—"
    : r.kind === "PAYMENT_REVERSED"
      ? `− ${money(r.amount)}`
      : r.kind === "PAYMENT"
        ? `+ ${money(r.amount)}`
        : money(r.amount);

const SETTLED_KINDS = new Set<CmsKind>([
  "PROMISE_KEPT",
  "PROMISE_PARTIALLY_KEPT",
]);
/** A collections fact that says the arrears are cleared: a kept promise, a case closed by cure, or balances refreshed down to no overdue. */
function settles(c: CmsItem): boolean {
  if (c.kind === "PROMISE_KEPT") return true;
  if (c.kind === "STATUS") return /→\s*Closed$/.test(c.title);
  return (
    c.kind === "REFRESH" &&
    /overdue\s+[\d.,]+\s*→\s*0(\.0+)?(\s|$)/.test(c.detail ?? "")
  );
}

/** Bank rows + CMS facts on ONE timeline, oldest first. A CMS row shows the balances as they stood at that moment (latest bank row before it). */
function merge(bank: TrailRow[], cms: CmsItem[]): Line[] {
  const exact: Line[] = bank.map((r) => ({
    key: `b${r.seq}`,
    at: r.at,
    group: "bank",
    badge: BANK[r.kind][0],
    tone: BANK[r.kind][1],
    title: r.title,
    detail: r.detail,
    amount: bankAmount(r),
    bal: {
      paid: n(r.paid_to_date),
      overdue: n(r.overdue_amount),
      upcoming: n(r.upcoming_amount),
      // an older simulator build does not send the next installment: fall back to the whole upcoming amount
      next: n(r.next_installment_amount ?? r.upcoming_amount),
      outstanding: n(r.outstanding_balance),
    },
    carried: false,
    business_date: r.business_date,
  }));
  const times = exact.map((l) => Date.parse(l.at));
  const ordered = [...cms].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  // The bank stamps its rows with the SIMULATED clock and Collections stamps its own with the real one, so every case row would sort after
  // the payment and show the settled figures, even "Case opened". Rows before the first settling fact (promise kept, case closed by cure,
  // balances back to zero overdue) happened while the loan was overdue, so they take the last overdue position instead.
  const settleAt = ordered.findIndex(settles);
  const carried: Line[] = ordered.map((c, i) => {
    const t = Date.parse(c.at);
    let idx = 0;
    for (let k = 0; k < times.length; k++) if (times[k] <= t) idx = k;
    if (i < settleAt && exact[idx]?.bal.overdue === 0)
      for (let k = idx; k >= 0; k--)
        if (exact[k].bal.overdue > 0) {
          idx = k;
          break;
        }
    const [badge, tone, group] = CMS[c.kind] ?? ["CMS", "gray", "case"];
    return {
      key: `c${i}`,
      at: c.at,
      group,
      badge,
      tone,
      title: c.title,
      detail: c.detail,
      // money received is shown as Paid, not as an amount on the promise row
      amount:
        c.amount != null && !SETTLED_KINDS.has(c.kind) ? money(c.amount) : "—",
      bal: exact[idx]?.bal ?? {
        paid: 0,
        overdue: 0,
        upcoming: 0,
        next: 0,
        outstanding: 0,
      },
      carried: true,
    };
  });
  return [...exact, ...carried].sort(
    (a, b) =>
      Date.parse(a.at) - Date.parse(b.at) ||
      Number(a.carried) - Number(b.carried),
  );
}

function Stat({
  label,
  value,
  tone,
  hint,
}: {
  label: string;
  value: string;
  tone?: "bad" | "good";
  hint?: string;
}) {
  return (
    <div className={`trail-stat${tone ? ` is-${tone}` : ""}`}>
      <small>{label}</small>
      <strong>{value}</strong>
      {hint && <span>{hint}</span>}
    </div>
  );
}

/** The account's complete history: summary, filters and one timestamped row per event, with the balances after each. */
export function AccountTrail({ accountId }: { accountId: string }) {
  const trail = useAccountTrail(accountId);
  const cms = useCmsActivity(accountId);
  const [filter, setFilter] = useState<"all" | Group>("all");
  const lines = useMemo(
    () => (trail.data ? merge(trail.data.items, cms.data?.items ?? []) : []),
    [trail.data, cms.data],
  );
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight; // newest row is at the bottom: show it
  }, [lines.length, filter]);

  if (trail.isPending) return <p className="ws-muted">Loading history…</p>;
  if (trail.isError || !trail.data || !Array.isArray(trail.data.items))
    return (
      <p className="ws-muted">
        Could not load this account&apos;s history.{" "}
        <button className="ws-link-button" onClick={() => trail.refetch()}>
          Try again
        </button>
      </p>
    );
  if (!trail.data.items.length)
    return (
      <p className="ws-muted">
        {trail.data.note ?? "No activity on this account yet."}
      </p>
    );

  const bank = trail.data.items;
  const now = bank[bank.length - 1];
  const promises = (cms.data?.items ?? []).filter(
    (i) => i.kind === "PROMISE_MADE",
  ).length;
  const broken = (cms.data?.items ?? []).filter(
    (i) => i.kind === "PROMISE_BROKEN",
  ).length;
  const kept = (cms.data?.items ?? []).filter(
    (i) => i.kind === "PROMISE_KEPT",
  ).length;
  const total =
    n(now.paid_to_date) + n(now.overdue_amount) + n(now.upcoming_amount);
  const shown =
    filter === "all" ? lines : lines.filter((l) => l.group === filter);
  const counts = (g: "all" | Group) =>
    g === "all" ? lines.length : lines.filter((l) => l.group === g).length;

  const prod = trail.data.product;
  return (
    <div className="trail">
      {prod && (
        <p className="trail-product">
          <Chip value={prod.family ?? prod.product_name} tone="blue" />
          {groupShort(prod.business_group) && (
            <Chip
              value={groupShort(prod.business_group) as string}
              tone="gray"
            />
          )}
          <span>
            {prod.product_name} ·{" "}
            <span className="mono">{prod.product_code}</span>
          </span>
        </p>
      )}
      <div className="trail-summary">
        <Stat
          label="Total repayable"
          value={money(total)}
          hint="paid + overdue + upcoming"
        />
        <Stat label="Paid" value={money(now.paid_to_date)} tone="good" />
        <Stat
          label="Overdue"
          value={money(now.overdue_amount)}
          tone={n(now.overdue_amount) > 0 ? "bad" : "good"}
        />
        <Stat
          label="Upcoming"
          value={money(now.next_installment_amount ?? now.upcoming_amount)}
          hint="next installment"
        />
        <Stat
          label="Outstanding"
          value={money(now.outstanding_balance)}
          hint="principal still owed"
        />
        <Stat
          label="Promises to pay"
          value={String(promises)}
          tone={broken > 0 ? "bad" : undefined}
          hint={`${kept} kept · ${broken} broken`}
        />
      </div>

      <div className="trail-filters" role="group" aria-label="Filter history">
        {FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            className="trail-filter"
            aria-pressed={filter === f.id}
            onClick={() => setFilter(f.id)}
          >
            {f.label} <span>{counts(f.id)}</span>
          </button>
        ))}
      </div>
      {cms.isError && (
        <p className="field-help" role="status">
          Case and promise history is unavailable right now; showing bank events
          only.
        </p>
      )}

      <div className="trail-scroll" ref={scroller}>
        <table className="trail-table">
          <thead>
            <tr>
              <th>DATE &amp; TIME (PKT)</th>
              <th>EVENT</th>
              <th>AMOUNT</th>
              <th>PAID</th>
              <th>OVERDUE</th>
              <th>UPCOMING</th>
              <th>OUTSTANDING</th>
              <th>TOTAL</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((l, i) => (
              <tr
                key={l.key}
                className={`${l.carried ? "is-carried" : ""}${i === shown.length - 1 ? " is-latest" : ""}`}
              >
                <td data-label="When" className="trail-when">
                  {stamp(l.at)}
                  {l.business_date && (
                    <small>business date {day(l.business_date)}</small>
                  )}
                </td>
                <td data-label="Event" className="trail-event">
                  <span className="trail-event-head">
                    <Chip value={l.badge} tone={l.tone} />
                    <span>{l.title}</span>
                  </span>
                  {l.detail && <small title={l.detail}>{l.detail}</small>}
                </td>
                <td data-label="Amount" className="ws-num">
                  {l.amount}
                </td>
                <td data-label="Paid" className="ws-num">
                  {money(l.bal.paid)}
                </td>
                <td data-label="Overdue" className="ws-num">
                  {money(l.bal.overdue)}
                </td>
                <td data-label="Upcoming" className="ws-num">
                  {money(l.bal.next)}
                </td>
                <td data-label="Outstanding" className="ws-num">
                  {money(l.bal.outstanding)}
                </td>
                <td data-label="Total" className="ws-num">
                  {money(l.bal.paid + l.bal.overdue + l.bal.upcoming)}
                </td>
              </tr>
            ))}
            {!shown.length && (
              <tr>
                <td colSpan={8} className="ws-muted">
                  Nothing in this category yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="field-help">
        Oldest first; each bank row shows the balances right after it, so
        nothing is overwritten. Rows in lighter text are collections activity
        (case, promises, refreshes): they do not change the loan, so they show
        no balances. Overdue = past due and unpaid · Upcoming = the next
        installment to pay · Outstanding = principal still owed · Total = paid +
        overdue + everything still to come.
        {!trail.data.consistent &&
          " This account's history includes a restructure or waiver, so replayed balances may differ from today's figures."}
      </p>
    </div>
  );
}

/** The account's full history in its own window (opened from the eye button), so the customer view stays compact. */
export function TrailDialog({
  accountId,
  accountNumber,
  customerName,
  onClose,
}: {
  accountId: string;
  accountNumber: string;
  customerName: string;
  onClose: () => void;
}) {
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`Account history · ${accountNumber}`}
      description={`${customerName} — bank events, payments, promises to pay, case activity and balance refreshes in time order.`}
      wide="xl"
    >
      <div className="dialog-body">
        <AccountTrail accountId={accountId} />
      </div>
    </Dialog>
  );
}
