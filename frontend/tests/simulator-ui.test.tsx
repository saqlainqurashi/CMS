import { it, expect, vi, afterEach, describe } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CustomersPage } from "@/features/simulator/customers";
import { AccountsPage } from "@/features/simulator/accounts";
import { RepaymentSimulator } from "@/features/simulator/repayment";
import { MonitorPage } from "@/features/simulator/monitor";
import { ProductsPage } from "@/features/simulator/products";
import { AdvanceDate } from "@/features/simulator/advance-date";
import { SimDashboard } from "@/features/simulator/dashboard";
import { SimulateOverdueDialog } from "@/features/simulator/simulate-overdue";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(),
}));

const AID = "11111111-1111-1111-1111-111111111111";
const CUSTOMER = {
  customer_id: "c1",
  customer_ref: "SIM-C-000001",
  full_name: "Demo Customer A",
  national_id_token: "SIM-ID-1",
  phone_placeholder: "+92-000-0000001",
  email_placeholder: "sim1@example.invalid",
  city: "Lahore",
  province: "Punjab",
  branch_code: "BR-002",
  monthly_income: "100000",
  status: "ACTIVE",
  customer_since: "2026-11-06",
};
const ACCOUNT = {
  account_id: AID,
  account_number: "SIM-A-000001",
  customer_id: "c1",
  status: "ACTIVE",
  opened_date: "2026-11-06",
  outstanding_balance: "120000.00",
  overdue_amount: "20000.00",
  overdue_installments: 1,
  next_due_date: "2026-11-10",
  next_due_amount: "20000.00",
  customer_name: "Demo Customer A",
  customer_ref: "SIM-C-000001",
  product_code: "PL-SYN",
  category: "PERSONAL_LOAN",
};
const DETAIL = {
  ...ACCOUNT,
  customer: {
    customer_id: "c1",
    customer_ref: "SIM-C-000001",
    full_name: "Demo Customer A",
  },
  product: {
    product_code: "PL-SYN",
    product_name: "Personal loan",
    category: "PERSONAL_LOAN",
  },
  business_date: "2026-11-11",
  assumptions: "Synthetic demonstration terms; not a real bank product.",
  schedule: [
    {
      installment_no: 1,
      due_date: "2026-11-10",
      effective_due_date: "2026-11-10",
      amount: "20000.00",
      principal: "18000.00",
      interest: "2000.00",
      paid: "0.00",
      remaining: "20000.00",
      status: "OVERDUE",
    },
    {
      installment_no: 2,
      due_date: "2026-12-10",
      effective_due_date: "2026-12-10",
      amount: "20000.00",
      principal: "18000.00",
      interest: "2000.00",
      paid: "0.00",
      remaining: "20000.00",
      status: "SCHEDULED",
    },
  ],
  payments: [
    {
      transaction_id: "t1",
      txn_type: "PAYMENT",
      status: "POSTED",
      amount: "1000.00",
      channel: "BRANCH",
      posted_at: "2026-11-11T10:00:00+05:00",
      effective_date: "2026-11-11",
      payment_context: "REGULAR",
    },
  ],
  events: [],
};
const FLOW = (over = {}) => ({
  event_id: "SIM-EVT-aaaa",
  account_id: AID,
  account_number: "SIM-A-000001",
  event_type: "INSTALLMENT_DUE",
  account_sequence: 2,
  correlation_id: "SIM-EVT-aaaa-corr",
  business_date: "2026-11-11",
  occurred_at: "2026-11-10T00:00:01+05:00",
  recorded_at: "2026-11-11T00:00:05+05:00",
  status: "PUBLISHED",
  published_at: "2026-11-11T00:00:06+05:00",
  kafka_partition: 1,
  kafka_offset: 7,
  delinquency_result: null,
  delinquency_processed_at: null,
  delinquency_event_ids: [],
  collections_outcome: null,
  collections_processed_at: null,
  case_id: null,
  attempts: 0,
  last_error: null,
  ...over,
});

