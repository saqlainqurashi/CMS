import { describe, expect, it, vi, afterEach } from "vitest";
import {
  render as rtlRender,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";

let permissions: string[] = [];
let newParam = "0";
vi.mock("@/app/providers", () => ({
  useSession: () => ({
    id: "user-1",
    name: "T",
    email: "t@x.test",
    role: "R",
    permissions,
    regions: [],
    mock: false,
  }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/policy-strategy/policies",
  useSearchParams: () => new URLSearchParams({ new: newParam }),
}));

import { PoliciesPage } from "@/features/policy-strategy/policies-page";
import { PolicyDetail } from "@/features/policy-strategy/policy-detail";
import { ConnectedScopeEditor } from "@/features/policy-strategy/scope-editor";
import {
  draftToScope,
  scopeToDraft,
  type ScopeDraft,
} from "@/lib/policy-strategy/scope";

const PID = "11111111-1111-1111-1111-111111111111";
const FULL_SCOPE = {
  product_categories: ["CREDIT_CARD"],
  region_ids: ["PUNJAB"],
  branch_ids: ["BR-001"],
  portfolio_ids: ["PF-CARDS"],
};
const RULE = {
  rule_code: "R1",
  position: 0,
  name: "Rule one",
  description: null,
  priority: 10,
  specificity: 1,
  condition: { field: "dpd", op: "gte", value: 1 },
  outcome: { strategy_code: "S", recommended_action: "SEND_REMINDER" },
  effective_from: null,
  effective_to: null,
  enabled: true,
};
const version = (status: string, scope: object) => ({
  id: "v1",
  policy_id: PID,
  version_no: 1,
  status,
  name: "Early stage",
  description: null,
  scope,
  fallback: null,
  content_hash: status === "DRAFT" ? null : "abc",
  effective_from: "2026-12-01",
  effective_to: null,
  synthetic: false,
  created_by: "maker-1",
  last_modified_by: "maker-1",
  submitted_by: null,
  approved_by: null,
  activated_by: null,
  approved_at: null,
  activated_at: null,
  submitted_at: null,
  rejected_by: null,
  rejected_at: null,
  retired_at: null,
  approval_comments: null,
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z",
  row_version: 4,
  rules: [RULE],
});

type Call = { method: string; path: string; body: unknown };
const LOADED = {
  available: true,
  categories: [
    {
      category: "ASSET_FINANCING",
      products: [{ code: "HF-SYN", name: "Home" }],
    },
    { category: "CREDIT_CARD", products: [{ code: "CC-SYN", name: "Card" }] },
  ],
};
let reference: unknown = LOADED;
let referenceStatus = 200;
function stubApi(v: ReturnType<typeof version>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = String(url).replace("/api/policy-strategy/", "");
      const method = init?.method ?? "GET";
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, path, body });
      const json = (data: unknown, status = 200) =>
        new Response(JSON.stringify(data), { status });
      if (path === "reference/product-categories")
        return json(reference, referenceStatus);
      if (path.startsWith("strategies/definitions"))
        return json([
          {
            code: "S",
            name: "S",
            description: null,
            active: true,
            synthetic: false,
            used_by: [],
          },
        ]);
      if (method === "POST" && path === "policies")
        return json({ ...v, policy_id: PID }, 201);
      if (path.startsWith("policies?"))
        return json({ items: [], total: 0, limit: 200, offset: 0 });
      if (path === `policies/${PID}`)
        return json({
          id: PID,
          policy_code: "EARLY",
          category: "STRATEGY_SELECTION",
          name: v.name,
          description: null,
          created_by: "maker-1",
          created_at: v.created_at,
          latest_version: v,
          active_version_no: null,
          version_count: 1,
        });
      if (path === `policies/${PID}/versions`) return json([v]);
      if (path === `policies/${PID}/versions/1`) return json(v);
      if (method === "PATCH") return json({ ...v, row_version: 5 });
      return json({});
    }),
  );
  return calls;
}
const wrap = (ui: React.ReactNode) =>
  rtlRender(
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
  newParam = "0";
  reference = LOADED;
  referenceStatus = 200;
});

