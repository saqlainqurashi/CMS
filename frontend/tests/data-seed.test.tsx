import { it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DataSeedPage } from "@/features/superadmin/data-seed";

const RUN = {
  run_id: "small-n100-seed42-20261106",
  status: "LOADED",
  seed: 42,
  as_of_date: "2026-11-06",
  created_at: new Date().toISOString(),
};
const JOB = {
  id: "j1",
  action: "banking_run",
  summary: "Generate and load banking data",
  requested_by: "u",
  status: "running",
  started_at: new Date().toISOString(),
  finished_at: null,
  exit_code: null,
};

type State = {
  runs?: unknown[];
  accounts?: number;
  cases?: number;
  products?: boolean;
  policies?: number;
  jobs?: unknown[];
  expected?: string | null;
  finish?: "succeeded" | "failed";
};
function api(state: State = {}) {
  const f = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST")
      return Response.json({ ...JOB, log: "" }, { status: 202 });
    if (url.endsWith("/api/seed/config"))
      return Response.json({
        expected_run_id:
          state.expected === undefined ? RUN.run_id : state.expected,
      });
    if (url.endsWith("/api/seed/runs"))
      return Response.json({ items: state.runs ?? [] });
    if (url.endsWith("/api/seed/jobs"))
      return Response.json({ items: state.jobs ?? [] });
    if (url.includes("/api/seed/jobs/"))
      return Response.json({
        ...JOB,
        status: state.finish ?? "running",
        finished_at: state.finish ? new Date().toISOString() : null,
        log: "working",
      });
    if (url.includes("delinquency/accounts"))
      return Response.json({
        items: [],
        total: state.accounts ?? 0,
        limit: 1,
        offset: 0,
      });
    if (url.includes("reference/product-categories"))
      return Response.json({
        available: !!state.products,
        categories: state.products
          ? [{ category: "CREDIT_CARD", products: [] }]
          : [],
      });
    if (url.includes("policy-strategy/policies"))
      return Response.json({
        items: [],
        total: state.policies ?? 0,
        limit: 1,
        offset: 0,
      });
    if (url.includes("dashboard/summary"))
      return Response.json({ active_cases: state.cases ?? 0, closed_cases: 0 });
    return Response.json({}, { status: 404 });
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
      <DataSeedPage />
    </QueryClientProvider>,
  );
afterEach(() => vi.unstubAllGlobals());

const bodyOfPost = (f: ReturnType<typeof api>) =>
  JSON.parse(
    String(f.mock.calls.find(([, i]) => i?.method === "POST")![1]!.body),
  );

it("fresh system: one button runs everything and the stepper shows nothing done", async () => {
  api();
  wrap();
  expect(
    await screen.findByText(
      /Progress: 0 of 6 stages done. Next: add the demo users/,
    ),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Run data seeding" }),
  ).toBeEnabled();
  // the three separate step buttons are gone
  expect(screen.queryByRole("button", { name: "Sync delinquency" })).toBeNull();
  expect(
    screen.queryByRole("button", { name: "Load banking data" }),
  ).toBeNull();
  const items = within(
    screen.getByRole("list", { name: "Set-up progress" }),
  ).getAllByRole("listitem");
  expect(items[0]).toHaveAttribute("aria-current", "step");
  expect(items[1]).toHaveTextContent("Waiting");
  expect(items).toHaveLength(6);
  expect(
    screen
      .getAllByRole("button")
      .filter((b) =>
        /Add demo users|Load product catalogue|Add sample policies/.test(
          b.textContent ?? "",
        ),
      ),
  ).toHaveLength(0);
});

it("names the data set it will set up", async () => {
  api({ expected: "medium-n1000-seed42-20261106" });
  wrap();
  expect(await screen.findByText(/Data set:/)).toHaveTextContent(
    "Medium · 1,000 customers",
  );
});

it("starts the full setup with a load when nothing is loaded yet", async () => {
  const f = api();
  wrap();
  const user = userEvent.setup();
  await screen.findByText(/Progress: 0 of 6/);
  await user.click(screen.getByRole("button", { name: "Run data seeding" }));
  await waitFor(() =>
    expect(bodyOfPost(f)).toEqual({
      action: "full_setup",
      params: { skip_load: false },
    }),
  );
  await waitFor(() =>
    expect(screen.getByLabelText("Task output")).toBeInTheDocument(),
  );
});