type Routes = Record<string, (init?: RequestInit) => unknown>;
function api(routes: Routes) {
  const f = vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url).replace(/^\/api\//, "");
    const key = Object.keys(routes).find((k) => path.startsWith(k));
    if (!key) return Response.json({ message: "not found" }, { status: 404 });
    const out = routes[key](init);
    return out instanceof Response ? out : Response.json(out);
  });
  vi.stubGlobal("fetch", f);
  return f;
}
const wrap = (ui: React.ReactElement) =>
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      {ui}
    </QueryClientProvider>,
  );
afterEach(() => {
  vi.unstubAllGlobals();
  push.mockClear();
});
const page = <T,>(items: T[]) => ({
  items,
  total: items.length,
  limit: 10,
  offset: 0,
});
const REF = {
  branches: [{ branch_code: "BR-002", branch_name: "Lahore", city: "Lahore" }],
  products: [
    {
      product_code: "PL-SYN",
      product_name: "Personal loan",
      category: "PERSONAL_LOAN",
      method: "REDUCING_BALANCE",
    },
  ],
};

describe("Customers", () => {
  it("lists customers and creates one through the simulator API", async () => {
    const f = api({
      "simulator/reference": () => REF,
      "simulator/customers": (init) =>
        init?.method === "POST" ? CUSTOMER : page([CUSTOMER]),
    });
    wrap(<CustomersPage />);
    expect(await screen.findByText("SIM-C-000001")).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: /new account/i }),
    );
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(
      within(dialog).getByLabelText(/full name/i),
      "Demo Customer B",
    );
    await waitFor(() =>
      expect(
        within(dialog).getByRole("button", { name: /create account/i }),
      ).toBeEnabled(),
    );
    await userEvent.click(
      within(dialog).getByRole("button", { name: /create account/i }),
    );
    await waitFor(() =>
      expect(f.mock.calls.some(([, i]) => i?.method === "POST")).toBe(true),
    );
    const post = f.mock.calls.find(([, i]) => i?.method === "POST")!;
    expect(post[0]).toBe("/api/simulator/customers");
    expect(JSON.parse(String(post[1]!.body))).toMatchObject({
      full_name: "Demo Customer B",
      city: "Lahore",
      branch_code: "BR-002",
    });
  });

  it("shows an upstream refusal when deactivating a customer with active accounts", async () => {
    api({
      "simulator/customers/c1": () =>
        Response.json(
          { message: "The customer still has active financing accounts" },
          { status: 409 },
        ),
      "simulator/customers": () => page([CUSTOMER]),
    });
    wrap(<CustomersPage />);
    await userEvent.click(
      await screen.findByRole("button", { name: /deactivate/i }),
    );
    expect(
      await screen.findByText(/still has active financing accounts/i),
    ).toBeInTheDocument();
  });
});

describe("Accounts", () => {
  it("creates an account with the generated schedule", async () => {
    const f = api({
      "simulator/reference": () => REF,
      "simulator/customers": () => page([CUSTOMER]),
      "simulator/accounts": (init) =>
        init?.method === "POST" ? DETAIL : page([ACCOUNT]),
    });
    wrap(<AccountsPage />);
    expect(await screen.findByText("SIM-A-000001")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /new account/i }));
    const dialog = await screen.findByRole("dialog");
    await waitFor(() =>
      expect(
        within(dialog).getByRole("button", { name: /create account/i }),
      ).toBeEnabled(),
    );
    await userEvent.click(
      within(dialog).getByRole("button", { name: /create account/i }),
    );
    await waitFor(() =>
      expect(f.mock.calls.some(([, i]) => i?.method === "POST")).toBe(true),
    );
    expect(
      JSON.parse(
        String(f.mock.calls.find(([, i]) => i?.method === "POST")![1]!.body),
      ),
    ).toMatchObject({
      customer_id: "c1",
      product_code: "PL-SYN",
      term_months: 6,
      principal: "120000",
    });
    // the form closes itself first, then the user lands on the new loan (a dialog left open would come back stuck)
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(push).toHaveBeenCalledWith(`/cbs/accounts/${DETAIL.account_id}`);
  });

  it("creating a loan from a customer's window closes the form and stays there (no navigation)", async () => {
    api({
      "simulator/reference": () => REF,
      "simulator/customers/c1/accounts": () => page([]),
      "simulator/customers": () => page([CUSTOMER]),
      "simulator/accounts": (init) =>
        init?.method === "POST" ? DETAIL : page([]),
    });
    wrap(<CustomersPage />);
    await userEvent.click(await screen.findByRole("button", { name: "View" }));
    await userEvent.click(
      await screen.findByRole("button", {
        name: /create a loan for this account/i,
      }),
    );
    const dialogs = await screen.findAllByRole("dialog");
    const form = dialogs[dialogs.length - 1];
    await waitFor(() =>
      expect(
        within(form).getByRole("button", { name: /create account/i }),
      ).toBeEnabled(),
    );
    await userEvent.click(
      within(form).getByRole("button", { name: /create account/i }),
    );
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: /create account/i }),
      ).toBeNull(),
    );
    expect(push).not.toHaveBeenCalled();
    // the account window is back (only the loan form closed)
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(screen.getByText(/account since/i)).toBeInTheDocument();
  });
});

