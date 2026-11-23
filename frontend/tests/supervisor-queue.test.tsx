import { it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { IncomingQueue } from "@/features/supervisor/incoming-queue";

vi.mock("@/app/providers", async () => ({
  useSession: () => ({
    id: "sup",
    permissions: ["case.read_team", "case.assign"],
    mock: false,
    name: "S",
    role: "Supervisor",
    email: "",
    regions: [],
  }),
}));

const CASE = {
  case_id: "case-1",
  case_number: "COL-2026-000001",
  status: "OPEN",
  priority: "MEDIUM",
  opening_source: "EVENT",
  opened_at: "2026-11-11T09:00:00+05:00",
  account: {
    account_number: "SIM-A-000001",
    product_category: "PERSONAL_LOAN",
    currency: "PKR",
  },
  customer: { display_name: "Demo Customer A" },
  financial: { dpd: 1, overdue_amount: "20000.00", bucket: "DPD_1_30" },
  ownership: { assigned_user_id: null, assigned_team_id: "TEAM-002" },
};
function api(items: unknown[], status = 200) {
  const f = vi.fn(async (url: string) => {
    if (String(url).includes("assignable"))
      return Response.json([
        {
          user_id: "u1",
          username: "agent003",
          display_name: "Demo Agent Three",
          member_role: "MEMBER",
        },
      ]);
    if (status !== 200)
      return Response.json(
        { message: "Collections is unavailable" },
        { status },
      );
    return Response.json({ items, total: items.length, limit: 10, offset: 0 });
  });
  vi.stubGlobal("fetch", f);
  return f;
}
const wrap = () =>
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <IncomingQueue />
    </QueryClientProvider>,
  );
afterEach(() => vi.unstubAllGlobals());

it("loads the live unassigned queue from the Collections API and links to case details", async () => {
  const f = api([CASE]);
  wrap();
  expect(await screen.findByText("COL-2026-000001")).toBeInTheDocument();
  expect(screen.getByText(/Unassigned · TEAM-002/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "COL-2026-000001" })).toHaveAttribute(
    "href",
    "/collections/cases/case-1",
  );
  const url = String(f.mock.calls[0][0]);
  expect(url).toContain("/api/collections/cases");
  expect(url).toContain("view=unassigned");
});

it("opens the assignment dialog for a case", async () => {
  api([CASE]);
  wrap();
  await userEvent.click(await screen.findByRole("button", { name: "Assign" }));
  expect(await screen.findByRole("dialog")).toHaveTextContent(
    /COL-2026-000001/,
  );
  await waitFor(() =>
    expect(
      screen.getByRole("option", { name: /Demo Agent Three/ }),
    ).toBeInTheDocument(),
  );
});

it("shows an honest empty state and never fabricates rows", async () => {
  api([]);
  wrap();
  expect(
    await screen.findByText(
      /When the bank reports a missed installment, the case appears here by itself/,
    ),
  ).toBeInTheDocument();
  expect(screen.queryByText(/COL-/)).toBeNull();
});

it("shows the error state with retry when Collections is down", async () => {
  api([], 503);
  wrap();
  expect(await screen.findByRole("alert")).toHaveTextContent(/couldn’t load/i);
  expect(
    screen.getByRole("button", { name: /try again/i }),
  ).toBeInTheDocument();
});

it("switches to team cases", async () => {
  const f = api([CASE]);
  wrap();
  await screen.findByText("COL-2026-000001");
  await userEvent.click(screen.getByRole("tab", { name: "Team cases" }));
  await waitFor(() =>
    expect(f.mock.calls.some(([u]) => String(u).includes("view=team"))).toBe(
      true,
    ),
  );
});