describe("ScopeEditor", () => {
  const render = (ui: React.ReactNode) => {
    stubApi(version("DRAFT", {}));
    return wrap(ui);
  };
  function Harness({ initial = scopeToDraft({}) }: { initial?: ScopeDraft }) {
    const [v, setV] = useState(initial);
    return (
      <>
        <ConnectedScopeEditor value={v} onChange={setV} />
        <output data-testid="payload">{JSON.stringify(draftToScope(v))}</output>
      </>
    );
  }
  const payload = () => JSON.parse(screen.getByTestId("payload").textContent!);

  it("starts as All everywhere and warns that the policy would be bank-wide", () => {
    render(<Harness />);
    expect(payload()).toEqual({
      product_categories: [],
      region_ids: [],
      branch_ids: [],
      portfolio_ids: [],
    });
    expect(screen.getByText(/Bank-wide scope/)).toBeInTheDocument();
  });

  it("adds, shows and removes chips; the payload follows; invalid identifiers are refused", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const group = screen.getByRole("radiogroup", { name: "Branches" });
    await user.click(within(group).getByLabelText(/Specific branches/));
    const input = screen.getByLabelText("Add branches");
    await user.type(input, "BR-001, BR-002{Enter}");
    expect(payload().branch_ids).toEqual(["BR-001", "BR-002"]);
    expect(screen.queryByText(/Bank-wide scope/)).not.toBeInTheDocument();

    await user.type(input, "no good!{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /not a valid identifier/,
    );
    expect(payload().branch_ids).toEqual(["BR-001", "BR-002"]);

    await user.click(screen.getByLabelText("Remove BR-001 from branches"));
    expect(payload().branch_ids).toEqual(["BR-002"]);
  });

  it("switching back to All empties the dimension in the payload", async () => {
    const user = userEvent.setup();
    render(<Harness initial={scopeToDraft({ region_ids: ["PUNJAB"] })} />);
    expect(payload().region_ids).toEqual(["PUNJAB"]);
    await user.click(screen.getByLabelText("All regions"));
    expect(payload().region_ids).toEqual([]);
  });

  it("offers the product categories that are loaded, and still accepts typed ones", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByLabelText(/Specific product categories/));
    await user.click(await screen.findByLabelText("Add CREDIT_CARD"));
    expect(
      screen.queryByLabelText("Add PERSONAL_LOAN"),
    ).not.toBeInTheDocument(); // not loaded, so not offered
    await user.type(
      screen.getByLabelText("Add product categories"),
      "mortgage{Enter}",
    );
    expect(payload().product_categories).toEqual(["CREDIT_CARD", "MORTGAGE"]);
    expect(
      screen.getByText(/come from the products loaded/),
    ).toBeInTheDocument();
  });

  it("says so when no products are loaded yet, without inventing any", async () => {
    reference = { available: true, categories: [] };
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByLabelText(/Specific product categories/));
    expect(
      await screen.findByText(/No products are loaded yet/),
    ).toBeInTheDocument();
    expect(
      screen.queryByLabelText(
        /^Add (CREDIT_CARD|PERSONAL_LOAN|ASSET_FINANCING)$/,
      ),
    ).not.toBeInTheDocument();
  });

  it("falls back to typing when the product list cannot be read", async () => {
    reference = { available: false, categories: [] };
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByLabelText(/Specific product categories/));
    expect(await screen.findByText(/could not be loaded/)).toBeInTheDocument();
    await user.type(
      screen.getByLabelText("Add product categories"),
      "credit_card{Enter}",
    );
    expect(payload().product_categories).toEqual(["CREDIT_CARD"]);
  });

  it("falls back to typing when the reference request is denied", async () => {
    reference = { message: "no" };
    referenceStatus = 403;
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByLabelText(/Specific product categories/));
    expect(await screen.findByText(/could not be loaded/)).toBeInTheDocument();
  });
});