describe("Repayment simulator", () => {
  const base = {
    // listed first: routes are matched by prefix, and these are longer than the bare account route below
    [`simulator/accounts/${AID}/trail`]: () => ({
      account_id: AID,
      account_number: "SIM-A-000001",
      business_date: "2026-11-11",
      consistent: true,
      product: {
        product_code: "HF-SYN",
        product_name: "Synthetic Home Finance",
        category: "ASSET_FINANCING",
        family: "Home Finance",
        business_group: "CRBG",
      },
      items: [],
    }),
    [`integration/accounts/${AID}/cms-activity`]: () => ({
      account_id: AID,
      cases: [],
      items: [],
    }),
    [`simulator/accounts/${AID}/payments`]: () => ({
      amount: "5000.00",
      duplicate: false,
    }),
    [`simulator/accounts/${AID}`]: () => DETAIL,
    [`integration/accounts/${AID}/delinquency`]: () => ({
      state: {
        snapshot: {
          dpd: 1,
          bucket: "DPD_1_30",
          overdue_amount: "20000.00",
          is_collection_eligible: true,
          effective_date: "2026-11-11",
        },
        version: 2,
      },
    }),
    "integration/flow": () => page([FLOW()]),
    "simulator/state": () => ({ business_date: "2026-11-11" }),
  };
  it("shows schedule, payments, DPD from the Delinquency Service and never offers to set delinquency", async () => {
    api(base);
    wrap(<RepaymentSimulator id={AID} />);
    expect(
      await screen.findByText(/SIM-A-000001 · Demo Customer A/),
    ).toBeInTheDocument();
    expect((await screen.findAllByText("Overdue")).length).toBeGreaterThan(0);
    expect(
      await screen.findByText(/DPD 1 30 · collection-eligible/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: /(create|open) case|mark.*delinquent/i,
      }),
    ).toBeNull();
    expect(
      screen.getByRole("button", { name: /simulate missed installment/i }),
    ).toBeInTheDocument();
  });

  it("records a partial payment with an idempotency key", async () => {
    const f = api(base);
    wrap(<RepaymentSimulator id={AID} />);
    await screen.findByText(/SIM-A-000001 · Demo Customer A/);
    await userEvent.type(screen.getByLabelText(/partial amount/i), "5000");
    await userEvent.click(
      screen.getByRole("button", { name: /record partial payment/i }),
    );
    await waitFor(() =>
      expect(
        f.mock.calls.some(
          ([u, i]) => String(u).endsWith("/payments") && i?.method === "POST",
        ),
      ).toBe(true),
    );
    const body = JSON.parse(
      String(
        f.mock.calls.find(
          ([u, i]) => String(u).endsWith("/payments") && i?.method === "POST",
        )![1]!.body,
      ),
    );
    expect(body).toMatchObject({ kind: "PARTIAL", amount: "5000" });
    expect(body.idempotency_key).toMatch(/^ui-[0-9a-f]{24}$/);
    expect(
      await screen.findByText(/Payment of PKR 5,000.00 posted/),
    ).toBeInTheDocument();
  });

  it("reverses a payment without leaking UI-only fields into the request", async () => {
    const f = api({
      ...base,
      [`simulator/accounts/${AID}/payments/t1/reverse`]: () => ({
        status: "POSTED",
      }),
    });
    wrap(<RepaymentSimulator id={AID} />);
    await userEvent.click(
      await screen.findByRole("button", { name: /reverse/i }),
    );
    const call = await waitFor(() => {
      const c = f.mock.calls.find(([u]) => String(u).endsWith("/reverse"));
      expect(c).toBeTruthy();
      return c!;
    });
    expect(Object.keys(JSON.parse(String(call[1]!.body))).sort()).toEqual([
      "idempotency_key",
      "reason",
    ]);
  });

  it("advances the simulated date", async () => {
    const f = api({
      "simulator/business-date/advance": () => ({
        business_date: "2026-11-12",
        installment_due_events: 1,
      }),
      "simulator/state": () => ({ business_date: "2026-11-11" }),
    });
    wrap(<AdvanceDate />);
    await userEvent.click(
      await screen.findByRole("button", { name: /\+1 day/ }),
    );
    expect(
      await screen.findByText(
        /Date moved to 12 Nov 2026 · 1 installment-due event/,
      ),
    ).toBeInTheDocument();
    expect(
      JSON.parse(
        String(f.mock.calls.find(([, i]) => i?.method === "POST")![1]!.body),
      ),
    ).toEqual({ days: 1 });
  });
});

