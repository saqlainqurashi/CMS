import { beforeEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  DelinquentAccounts,
  DelinquencyDetails,
} from "@/features/delinquency/views";
import type { ReactNode } from "react";

const account = {
  account_id: "20000000-0000-4000-8000-000000000001",
  customer_ref: "CUST-TEST",
  product: "PERSONAL_LOAN",
  branch: "TEST-BRANCH",
  risk_band: "LOW",
  dpd: 31,
  bucket: "DPD_31_60",
  overdue_amount: "25000.00",
  overdue_obligation_count: 1,
  oldest_unpaid_due_date: "2026-10-06",
  delinquency_start_date: "2026-10-07",
  effective_date: "2026-11-06",
  source_system: "SYNTHETIC_BANKING",
  policy_version: "SYN-POLICY-v1",
  is_collection_eligible: true,
};
function mount(child: ReactNode) {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      {child}
    </QueryClientProvider>,
  );
}
beforeEach(() => vi.restoreAllMocks());
it("loads actual API rows and sends portfolio filters to the server", async () => {
  const fetcher = vi.fn<(input: string) => Promise<Response>>(async () =>
    Response.json({
      items: [
        { account_id: account.account_id, version: 1, snapshot: account },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    }),
  );
  vi.stubGlobal("fetch", fetcher);
  mount(<DelinquentAccounts />);
  expect(screen.getByRole("status")).toHaveTextContent(
    "Loading banking records",
  );
  await screen.findByText("CUST-TEST");
  expect(
    screen.getByRole("link", { name: account.account_id }),
  ).toHaveAttribute("href", `/delinquency/accounts/${account.account_id}`);
  await userEvent.selectOptions(
    screen.getByLabelText("Product"),
    "CREDIT_CARD",
  );
  expect(
    fetcher.mock.calls.some((call) =>
      String(call[0]).includes("product=CREDIT_CARD"),
    ),
  ).toBe(true);
});
it("shows explicit scope-denied and retryable service errors", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ message: "Denied" }, { status: 403 })),
  );
  const first = mount(<DelinquentAccounts />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Access denied");
  first.unmount();
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json(
        { message: "Service temporarily unavailable" },
        { status: 503 },
      ),
    ),
  );
  mount(<DelinquentAccounts />);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Service temporarily unavailable",
  );
});
it("shows empty portfolios without inventing records", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({ items: [], total: 0, limit: 50, offset: 0 }),
    ),
  );
  mount(<DelinquentAccounts />);
  await screen.findByText(/No records available/);
  expect(screen.queryByText("CUST-TEST")).not.toBeInTheDocument();
});
it("loads source-backed details and both history charts", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      Response.json(
        url.includes("/history")
          ? {
              items: [
                {
                  id: "history-test",
                  effective_date: "2026-11-06",
                  posting_cutoff: "2026-11-06T23:59:59+05:00",
                  processed_at: "2026-11-07T00:00:00+05:00",
                  event_type: "ACCOUNT_DELINQUENT",
                  previous: null,
                  snapshot: account,
                  applied_to_current: true,
                },
              ],
              total: 1,
              limit: 50,
              offset: 0,
            }
          : { snapshot: account, version: 1 },
      ),
    ),
  );
  mount(<DelinquencyDetails id={account.account_id} />);
  await screen.findByText("CUST-TEST");
  expect(await screen.findByText("ACCOUNT_DELINQUENT")).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "DPD history" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Overdue amount history" }),
  ).toBeInTheDocument();
});
