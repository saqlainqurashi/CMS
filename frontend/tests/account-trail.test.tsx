import { it, expect, vi, afterEach, describe } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AccountTrail } from "@/features/simulator/trail";

const AID = "22222222-2222-2222-2222-222222222222";

type Row = {
  seq: number;
  at: string;
  kind: string;
  title: string;
  amount: string | null;
  paid: string;
  overdue: string;
  upcoming: string;
  next: string;
  outstanding: string;
};
const bank = (r: Row) => ({
  seq: r.seq,
  at: r.at,
  business_date: r.at.slice(0, 10),
  kind: r.kind,
  title: r.title,
  detail: null,
  amount: r.amount,
  installment_no: 1,
  transaction_id: null,
  status: null,
  paid_to_date: r.paid,
  overdue_amount: r.overdue,
  upcoming_amount: r.upcoming,
  next_installment_amount: r.next,
  outstanding_balance: r.outstanding,
});

// The bank stamps rows with the SIMULATED clock; Collections stamps its rows with the real clock, which is later than the payment.
const TRAIL = {
  account_id: AID,
  account_number: "SIM-A-000004",
  business_date: "2026-11-11",
  consistent: true,
  product: null,
  items: [
    bank({
      seq: 1,
      at: "2026-10-03T04:00:00Z",
      kind: "DISBURSED",
      title: "Loan disbursed",
      amount: "120000.00",
      paid: "0.00",
      overdue: "0.00",
      upcoming: "127200.00",
      next: "21200.00",
      outstanding: "120000.00",
    }),
    bank({
      seq: 2,
      at: "2026-11-04T00:00:01Z",
      kind: "BECAME_OVERDUE",
      title: "Installment 1 became overdue",
      amount: "21200.00",
      paid: "0.00",
      overdue: "21200.00",
      upcoming: "106000.00",
      next: "21200.00",
      outstanding: "120000.00",
    }),
    bank({
      seq: 3,
      at: "2026-11-11T04:00:11Z",
      kind: "PAYMENT",
      title: "Payment received",
      amount: "21200.00",
      paid: "21200.00",
      overdue: "0.00",
      upcoming: "106000.00",
      next: "21200.00",
      outstanding: "100000.00",
    }),
  ],
};
const CMS = {
  account_id: AID,
  cases: [],
  items: [
    ["CASE_OPENED", "Case CASE-000130 opened", "2026-11-11T16:09:05Z", null],
    ["PROMISE_MADE", "Promise to pay made", "2026-11-11T16:14:21Z", "21200.00"],
    ["STATUS", "Case In Progress → Closed", "2026-11-11T16:14:25Z", null],
    ["PROMISE_KEPT", "Promise kept", "2026-11-11T16:14:25Z", "21200.00"],
  ].map(([kind, title, at, amount]) => ({
    kind,
    title,
    at,
    amount,
    detail: null,
    case_number: "CASE-000130",
  })),
};

afterEach(() => vi.unstubAllGlobals());

function cell(title: string, label: string): string {
  const row = screen.getByText(title).closest("tr") as HTMLElement;
  return row.querySelector(`td[data-label="${label}"]`)?.textContent ?? "";
}

describe("Account history balances", () => {
  it("shows case rows in the position the loan was really in, and received money under Paid", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        Response.json(
          String(url).includes("cms-activity")
            ? CMS
            : String(url).includes("/trail")
              ? TRAIL
              : {},
        ),
      ),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AccountTrail accountId={AID} />
      </QueryClientProvider>,
    );
    await screen.findByText("Case CASE-000130 opened");

    // while the loan was overdue: nothing paid yet, the installment is overdue
    expect(cell("Case CASE-000130 opened", "Paid")).toMatch(/\b0\.00/);
    expect(cell("Case CASE-000130 opened", "Overdue")).toMatch(/21,200\.00/);
    expect(cell("Promise to pay made", "Overdue")).toMatch(/21,200\.00/);
    // the promised amount is still shown on the promise row
    expect(cell("Promise to pay made", "Amount")).toMatch(/21,200\.00/);

    // once settled: Paid carries the money, Overdue is cleared, the Amount column is not used for it
    expect(cell("Promise kept", "Paid")).toMatch(/21,200\.00/);
    expect(cell("Promise kept", "Overdue")).toMatch(/\b0\.00/);
    expect(cell("Promise kept", "Outstanding")).toMatch(/100,000\.00/);
    expect(cell("Promise kept", "Amount")).toBe("—");
    expect(cell("Case In Progress → Closed", "Overdue")).toMatch(/\b0\.00/);

    // Upcoming is the next installment only, and Total still adds up to the whole loan
    expect(cell("Payment received", "Upcoming")).toMatch(/21,200\.00/);
    expect(cell("Payment received", "Total")).toMatch(/127,200\.00/);
  });
});