describe("Integration monitor", () => {
  it("distinguishes published from processed and shows failures with retry", async () => {
    const f = api({
      "integration/status": () => ({
        by_status: { PUBLISHED: 1, COLLECTIONS_PROCESSED: 1, DEAD_LETTERED: 1 },
        awaiting_publish: 2,
        kafka_reachable: true,
        delinquency_events: 1,
        delinquency_events_processed_by_collections: 1,
        topics: { banking: "b", delinquency: "d", dead_letter: "x" },
      }),
      "integration/flow/e3/retry": () => ({ status: "re-published" }),
      "integration/flow": () =>
        page([
          FLOW({ event_id: "e1", status: "PUBLISHED" }),
          FLOW({
            event_id: "e2",
            status: "COLLECTIONS_PROCESSED",
            case_id: "case-9",
            delinquency_result: "PROCESSED",
            delinquency_event_ids: ["d1"],
            collections_outcome: "APPLIED",
          }),
          FLOW({
            event_id: "e3",
            status: "DEAD_LETTERED",
            last_error: "gave up after 5 attempts",
            attempts: 5,
          }),
        ]),
    });
    wrap(<MonitorPage />);
    expect(await screen.findByText("Waiting in outbox")).toBeInTheDocument();
    const rows = await screen.findAllByRole("row");
    const published = rows.find((r) => within(r).queryByText("e1"))!;
    expect(within(published).getByText("Published")).toBeInTheDocument();
    expect(
      within(published)
        .getByText("Collections processed", { selector: "li" })
        .getAttribute("data-done"),
    ).toBe("false");
    expect(
      within(published).getByLabelText(/Progress: PUBLISHED/),
    ).toHaveTextContent("Published to Kafka");
    const done = rows.find((r) => within(r).queryByText("e2"))!;
    expect(
      within(done).getByRole("link", { name: /open case/i }),
    ).toHaveAttribute("href", "/collections/cases/case-9");
    expect(within(done).getByText(/Collections: applied/)).toBeInTheDocument();
    const dead = rows.find((r) => within(r).queryByText("e3"))!;
    expect(within(dead).getByRole("alert")).toHaveTextContent(
      "gave up after 5 attempts",
    );
    await userEvent.click(within(dead).getByRole("button", { name: /retry/i }));
    await waitFor(() =>
      expect(f.mock.calls.some(([u]) => String(u).endsWith("/e3/retry"))).toBe(
        true,
      ),
    );
  });

  it("shows an honest empty state", async () => {
    api({
      "integration/status": () => ({
        by_status: {},
        awaiting_publish: 0,
        kafka_reachable: false,
        delinquency_events: 0,
        delinquency_events_processed_by_collections: 0,
        topics: { banking: "b", delinquency: "d", dead_letter: "x" },
      }),
      "integration/flow": () => page([]),
    });
    wrap(<MonitorPage />);
    expect(
      await screen.findByText(/No events have been published yet/),
    ).toBeInTheDocument();
    expect(screen.getByText("Unreachable")).toBeInTheDocument();
  });
});