describe("New policy", () => {
  async function openAndFill(user: ReturnType<typeof userEvent.setup>) {
    await user.type(await screen.findByLabelText("Policy code"), "scope_test");
    const info = screen
      .getByRole("heading", { name: "1. Policy information" })
      .closest("section")!;
    await user.type(within(info).getByLabelText("Name"), "Scope test");
  }

  it("is the four-section form and posts every dimension (specific ones, and empty arrays for All)", async () => {
    permissions = ["policy.read", "policy.create"];
    newParam = "1";
    const calls = stubApi(version("DRAFT", {}));
    const user = userEvent.setup();
    wrap(<PoliciesPage />);
    await openAndFill(user);
    for (const h of [
      "1. Policy information",
      "2. Policy scope",
      "3. Policy rules",
      "4. Validation and submission",
    ])
      expect(screen.getByRole("heading", { name: h })).toBeInTheDocument();

    await user.click(screen.getByLabelText(/Specific product categories/));
    await user.click(await screen.findByLabelText("Add CREDIT_CARD"));
    await user.click(screen.getByLabelText(/Specific regions/));
    await user.type(screen.getByLabelText("Add regions"), "PUNJAB{Enter}");
    await user.click(screen.getByRole("button", { name: "Create draft" }));

    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST")).toBe(true),
    );
    const post = calls.find((c) => c.method === "POST")!;
    expect((post.body as { scope: unknown }).scope).toEqual({
      product_categories: ["CREDIT_CARD"],
      region_ids: ["PUNJAB"],
      branch_ids: [],
      portfolio_ids: [],
    });
  });

  it("creates a fully unrestricted draft with four empty arrays", async () => {
    permissions = ["policy.read", "policy.create"];
    newParam = "1";
    const calls = stubApi(version("DRAFT", {}));
    const user = userEvent.setup();
    wrap(<PoliciesPage />);
    await openAndFill(user);
    await user.click(screen.getByRole("button", { name: "Create draft" }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST")).toBe(true),
    );
    expect(
      (calls.find((c) => c.method === "POST")!.body as { scope: unknown })
        .scope,
    ).toEqual({
      product_categories: [],
      region_ids: [],
      branch_ids: [],
      portfolio_ids: [],
    });
  });

  it("refuses 'specific' with nothing chosen and sends nothing", async () => {
    permissions = ["policy.read", "policy.create"];
    newParam = "1";
    const calls = stubApi(version("DRAFT", {}));
    const user = userEvent.setup();
    wrap(<PoliciesPage />);
    await openAndFill(user);
    await user.click(screen.getByLabelText(/Specific branches/));
    await user.click(screen.getByRole("button", { name: "Create draft" }));
    expect(
      await screen.findByText(/Branches: choose at least one/),
    ).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("is not offered without policy.create", () => {
    permissions = ["policy.read"];
    newParam = "1";
    stubApi(version("DRAFT", {}));
    wrap(<PoliciesPage />);
    expect(
      screen.queryByRole("button", { name: /New policy/ }),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Policy code")).not.toBeInTheDocument();
  });
});

describe("Policy detail", () => {
  it("loads every stored dimension into the draft editor and saves them back, rules intact", async () => {
    permissions = ["policy.read", "policy.update_draft", "policy.submit"];
    const calls = stubApi(version("DRAFT", FULL_SCOPE));
    const user = userEvent.setup();
    wrap(<PolicyDetail id={PID} />);
    expect(await screen.findByLabelText("Selected branches")).toHaveTextContent(
      "BR-001",
    );
    expect(screen.getByLabelText("Selected portfolios")).toHaveTextContent(
      "PF-CARDS",
    );
    expect(screen.getByLabelText("Selected regions")).toHaveTextContent(
      "PUNJAB",
    );
    expect(
      screen.getByLabelText("Selected product categories"),
    ).toHaveTextContent("CREDIT_CARD");

    // emptying a "Specific" dimension is refused; nothing is sent
    await user.click(screen.getByLabelText("Remove BR-001 from branches"));
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    expect(
      await screen.findByText(/Branches: choose at least one/),
    ).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);

    // switching to All is the way to remove the restriction
    await user.click(screen.getByLabelText("All branches"));
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === "PATCH")).toBe(true),
    );
    const body = calls.find((c) => c.method === "PATCH")!.body as {
      scope: unknown;
      expected_row_version: number;
      rules: { rule_code: string }[];
    };
    expect(body.scope).toEqual({
      product_categories: ["CREDIT_CARD"],
      region_ids: ["PUNJAB"],
      branch_ids: [],
      portfolio_ids: ["PF-CARDS"],
    });
    expect(body.expected_row_version).toBe(4);
    expect(body.rules.map((r) => r.rule_code)).toEqual(["R1"]);
  });

  it("loads a legacy two-key scope without losing or inventing anything", async () => {
    permissions = ["policy.read", "policy.update_draft"];
    const calls = stubApi(
      version("DRAFT", {
        product_categories: ["PERSONAL_LOAN"],
        region_ids: ["SINDH"],
      }),
    );
    const user = userEvent.setup();
    wrap(<PolicyDetail id={PID} />);
    await screen.findByLabelText("Selected regions");
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === "PATCH")).toBe(true),
    );
    expect(
      (calls.find((c) => c.method === "PATCH")!.body as { scope: unknown })
        .scope,
    ).toEqual({
      product_categories: ["PERSONAL_LOAN"],
      region_ids: ["SINDH"],
      branch_ids: [],
      portfolio_ids: [],
    });
  });

  it.each(["ACTIVE", "APPROVED", "SUBMITTED"])(
    "a %s version is read-only: a scope summary, no editor, no save",
    async (status) => {
      permissions = ["policy.read", "policy.update_draft", "policy.approve"];
      stubApi(version(status, FULL_SCOPE));
      wrap(<PolicyDetail id={PID} />);
      const dl = await screen.findByLabelText("Policy scope", {
        selector: "dl",
      });
      expect(within(dl).getByText("Credit cards")).toBeInTheDocument();
      expect(within(dl).getByText("PUNJAB")).toBeInTheDocument();
      expect(within(dl).getByText("BR-001")).toBeInTheDocument();
      expect(within(dl).getByText("PF-CARDS")).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Save draft" }),
      ).not.toBeInTheDocument();
      expect(screen.queryByLabelText("Add branches")).not.toBeInTheDocument();
    },
  );

  it("shows 'All' for dimensions the policy does not restrict", async () => {
    permissions = ["policy.read"];
    stubApi(
      version("ACTIVE", {
        product_categories: ["CREDIT_CARD"],
        region_ids: ["PUNJAB"],
      }),
    );
    wrap(<PolicyDetail id={PID} />);
    const dl = await screen.findByLabelText("Policy scope", { selector: "dl" });
    expect(within(dl).getAllByText("All")).toHaveLength(2); // branches and portfolios
  });

  it("a draft without policy.update_draft is read-only", async () => {
    permissions = ["policy.read"];
    stubApi(version("DRAFT", FULL_SCOPE));
    wrap(<PolicyDetail id={PID} />);
    await screen.findByLabelText("Policy scope", { selector: "dl" });
    expect(
      screen.queryByRole("button", { name: "Save draft" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Add regions")).not.toBeInTheDocument();
  });

  it("an unrestricted scope needs an explicit bank-wide confirmation before submission", async () => {
    permissions = ["policy.read", "policy.submit"];
    const calls = stubApi(version("DRAFT", {}));
    const user = userEvent.setup();
    wrap(<PolicyDetail id={PID} />);
    await user.click(
      await screen.findByRole("button", { name: "Submit for approval" }),
    );
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", {
      name: "Submit for approval",
    });
    expect(within(dialog).getByText(/Bank-wide scope/)).toBeInTheDocument();
    expect(confirm).toBeDisabled();
    await user.click(within(dialog).getByLabelText(/apply bank-wide/));
    expect(confirm).toBeEnabled();
    await user.click(confirm);
    await waitFor(() =>
      expect(calls.some((c) => c.path.endsWith("/submit"))).toBe(true),
    );
  });

  it("a restricted scope submits without the bank-wide confirmation", async () => {
    permissions = ["policy.read", "policy.submit"];
    stubApi(version("DRAFT", { branch_ids: ["BR-001"] }));
    const user = userEvent.setup();
    wrap(<PolicyDetail id={PID} />);
    await user.click(
      await screen.findByRole("button", { name: "Submit for approval" }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).queryByLabelText(/apply bank-wide/),
    ).not.toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Submit for approval" }),
    ).toBeEnabled();
  });
});