it("skips the load when the configured data set is already loaded", async () => {
  const f = api({ runs: [RUN] });
  wrap();
  const user = userEvent.setup();
  await screen.findByText(/Progress: 1 of 6/);
  await user.click(screen.getByRole("button", { name: "Run data seeding" }));
  await waitFor(() =>
    expect(bodyOfPost(f).params).toEqual({ skip_load: true }),
  );
});

it("loads again when a different data set than the configured one is loaded", async () => {
  const f = api({ runs: [{ ...RUN, run_id: "small-n100-seed7-20261106" }] });
  wrap();
  const user = userEvent.setup();
  await screen.findByText(/Progress: 1 of 6/);
  await user.click(screen.getByRole("button", { name: "Run data seeding" }));
  await waitFor(() =>
    expect(bodyOfPost(f).params).toEqual({ skip_load: false }),
  );
});

it("when everything is done it says so, links to the overview and offers Run again", async () => {
  api({
    runs: [RUN],
    accounts: 120,
    cases: 40,
    products: true,
    policies: 1,
    jobs: [{ ...JOB, action: "full_setup", status: "succeeded" }],
  });
  wrap();
  expect(await screen.findByText(/All 6 stages are done/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Run again" })).toBeEnabled();
  expect(
    screen.getByRole("link", { name: /platform overview/ }),
  ).toHaveAttribute("href", "/superadmin");
});

it("cannot run without a configured data set and says what to do", async () => {
  api({ expected: null });
  wrap();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    /BANKING_RUN_ID is not set/,
  );
  expect(
    screen.getByRole("button", { name: "Run data seeding" }),
  ).toBeDisabled();
});

it("disables actions and says why while a task runs", async () => {
  api({ jobs: [JOB] });
  wrap();
  expect(
    await screen.findByText(/A task is already running/),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Run data seeding" }),
  ).toBeDisabled();
});

it("the stepper marks the stage that the running job is in", async () => {
  api({ runs: [RUN], jobs: [{ ...JOB, action: "full_setup", stage: 2 }] });
  wrap();
  await screen.findByText(/Progress: 1 of 6/);
  const items = within(
    screen.getByRole("list", { name: "Set-up progress" }),
  ).getAllByRole("listitem");
  expect(items[1]).toHaveTextContent("Done");
  expect(items[2]).toHaveTextContent("Running…");
  expect(items[2]).toHaveAttribute("aria-current", "step");
  expect(items[3]).toHaveTextContent("Waiting");
});

it("announces a finished task in a toast and clears the log panel", async () => {
  api({ finish: "succeeded" });
  wrap();
  const user = userEvent.setup();
  await screen.findByText(/Progress: 0 of 6/);
  await user.click(screen.getByRole("button", { name: "Run data seeding" }));
  expect(
    await screen.findByText("Generate and load banking data — completed"),
  ).toBeInTheDocument();
  expect(screen.queryByLabelText("Task output")).not.toBeInTheDocument();
});

it("shows a failed task as an error toast and keeps the log for diagnosis", async () => {
  api({ finish: "failed" });
  wrap();
  const user = userEvent.setup();
  await screen.findByText(/Progress: 0 of 6/);
  await user.click(screen.getByRole("button", { name: "Run data seeding" }));
  expect(
    await screen.findByText("Generate and load banking data — failed"),
  ).toBeInTheDocument();
  expect(screen.getByLabelText("Task output")).toBeInTheDocument();
});

it("clears the database only after the confirmation modal is completed", async () => {
  const f = api();
  wrap();
  const user = userEvent.setup();
  await screen.findByText(/Progress: 0 of 6/);
  await user.click(screen.getByRole("button", { name: "Clear database…" }));
  const dialog = await screen.findByRole("dialog");
  const confirm = within(dialog).getByRole("button", {
    name: "Clear database",
  });
  expect(confirm).toBeDisabled();
  expect(f.mock.calls.some(([, i]) => i?.method === "POST")).toBe(false);
  await user.type(
    within(dialog).getByLabelText("Type CLEAR to confirm"),
    "CLEAR",
  );
  await user.click(confirm);
  await waitFor(() =>
    expect(bodyOfPost(f)).toEqual({
      action: "clear_database",
      params: { confirm: "CLEAR" },
    }),
  );
});

it("can cancel the clear-database modal without doing anything", async () => {
  const f = api();
  wrap();
  const user = userEvent.setup();
  await screen.findByText(/Progress: 0 of 6/);
  await user.click(screen.getByRole("button", { name: "Clear database…" }));
  await user.click(
    within(await screen.findByRole("dialog")).getByRole("button", {
      name: "Cancel",
    }),
  );
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(f.mock.calls.some(([, i]) => i?.method === "POST")).toBe(false);
});