it("dashboard shows the simulated business date and the six headline figures", async () => {
  api({
    "simulator/state": () => ({
      run_id: "r",
      business_date: "2026-11-09",
      customers: 3,
      active_accounts: 2,
      upcoming_installments: 4,
      overdue_accounts: 1,
      events_recorded: 9,
    }),
    "integration/status": () => ({
      by_status: { PUBLISHED: 2, COLLECTIONS_PROCESSED: 5 },
      awaiting_publish: 1,
      kafka_reachable: true,
      delinquency_events: 0,
      delinquency_events_processed_by_collections: 0,
      topics: { banking: "b", delinquency: "d", dead_letter: "x" },
    }),
  });
  wrap(<SimDashboard />);
  expect((await screen.findAllByText("09 Nov 2026")).length).toBeGreaterThan(0);
  expect(screen.getByText("Events published")).toBeInTheDocument();
  expect(await screen.findByText("7")).toBeInTheDocument();
  expect(
    screen.getByRole("link", { name: /end-to-end scenario/i }),
  ).toHaveAttribute("href", "/cbs/scenario");
});

describe("Seeded (read-only) data", () => {
  it("shows seeded customers with a badge, no edit/deactivate, and requests scope=all by default", async () => {
    const f = api({
      "simulator/customers": () =>
        page([{ ...CUSTOMER, customer_ref: "CUST-000001", seeded: true }]),
    });
    wrap(<CustomersPage />);
    expect(await screen.findByText("CUST-000001")).toBeInTheDocument();
    expect(screen.getByText("Seeded · read-only")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /edit|deactivate/i }),
    ).toBeNull();
    expect(screen.getByRole("button", { name: "View" })).toBeInTheDocument();
    expect(String(f.mock.calls[0][0])).toContain("scope=all");
  });

  it("offers no simulation controls on a seeded account", async () => {
    api({
      [`simulator/accounts/${AID}`]: () => ({ ...DETAIL, seeded: true }),
      [`integration/accounts/${AID}/delinquency`]: () => ({ state: null }),
      "integration/flow": () => page([]),
      "simulator/state": () => ({ business_date: "2026-11-11" }),
    });
    wrap(<RepaymentSimulator id={AID} />);
    expect(await screen.findByText(/read-only here/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: /simulate missed|record partial|settle all|reverse/i,
      }),
    ).toBeNull();
  });
});

describe("Simulate overdue", () => {
  const scenario = (over = {}) => ({
    scenario: "TWO_MISSED",
    label: "Two installments missed",
    story: "Two consecutive installments missed.",
    days_past_due: 45,
    feasible: true,
    reason: null,
    missed: [1, 2],
    overdue_amount: "40000.00",
    partial_payment: "0.00",
    dpd: 40,
    bucket: "31-60 days",
    expected_case: true,
    team_code: "TEAM-002",
    team_name: "Lahore Early Bucket (Retail)",
    case_note:
      "Collections should open a case for the Lahore Early Bucket (Retail) supervisor (Lahore routing).",
    ...over,
  });
  const routes = (run: () => unknown) => ({
    [`simulator/accounts/${AID}/overdue-scenarios`]: () => ({
      account_id: AID,
      business_date: "2026-11-06",
      city: "Lahore",
      scenarios: [
        scenario(),
        scenario({
          scenario: "SALARY_DELAY",
          label: "Salary delayed",
          feasible: false,
          reason: "already 40 day(s) late",
        }),
      ],
    }),
    [`simulator/accounts/${AID}/simulate-overdue`]: run,
    [`simulator/accounts/${AID}`]: () => DETAIL,
  });

  it("explains what will happen, asks for confirmation, then creates the overdue", async () => {
    const f = api(
      routes(() => ({
        plan: scenario(),
        installment_due_events: 2,
        payment: null,
        account: DETAIL,
      })),
    );
    wrap(
      <SimulateOverdueDialog
        accountId={AID}
        accountNumber="SIM-A-000001"
        customerName="Demo Customer A"
        onClose={() => {}}
      />,
    );
    expect(await screen.findByText(/What will happen/)).toBeInTheDocument();
    expect(screen.getByText(/Lahore Early Bucket/)).toBeInTheDocument();
    expect(
      screen.getByText(/unavailable: already 40 day/i),
    ).toBeInTheDocument();
    expect(f.mock.calls.some(([, i]) => i?.method === "POST")).toBe(false); // nothing happens before confirmation
    await userEvent.click(
      screen.getByRole("button", { name: /confirm and create overdue/i }),
    );
    expect(
      await screen.findByText(/2 installment\(s\) reported overdue/),
    ).toBeInTheDocument();
    const post = f.mock.calls.find(([, i]) => i?.method === "POST")!;
    expect(String(post[0])).toBe(
      `/api/simulator/accounts/${AID}/simulate-overdue`,
    );
    expect(JSON.parse(String(post[1]!.body))).toEqual({
      scenario: "TWO_MISSED",
    });
    expect(screen.getByText(/A case should appear/)).toBeInTheDocument();
  });

  it("says no case is expected when the scenario is below the collection threshold", async () => {
    api(
      routes(() => ({
        plan: scenario({ expected_case: false }),
        installment_due_events: 1,
        payment: null,
        account: DETAIL,
      })),
    );
    wrap(
      <SimulateOverdueDialog
        accountId={AID}
        accountNumber="SIM-A-000001"
        onClose={() => {}}
      />,
    );
    await userEvent.click(
      await screen.findByRole("button", {
        name: /confirm and create overdue/i,
      }),
    );
    expect(await screen.findByText(/no case is expected/)).toBeInTheDocument();
  });

  it("lets you pick a custom due date and says whether an agent will be assigned at that DPD", async () => {
    const custom = (dpd: number) =>
      scenario({
        scenario: "CUSTOM",
        label: "Custom date",
        dpd,
        days_past_due: dpd,
        bucket: "1-30 days",
        auto_assign: dpd >= 8,
        auto_assign_min_dpd: 8,
        assign_note:
          dpd >= 8
            ? `At ${dpd} days past due (threshold 8) an agent is assigned automatically.`
            : `At ${dpd} days past due (below 8) the case stays in the team's unassigned queue for early follow-up; an agent is assigned once it reaches 8.`,
      });
    const f = api({
      [`simulator/accounts/${AID}/overdue-scenarios`]: () => ({
        account_id: AID,
        business_date: "2026-11-11",
        city: "Lahore",
        scenarios: [scenario(), custom(0)],
      }),
      [`simulator/accounts/${AID}/simulate-overdue`]: () => ({
        plan: custom(8),
        installment_due_events: 1,
        payment: null,
        account: DETAIL,
      }),
    });
    // each date change asks the preview again with that date; answer with the DPD that date implies
    f.mockImplementation(async (url: string, init?: RequestInit) => {
      const u = new URL(String(url), "http://x");
      if (u.pathname.endsWith("/overdue-scenarios")) {
        const d = u.searchParams.get("due_date");
        const dpd = d
          ? Math.round((Date.UTC(2026, 10, 11) - Date.parse(d)) / 864e5)
          : 0;
        return Response.json({
          account_id: AID,
          business_date: "2026-11-11",
          city: "Lahore",
          scenarios: d ? [scenario(), custom(dpd)] : [scenario()],
        });
      }
      return Response.json({
        plan: custom(8),
        installment_due_events: 1,
        payment: null,
        account: DETAIL,
        method: init?.method,
      });
    });
    wrap(
      <SimulateOverdueDialog
        accountId={AID}
        accountNumber="SIM-A-000001"
        customerName="Demo Customer A"
        onClose={() => {}}
      />,
    );
    await userEvent.click(
      await screen.findByRole("button", { name: /^5 days/ }),
    );
    expect(
      (
        await screen.findAllByText(
          /stays in the team's unassigned queue for early follow-up/,
        )
      ).length,
    ).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: /^8 days/ }));
    expect(
      (await screen.findAllByText(/an agent is assigned automatically/)).length,
    ).toBeGreaterThan(0);
    await userEvent.click(
      screen.getByRole("button", { name: /confirm and create overdue/i }),
    );
    await waitFor(() =>
      expect(f.mock.calls.some(([, i]) => i?.method === "POST")).toBe(true),
    );
    const post = f.mock.calls.find(([, i]) => i?.method === "POST")!;
    expect(JSON.parse(String(post[1]!.body))).toEqual({
      scenario: "CUSTOM",
      due_date: "2026-11-03",
    });
  });
});

describe("Product types", () => {
  const item = (over = {}) => ({
    product_code: "PL-SYN",
    product_name: "Synthetic Personal Loan",
    category: "PERSONAL_LOAN",
    currency: "PKR",
    method: "REDUCING_BALANCE",
    supported: true,
    family: "Personal Loan",
    business_group: "CRBG",
    source: "SEEDED",
    accounts: 61,
    terms: [12, 24],
    rate_range: [18, 30],
    principal_range: [50000, 2500000],
    card: null,
    ...over,
  });
  it("groups products by business group, flags cards as not simulated and explains Special Asset Management", async () => {
    api({
      "simulator/products": () => ({
        items: [
          item(),
          item({
            product_code: "HF-SYN",
            product_name: "Synthetic Home Finance",
            family: "Home Finance",
            source: "SIMULATOR",
            accounts: 0,
          }),
          item({
            product_code: "AGRI-SYN",
            product_name: "Synthetic Agricultural Credit",
            family: "Agricultural Credit",
            business_group: "SME_AGRI",
            source: "SIMULATOR",
            accounts: 0,
          }),
          item({
            product_code: "CIB-PUB-SYN",
            product_name: "Synthetic Public Sector Lending",
            family: "Public Sector Lending",
            business_group: "CIBG",
            source: "SIMULATOR",
            accounts: 0,
          }),
          item({
            product_code: "CC-SYN",
            product_name: "Synthetic Credit Card",
            category: "CREDIT_CARD",
            supported: false,
            family: "Credit Card",
            business_group: null,
            method: null,
            terms: null,
            rate_range: null,
            principal_range: null,
            card: {
              min_pct: "5.00",
              min_floor: "500.00",
              late_fee: "1500.00",
              monthly_finance_rate_pct: "3.50",
              statement_due_days: 21,
            },
          }),
        ],
      }),
    });
    wrap(<ProductsPage />);
    expect(
      await screen.findByText("Commercial & Retail Banking Group"),
    ).toBeInTheDocument();
    expect(screen.getByText("SME & Agriculture Financing")).toBeInTheDocument();
    expect(
      screen.getByText("Corporate & Investment Banking"),
    ).toBeInTheDocument();
    expect(screen.getByText("Other products")).toBeInTheDocument();
    expect(screen.getByText("Synthetic Home Finance")).toBeInTheDocument();
    expect(screen.getByText("Not simulated yet")).toBeInTheDocument();
    expect(screen.getByText(/Special Asset Management/)).toBeInTheDocument();
    expect(screen.getAllByText("Added here").length).toBe(3);
    expect(
      screen.getByRole("button", { name: /add product/i }),
    ).toBeInTheDocument();
  });
});
